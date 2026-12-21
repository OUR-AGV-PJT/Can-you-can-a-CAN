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


def test_voice_park_to_arrival_announcement(system):
    node, bridge, gw, tts, clock = system
    node.link.publish(saypark_pi.protocol.TOPIC_PI_HEARTBEAT, node.heartbeat_body())
    node.handle_text("2번 칸에 주차해")
    assert bridge.nav.goal_slot == 2
    bridge.tick()
    # Pi 카메라가 파란(2번) 칸을 바로 앞에서 봄
    node.link.publish(saypark_pi.protocol.TOPIC_SLOT_STATUS,
                      saypark_pi.protocol.slot_body(True, 2, "blue", 0.0, 0.92, 0.9))
    bridge.tick()
    assert gw.frames == [("STOP_REQUEST", 1, STOP_REASON_OPERATOR)]
    assert wait_for(lambda: "2번 칸에 도착했습니다." in tts.spoken)
    node.handle_text("다시 출발")
    assert gw.frames[-1] == ("STOP_REQUEST", 0, 0)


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
