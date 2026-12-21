from saypark_pi import protocol
from saypark_pi.app import SayParkNode
from saypark_pi.command import CommandParser
from saypark_pi.mqtt_link import LocalBus, LocalLink
from saypark_pi.voice import AsyncSpeaker, PrintTts, nav_message, parse_whisper_output


class Clock(object):
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make_node():
    bus = LocalBus()
    pi = LocalLink("pi5", bus)
    jet = LocalLink("jetson", bus)
    sent = []
    for topic in (protocol.TOPIC_PI_STOP, protocol.TOPIC_NAV_GOAL, protocol.TOPIC_PI_VOICE):
        jet.subscribe(topic, lambda m, t, topic=topic: sent.append((topic, m)))
    tts = PrintTts()
    clock = Clock()
    node = SayParkNode(pi, CommandParser(None), AsyncSpeaker(tts, repeat_guard_s=0), clock=clock)
    return node, jet, sent, tts, clock


def wait_spoken(tts, n=1):
    import time
    for _ in range(100):
        if len(tts.spoken) >= n:
            return
        time.sleep(0.01)


def test_park_command_sends_goal_and_confirms():
    node, jet, sent, tts, _ = make_node()
    node.handle_text("3번 칸에 주차해", stt_ms=900)
    topics = [t for t, _ in sent]
    assert topics == [protocol.TOPIC_NAV_GOAL, protocol.TOPIC_PI_VOICE]
    assert sent[0][1]["action"] == "park" and sent[0][1]["slot"] == 3
    assert sent[1][1]["result"] == protocol.VOICE_OK and sent[1][1]["stt_ms"] == 900
    wait_spoken(tts)
    assert tts.spoken == ["3번 칸으로 이동합니다."]


def test_stop_keyword_sends_pi_stop_first():
    node, jet, sent, tts, _ = make_node()
    node.handle_text("멈춰")
    assert sent[0][0] == protocol.TOPIC_PI_STOP and sent[0][1]["stop"] is True
    assert sent[1][1]["result"] == protocol.VOICE_KEYWORD_STOP


def test_resume_releases_stop_then_goal():
    node, jet, sent, tts, _ = make_node()
    node.handle_text("다시 출발해")
    assert [(t, m.get("stop", m.get("action"))) for t, m in sent[:2]] == [
        (protocol.TOPIC_PI_STOP, False), (protocol.TOPIC_NAV_GOAL, "resume")]


def test_unknown_asks_again_and_sends_no_goal():
    node, jet, sent, tts, _ = make_node()
    node.handle_text("오늘 점심 뭐야")
    assert [t for t, _ in sent] == [protocol.TOPIC_PI_VOICE]
    wait_spoken(tts)
    assert "다시 말씀해" in tts.spoken[0]


def test_nav_status_announcement_and_jetson_watch():
    node, jet, sent, tts, clock = make_node()
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("MOVING", 2))
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("MOVING", 2))     # 같은 상태는 다시 말하지 않음
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("ARRIVED", 2))
    wait_spoken(tts)
    assert tts.spoken == ["2번 칸에 도착했습니다."]
    assert node.check_jetson(clock.t + 0.5) is True
    assert node.check_jetson(clock.t + 1.5) is False
    wait_spoken(tts, 2)
    assert tts.spoken[-1] == "Jetson과 연결이 끊겼습니다."


def test_status_sentence():
    node, jet, sent, tts, _ = make_node()
    assert "연결되어 있지 않습니다" in node.status_sentence()
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("APPROACH", 4, estop=True, estop_cause="OBSTACLE"))
    assert node.status_sentence() == "지금은 4번 칸에 다가가는 중, 비상정지 중입니다."


def test_messages():
    assert nav_message({"state": "MOVING", "estop": True, "estop_cause": "OBSTACLE"}) == "비상정지했습니다. 원인은 장애물입니다."
    assert nav_message({"state": "VOICE_STOP", "estop": True, "estop_cause": "STOP_REQUEST"}) == "정지했습니다."
    assert parse_whisper_output("[BLANK_AUDIO]\n 3번 칸에 주차해\n") == "3번 칸에 주차해"
