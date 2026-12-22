import os

from fakes import REPO, SAYPARK, Clock, FakeGateway
from saypark_bridge import protocol
from saypark_bridge.bridge import STOP_REASON_OPERATOR, SayParkBridge
from saypark_bridge.mqtt_link import LocalBus, LocalLink


def make():
    bus = LocalBus()
    pi = LocalLink("pi5", bus).start()
    jet = LocalLink("jetson", bus)
    gw = FakeGateway()
    clock = Clock()
    bridge = SayParkBridge(gw, jet, clock=clock)
    jet.start()
    status = []
    pi.subscribe(protocol.TOPIC_NAV_STATUS, lambda m, t: status.append(m))
    return bridge, pi, gw, clock, status, bus


def heartbeat(pi):
    pi.publish(protocol.TOPIC_PI_HEARTBEAT, protocol.heartbeat_body())


def test_voice_stop_goes_to_can_stop_request_operator():
    bridge, pi, gw, clock, status, _ = make()
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True))
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]
    body = bridge.tick()
    assert body["state"] == protocol.NAV_VOICE_STOP and status[-1]["state"] == protocol.NAV_VOICE_STOP
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(False, "voice_resume"))
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0)


def slot_msg(color, near=0.9, detected=True):
    return protocol.slot_body(True, None, color, 0.0, near, 0.9) if detected else protocol.slot_body(False)


def step(bridge, pi, clock, msg=None, poll=True, dt=0.1):
    """100ms 한 주기: Pi 하트비트·SLOT_STATUS → (주행 루프가 덮어쓰기 읽기) → 브리지 판단"""
    clock.t += dt
    heartbeat(pi)
    if msg is not None:
        pi.publish(protocol.TOPIC_SLOT_STATUS, msg)
    if poll:
        bridge.poll_drive_override()
    return bridge.tick()


def test_orange_reverse_park_stop_requests_and_override():
    """주황 칸 후진 주차: 발견 정지(STOP_REQUEST 1) → 대기 → 해제·후진 덮어쓰기 → 완료 정지(STOP_REQUEST 1)"""
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", color="orange"))
    body = step(bridge, pi, clock)
    assert body["state"] == protocol.NAV_SEARCH and body["goal_color"] == "orange" and body["goal_slot"] is None
    assert bridge.drive_override is None and bridge.speed_scale == 1.0 and gw.frames == []
    step(bridge, pi, clock, slot_msg("blue"))                  # 다른 색 무시
    assert bridge.nav.state == protocol.NAV_SEARCH
    step(bridge, pi, clock, slot_msg("orange"))
    body = step(bridge, pi, clock, slot_msg("orange"))
    assert body["state"] == protocol.NAV_FOUND and bridge.drive_override == (0, 0)
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]
    for _ in range(10):
        body = step(bridge, pi, clock, slot_msg("orange"))
    assert body["state"] == protocol.NAV_REVERSING and bridge.drive_override == (-20, 0)
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0) and bridge.speed_scale == 0.0
    for near in (0.8, 0.9, 1.0):
        step(bridge, pi, clock, slot_msg("orange", near))
    for _ in range(4):
        body = step(bridge, pi, clock, slot_msg(None, detected=False))
    assert body["state"] == protocol.NAV_PARKED and body["detail"] == "주차 완료"
    assert gw.frames[-1] == ("STOP_REQUEST", 1, STOP_REASON_OPERATOR) and bridge.drive_override == (0, 0)
    assert status[-1]["state"] == protocol.NAV_PARKED
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("resume"))
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0)
    assert step(bridge, pi, clock)["state"] == protocol.NAV_IDLE and bridge.drive_override is None


def reversing(bridge, pi, clock):
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", color="orange"))
    for _ in range(13):
        step(bridge, pi, clock, slot_msg("orange"))
    assert bridge.nav.state == protocol.NAV_REVERSING


def test_pi_heartbeat_loss_while_reversing_stops_immediately():
    """보호 장치 (3): 후진 중 Pi 하트비트가 끊기면 목표 취소가 아니라 즉시 정지 요청"""
    bridge, pi, gw, clock, status, _ = make()
    reversing(bridge, pi, clock)
    n = len(gw.frames)
    clock.t += 0.6                                  # 하트비트·칸 정보 모두 끊김
    bridge.poll_drive_override()
    body = bridge.tick()
    assert body["state"] == protocol.NAV_PARK_FAILED and body["pi_link"] is False
    assert gw.frames[n:] == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)] and bridge.drive_override == (0, 0)


