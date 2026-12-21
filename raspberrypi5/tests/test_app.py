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
    assert tts.spoken == ["3번 칸을 찾아 주차합니다."]


def test_orange_park_command_sends_color_goal():
    node, jet, sent, tts, _ = make_node()
    node.handle_text("주황색 칸에 주차해")
    goal = sent[0][1]
    assert sent[0][0] == protocol.TOPIC_NAV_GOAL
    assert (goal["action"], goal["color"], goal["slot"]) == ("park", "orange", None)
    assert node.goal_color == "orange"
    wait_spoken(tts)
    assert tts.spoken == ["주황색 칸을 찾아 주차합니다."]


def test_reverse_park_announcements():
    node, jet, sent, tts, _ = make_node()
    for state in ("SEARCH", "FOUND", "REVERSING", "PARKED"):
        jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body(state, goal_color="orange"))
    wait_spoken(tts, 3)
    assert tts.spoken == ["주황색 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다.", "후진을 시작합니다.",
                          "주황색 칸에 주차했습니다."]
    assert nav_message({"state": "PARK_FAILED", "detail": "후진 시간 초과"}) == \
        "주차하지 못하고 멈췄습니다. 원인은 후진 시간 초과입니다."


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
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("SEARCH", 2))
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("SEARCH", 2))     # 같은 상태는 다시 말하지 않음
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("PARKED", 2))
    wait_spoken(tts)
    assert tts.spoken == ["2번 칸에 주차했습니다."]
    assert node.check_jetson(clock.t + 0.5) is True
    assert node.check_jetson(clock.t + 1.5) is False
    wait_spoken(tts, 2)
    assert tts.spoken[-1] == "Jetson과 연결이 끊겼습니다."


def test_status_sentence():
    node, jet, sent, tts, _ = make_node()
    assert "연결되어 있지 않습니다" in node.status_sentence()
    jet.publish(protocol.TOPIC_NAV_STATUS, protocol.nav_status_body("REVERSING", estop=True, estop_cause="OBSTACLE",
                                                                    goal_color="orange"))
    assert node.status_sentence() == "지금은 주황색 칸으로 후진하는 중, 비상정지 중입니다."


def test_messages():
    assert nav_message({"state": "MOVING", "estop": True, "estop_cause": "OBSTACLE"}) == "비상정지했습니다. 원인은 장애물입니다."
    assert nav_message({"state": "VOICE_STOP", "estop": True, "estop_cause": "STOP_REQUEST"}) == "정지했습니다."
    assert parse_whisper_output("[BLANK_AUDIO]\n 3번 칸에 주차해\n") == "3번 칸에 주차해"


# ---------------------------------------------------------------- 키보드 입력 깨짐 (Pi 5 실기 2026-12-21)
def broken_reader(prompt):
    raise UnicodeDecodeError("utf-8", b"\xe3\x80", 0, 1, "invalid continuation byte")


def test_text_input_decode_error_does_not_crash():
    from saypark_pi.voice import BROKEN_INPUT_MSG, TextInputStt
    shown = []
    stt = TextInputStt(reader=broken_reader, notify=shown.append)
    assert stt.transcribe() == "" and shown == [BROKEN_INPUT_MSG]
    stt = TextInputStt(reader=lambda p: "주황\ufffd 칸에 주차해", notify=shown.append)
    assert stt.transcribe() == "" and len(shown) == 2          # errors="replace"로 받은 깨진 글자도 다시 입력
    assert TextInputStt(reader=lambda p: "  주황색 칸에 주차해 ").transcribe() == "주황색 칸에 주차해"
    assert TextInputStt(reader=lambda p: "주황색 칸".encode("utf-8")).transcribe() == "주황색 칸"


def test_enable_line_editing_survives_without_readline_or_reconfigure():
    from saypark_pi.voice import enable_line_editing

    class Pipe(object):
        def reconfigure(self, **kw):
            raise ValueError("pipe")
    assert enable_line_editing(Pipe()) in (True, False)
    assert enable_line_editing(object()) in (True, False)


def test_listen_once_after_broken_input_asks_again_and_node_keeps_going():
    from saypark_pi.voice import TextInputStt
    node, jet, sent, tts, _ = make_node()
    node.stt = TextInputStt(reader=broken_reader, notify=lambda m: None)
    assert node.listen_once(lambda: None) is None
    assert sent[-1][1]["result"] == protocol.VOICE_STT_FAIL
    texts = iter(["주황색 칸에 주차해"])
    node.stt = TextInputStt(reader=lambda p: next(texts))
    cmd = node.listen_once(lambda: None)
    assert cmd.action == "park" and cmd.color == "orange"


def test_listen_once_survives_stt_exception():
    class BadStt(object):
        def transcribe(self, wav):
            raise RuntimeError("boom")
    node, jet, sent, tts, _ = make_node()
    node.stt = BadStt()
    assert node.listen_once(lambda: None) is None


def test_voice_loop_continues_after_error_and_stops_on_eof():
    from saypark_pi.__main__ import run_voice_loop

    class Node(object):
        def __init__(self, actions):
            self.actions, self.calls = list(actions), 0

        def listen_once(self, wait_release):
            self.calls += 1
            action = self.actions.pop(0)
            if action is not None:
                raise action
    node = Node([RuntimeError("깨진 입력"), None, EOFError()])
    run_voice_loop(node, True, None, None, max_rounds=10)
    assert node.calls == 3                                    # 오류 뒤에도 계속, EOF에서 끝
