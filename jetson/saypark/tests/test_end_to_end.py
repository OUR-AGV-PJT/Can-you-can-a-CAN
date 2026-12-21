"""Pi 5 노드(raspberrypi5/saypark_pi)와 Jetson 브리지를 같은 LocalBus로 이어 시나리오를 확인합니다.

음성 문장 → Pi 명령 해석 → Wi-Fi(가짜 MQTT) → Jetson 브리지 → CAN STOP_REQUEST(가짜 게이트웨이)
→ NAV_STATUS → Pi 안내 문장
"""
import os
import sys
import time

import pytest

from fakes import REPO, Clock, FakeGateway

sys.path.insert(0, os.path.join(REPO, "raspberrypi5"))
saypark_pi = pytest.importorskip("saypark_pi")

from saypark_bridge.bridge import STOP_REASON_OPERATOR, SayParkBridge  # noqa: E402
from saypark_bridge.mqtt_link import LocalBus, LocalLink  # noqa: E402
from saypark_pi.app import SayParkNode  # noqa: E402
from saypark_pi.command import CommandParser  # noqa: E402
from saypark_pi.mqtt_link import LocalLink as PiLocalLink  # noqa: E402
from saypark_pi.voice import AsyncSpeaker, PrintTts  # noqa: E402


def wait_for(cond, timeout=1.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def system():
    bus = LocalBus()
    tts = PrintTts()
    clock = Clock()
    node = SayParkNode(PiLocalLink("pi5", bus), CommandParser(None), AsyncSpeaker(tts, repeat_guard_s=0), clock=clock)
    node.link.start()
    gw = FakeGateway()
    bridge = SayParkBridge(gw, LocalLink("jetson", bus), clock=clock)
    bridge.link.start()
    return node, bridge, gw, tts, clock


def tick(node, bridge, clock, slot=None):
    """100ms 한 주기: Pi 하트비트·칸 정보 → 주행 루프가 덮어쓰기 읽기 → 브리지 판단"""
    P = saypark_pi.protocol
    clock.t += 0.1
    node.link.publish(P.TOPIC_PI_HEARTBEAT, node.heartbeat_body())
    node.link.publish(P.TOPIC_SLOT_STATUS, slot if slot is not None else P.slot_body(False))
    bridge.poll_drive_override()
    return bridge.tick()


def test_voice_orange_reverse_park_to_announcement(system):
    """'주황색 칸에 주차해' → 탐색 → 뒤 카메라 발견 정지 → 후진 → 칸이 안 보이면 주차 완료 안내"""
    node, bridge, gw, tts, clock = system
    P = saypark_pi.protocol
    node.handle_text("주황색 칸에 주차해")
    assert bridge.nav.goal_color == "orange"
    assert wait_for(lambda: "주황색 칸을 찾아 주차합니다." in tts.spoken)
    tick(node, bridge, clock, P.slot_body(True, 2, "blue", 0.0, 0.9, 0.9))        # 다른 색 무시
    assert bridge.nav.state == "SEARCH"
    orange = P.slot_body(True, 5, "orange", 0.0, 0.92, 0.9)
    for _ in range(2):
        tick(node, bridge, clock, orange)
    assert bridge.nav.state == "FOUND" and gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]
    assert wait_for(lambda: "주황색 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다." in tts.spoken)
    for _ in range(10):
        tick(node, bridge, clock, orange)
    assert bridge.nav.state == "REVERSING" and bridge.drive_override == (-20, 0)
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0)
    assert wait_for(lambda: "후진을 시작합니다." in tts.spoken)
    for near in (0.95, 1.0):
        tick(node, bridge, clock, P.slot_body(True, 5, "orange", 0.0, near, 0.9))
    for _ in range(4):
        tick(node, bridge, clock)                                                  # 차체 밑으로 들어가 안 보임
    assert bridge.nav.state == "PARKED" and gw.frames[-1] == ("STOP_REQUEST", 1, STOP_REASON_OPERATOR)
    assert wait_for(lambda: "주황색 칸에 주차했습니다." in tts.spoken)
    node.handle_text("다시 출발")
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0) and bridge.nav.state == "IDLE"


def test_voice_slot_number_park_still_works(system):
    node, bridge, gw, tts, clock = system
    node.handle_text("2번 칸에 주차해")
    assert bridge.nav.goal_slot == 2 and bridge.nav.goal_color is None
    blue = saypark_pi.protocol.slot_body(True, 2, "blue", 0.0, 0.92, 0.9)
    tick(node, bridge, clock, blue)
    tick(node, bridge, clock, blue)
    assert bridge.nav.state == "FOUND"
    assert wait_for(lambda: "2번 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다." in tts.spoken)


def test_voice_stop_keyword_reaches_can(system):
    node, bridge, gw, tts, clock = system
    node.handle_text("멈춰")
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]
    bridge.tick()
    assert node.nav_status["state"] == "VOICE_STOP"


def test_obstacle_estop_announced(system):
    node, bridge, gw, tts, clock = system
    gw.state.value = (True, 1)
    bridge.tick()
    assert wait_for(lambda: any("장애물" in s for s in tts.spoken))