def test_slot_status_loss_while_reversing_stops_even_with_heartbeat():
    """보호 장치 (3): 하트비트는 오는데 SLOT_STATUS만 300ms 넘게 안 오면 즉시 정지"""
    bridge, pi, gw, clock, status, _ = make()
    reversing(bridge, pi, clock)
    step(bridge, pi, clock, slot_msg("orange"))
    for _ in range(4):
        body = step(bridge, pi, clock, None)        # 하트비트만
    assert body["state"] == protocol.NAV_PARK_FAILED and body["detail"] == "칸 정보 끊김"
    assert gw.stop_requested and bridge.pi_link


def test_no_drive_loop_means_no_reverse():
    """주행 루프가 poll_drive_override()를 부르지 않으면 정지 요청을 풀지 않고 실패"""
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", color="orange"))
    for _ in range(30):
        body = step(bridge, pi, clock, slot_msg("orange"), poll=False)
    assert body["state"] == protocol.NAV_PARK_FAILED and "주행 루프" in body["detail"]
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]      # 한 번도 풀지 않음


def test_slot_number_goal_still_works():
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", 2))
    step(bridge, pi, clock, protocol.slot_body(True, 2, "blue", 0.1, 0.9, 0.9))
    body = step(bridge, pi, clock, protocol.slot_body(True, 2, "blue", 0.1, 0.9, 0.9))
    assert body["state"] == protocol.NAV_FOUND and body["goal_slot"] == 2


def test_pi_heartbeat_loss_cancels_goal_without_releasing_other_stops():
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", color="green"))
    clock.t += 0.3
    assert bridge.tick()["pi_link"] is True
    clock.t += 0.3                                  # 마지막 하트비트에서 0.6초
    body = bridge.tick()
    assert body["state"] == protocol.NAV_PI_LOST and body["pi_link"] is False and body["goal_color"] is None
    assert gw.frames == []                          # 전진 탐색 중: 목표만 취소, 정지 요청은 내지 않음


def test_pi_loss_while_voice_stopped_keeps_stop():
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True))
    clock.t += 1.0
    body = bridge.tick()
    assert body["state"] == protocol.NAV_VOICE_STOP and gw.stop_requested


def test_estop_reported_in_nav_status():
    bridge, pi, gw, clock, status, _ = make()
    gw.state.value = (True, 1)
    body = bridge.tick()
    assert body["estop"] is True and body["estop_cause"] == "OBSTACLE"


def test_bad_message_ignored():
    bridge, pi, gw, clock, status, bus = make()
    bridge.link._deliver(protocol.TOPIC_NAV_GOAL, b'{"v":1,"seq":1,"action":"park","slot":99}')
    assert bridge.nav.goal_slot is None and bridge.link.rx_errors == 1


def test_shared_files_identical_with_pi5():
    """protocol.py·mqtt_link.py는 Pi 5와 Jetson에 같은 내용이어야 합니다."""
    for name in ("protocol.py", "mqtt_link.py"):
        with open(os.path.join(SAYPARK, "saypark_bridge", name), "rb") as a, \
                open(os.path.join(REPO, "raspberrypi5", "saypark_pi", name), "rb") as b:
            assert a.read().replace(b"\r\n", b"\n") == b.read().replace(b"\r\n", b"\n"), name


def test_nav_status_carries_can_sensor_values_when_available():
    import types
    from saypark_bridge.bridge import SayParkBridge
    from saypark_bridge.mqtt_link import LocalBus, LocalLink
    from fakes import FakeGateway
    gw = FakeGateway()
    bridge = SayParkBridge(gw, LocalLink("jetson", LocalBus()))
    assert "sensors" not in bridge.status_body()        # 값이 없는 게이트웨이도 그대로 동작
    gw.state = types.SimpleNamespace(estop=lambda: (False, 0), motor=lambda: (20, -10), attitude=lambda: None,
                                     front_distance_mm=lambda: 512)
    assert bridge.status_body()["sensors"] == {"front_mm": 512, "motor_left": 20, "motor_right": -10}
