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


def test_park_arrive_stop_then_resume():
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", 2))
    assert bridge.tick()["state"] == protocol.NAV_MOVING and gw.frames == []
    pi.publish(protocol.TOPIC_SLOT_STATUS, protocol.slot_body(True, 2, "blue", 0.1, 0.9, 0.9))
    heartbeat(pi)
    body = bridge.tick()
    assert body["state"] == protocol.NAV_ARRIVED and body["goal_slot"] == 2
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)] and bridge.speed_scale == 0.0
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("resume"))
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0)
    assert bridge.tick()["state"] == protocol.NAV_IDLE


def test_pi_heartbeat_loss_cancels_goal_without_releasing_other_stops():
    bridge, pi, gw, clock, status, _ = make()
    heartbeat(pi)
    pi.publish(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", 3))
    clock.t += 0.3
    assert bridge.tick()["pi_link"] is True
    clock.t += 0.3                                  # 마지막 하트비트에서 0.6초
    body = bridge.tick()
    assert body["state"] == protocol.NAV_PI_LOST and body["pi_link"] is False and body["goal_slot"] is None
    assert gw.frames == []                          # 목표만 취소, 정지 요청은 내지 않음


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
