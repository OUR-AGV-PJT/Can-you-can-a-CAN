import pytest

from saypark_pi import protocol
from saypark_pi.command import (CommandParser, extract_json, find_colors, find_slot, from_json, is_stop_keyword,
                                parse_rules, split_colors)


class FakeLlm(object):
    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.reply


@pytest.mark.parametrize("text", ["정지", "멈춰!", "AGV 멈춰 줘", "스톱", "그만해"])
def test_keyword_stop_skips_llm(text):
    llm = FakeLlm('{"action":"park","slot":1}')
    cmd = CommandParser(llm).parse(text)
    assert cmd.kind == "stop"
    assert llm.prompts == []


@pytest.mark.parametrize("text, slot", [
    ("3번 칸에 주차해", 3), ("삼번 칸에 세워 줘", 3), ("두 번 자리로 가", 2), ("1번칸 주차", 1),
])
def test_park_rule(text, slot):
    cmd = CommandParser(None).parse(text)
    assert (cmd.kind, cmd.action, cmd.slot) == ("goal", "park", slot)
    assert not cmd.used_llm


@pytest.mark.parametrize("text, color", [
    ("주황색 칸에 주차해", "orange"), ("오렌지 칸으로 가", "orange"), ("주황 칸에 세워 줘", "orange"),
    ("빨간 칸에 주차해", "red"), ("노란색 자리에 대 줘", "yellow"), ("초록 구역으로 들어가", "green"),
    ("파란색 칸에 넣어 줘", "blue"), ("황색 칸에 주차해", "yellow"),
])
def test_color_park_rule(text, color):
    cmd = CommandParser(None).parse(text)
    assert (cmd.kind, cmd.action, cmd.color, cmd.slot, cmd.avoid) == ("goal", "park", color, None, [])
    body = cmd.goal_body()
    assert body["color"] == color and body["slot"] is None


def test_orange_is_not_yellow():
    # "주황색" 안의 "황색"(노랑)을 노란색으로 잡지 않음
    assert find_colors("주황색 칸") == ["orange"]
    assert CommandParser(None).parse("주황색 칸은 피해").avoid == ["orange"]


@pytest.mark.parametrize("text, color, avoid", [
    ("빨간 칸은 피해서 주황 칸에 주차해", "orange", ["red"]),
    ("주황 칸에 주차하고 빨간 칸은 피해", "orange", ["red"]),
    ("주차는 주황 칸, 파란 칸은 피해서", "orange", ["blue"]),
])
def test_color_park_with_avoid(text, color, avoid):
    cmd = CommandParser(None).parse(text)
    assert (cmd.action, cmd.color, cmd.avoid) == ("park", color, avoid)


def test_color_goal_wins_over_slot_number():
    cmd = CommandParser(None).parse("3번 주황 칸에 주차해")
    assert (cmd.action, cmd.color, cmd.slot) == ("park", "orange", None)


def test_two_target_colors_is_unknown():
    assert CommandParser(None).parse("빨간 칸에 주차해 아니 노란 칸에 주차해").kind == "unknown"


def test_split_colors():
    assert split_colors("노란 칸이랑 초록 칸은 빼고 가") == ([], ["yellow", "green"])
    assert split_colors("주황 칸") == ([], [])


def test_llm_color_goal():
    cmd = CommandParser(FakeLlm('{"action": "park", "color": "orange", "slot": 4, "avoid": []}')).parse("저 귤색 데 대 봐")
    assert (cmd.kind, cmd.action, cmd.color, cmd.slot) == ("goal", "park", "orange", None)
    assert CommandParser(FakeLlm('{"action": "park", "color": "pink"}')).parse("분홍").kind == "unknown"
    assert CommandParser(FakeLlm('{"action": "park", "color": "red", "avoid": ["red"]}')).parse("음").kind == "unknown"


def test_park_with_avoid():
    cmd = CommandParser(None).parse("빨간 칸은 피해서 4번 칸에 주차해")
    assert (cmd.action, cmd.slot, cmd.avoid) == ("park", 4, ["red"])


def test_slot_number_with_stop_word_is_park():
    # "멈춰 서"가 들어가도 칸 번호가 있으면 주차 명령
    assert CommandParser(None).parse("2번 칸에서 멈춰 서").action == "park"


def test_avoid_rule_multiple_colors_in_order():
    cmd = CommandParser(None).parse("파란 칸이랑 노란 칸은 피해")
    assert (cmd.action, cmd.avoid) == ("avoid", ["blue", "yellow"])


@pytest.mark.parametrize("text, action", [("다시 출발", "resume"), ("지금 상태 알려 줘", "status"),
                                          ("선 따라서 그냥 가", "go")])
def test_simple_rules(text, action):
    assert CommandParser(None).parse(text).action == action


def test_out_of_range_slot_is_unknown():
    assert CommandParser(None).parse("12번 칸에 주차해").kind == "unknown"


def test_llm_fallback_and_validation():
    llm = FakeLlm('네 {"action": "park", "slot": "2", "avoid": ["green"]} 입니다')
    cmd = CommandParser(llm).parse("저기 끝에 있는 자리에 차 좀 대 봐")
    assert (cmd.kind, cmd.action, cmd.slot, cmd.avoid, cmd.used_llm) == ("goal", "park", 2, ["green"], True)


def test_llm_bad_answer_is_unknown():
    assert CommandParser(FakeLlm('{"action": "park", "slot": 0}')).parse("어딘가에 대").kind == "unknown"
    assert CommandParser(FakeLlm('{"action": "fly"}')).parse("날아라").kind == "unknown"
    assert CommandParser(FakeLlm("모르겠어요")).parse("음").kind == "unknown"


def test_llm_error_is_unknown():
    cmd = CommandParser(FakeLlm(error=OSError("connection refused"))).parse("오늘 날씨")
    assert cmd.kind == "unknown" and cmd.error.startswith("LLM")


@pytest.mark.parametrize("text", ["보라색 하네 주하해", "보라색 칸에 주하해", "포라색 칸에 주차해"])
def test_misheard_text_goes_to_llm(text):
    """규칙이 이해하지 못한 문장은 LLM이 처리. LLM이 꺼져 있으면 재질문"""
    llm = FakeLlm('{"action": "park", "color": "purple", "slot": null, "avoid": []}')
    cmd = CommandParser(llm).parse(text)
    assert (cmd.kind, cmd.action, cmd.color, cmd.used_llm) == ("goal", "park", "purple", True)
    assert CommandParser(None).parse(text).kind == "unknown"


def test_llm_cannot_change_target_in_text():
    """문장에 있는 색·칸과 다른 목표를 LLM이 고르면 버림"""
    red = FakeLlm('{"action": "park", "color": "red", "slot": null, "avoid": []}')
    assert CommandParser(red).parse("보라색 하네 주하해").kind == "unknown"
    assert CommandParser(FakeLlm('{"action": "park", "slot": 5}')).parse("3번 칸 추천해").kind == "unknown"


def test_negative_text_never_goes_to_llm():
    llm = FakeLlm('{"action": "park", "color": "green", "slot": null, "avoid": []}')
    cmd = CommandParser(llm).parse("초록색 칸에 주차하지 마")
    assert cmd.kind == "unknown" and not cmd.used_llm


def test_no_llm_unknown():
    assert CommandParser(None).parse("오늘 날씨 어때").kind == "unknown"


def test_helpers():
    assert find_slot("5번 구역") == 5
    assert find_slot("칸 없음") is None
    assert find_colors("노란색과 빨강") == ["yellow", "red"]
    assert not is_stop_keyword("3번 칸에서 정지")
    assert extract_json('a {"x": 1} b') == {"x": 1}
    assert from_json({"action": "stop"}, "").kind == "stop"


@pytest.mark.parametrize("text", ["브레이크!", "브레이크 밟아", "잠깐 서", "잠깐 서 봐", "잠깐만 서 줘",
                                  "잠깐서", "서 봐", "서봐!", "야 서 봐요"])
def test_extra_stop_words(text):
    llm = FakeLlm('{"action":"park","slot":1}')
    cmd = CommandParser(llm).parse(text)
    assert (cmd.kind, cmd.source) == ("stop", "keyword")
    assert llm.prompts == []


@pytest.mark.parametrize("text", ["서쪽으로 가", "서비스 구역 피해", "서울 가자", "잠깐 서울 얘기 좀",
                                  "잠깐 서쪽 봐", "어서 와", "와서 봐", "서 봐야지 뭐"])
def test_seo_words_are_not_stop(text):
    assert not is_stop_keyword(text)


def test_seo_with_slot_is_park():
    # 칸 번호가 있으면 정지가 아니라 주차
    assert CommandParser(None).parse("잠깐 서 봐, 3번 칸").action == "park"


@pytest.mark.parametrize("text", ["start", "Start!", "resume", "restart", "continue please"])
def test_english_resume_words(text):
    assert CommandParser(None).parse(text).action == "resume"


@pytest.mark.parametrize("text", ["started", "go", "google", "starting point 알려 줘"])
def test_english_resume_no_false_hits(text):
    cmd = CommandParser(None).parse(text)
    assert cmd.kind == "unknown" or cmd.action != "resume"


def test_stop_and_start_together_is_stop():
    assert CommandParser(None).parse("stop, then start").kind == "stop"


def test_skip_color_with_slot_number_is_not_color_target():
    # "빨강은 건너뛰고 6번에 세워": "세워"는 6번의 말. 빨간 칸을 목표로 잡으면 안 됨
    cmd = CommandParser(None).parse("빨강은 건너뛰고 6번에 세워")
    assert (cmd.action, cmd.color, cmd.slot) == ("park", None, 6)


@pytest.mark.parametrize("text", [
    "주황색 칸에 추천해", "초록색 칸에 뭐가 있어", "3번 칸 추천해", "초록색 칸에 주차하지 마",
    "출발하지 마", "초록색 칸에 주차 취소"])
def test_sentence_without_parking_intent_is_asked_again(text):
    assert CommandParser(None).parse(text).kind == "unknown"


def test_do_not_go_means_avoid():
    cmd = CommandParser(None).parse("초록색 칸으로 가지 마")
    assert (cmd.action, cmd.color, cmd.avoid) == ("avoid", None, ["green"])


@pytest.mark.parametrize("text", ["초록색 칸으로 이동해", "초록 칸으로 가 줘", "초록색 칸에 주차해 줘", "빨간 칸 말고 초록색 칸에 주차해"])
def test_parking_or_go_word_is_enough(text):
    cmd = CommandParser(None).parse(text)
    assert (cmd.action, cmd.color) == ("park", "green")


@pytest.mark.parametrize("color", protocol.COLORS)
def test_every_model_color_has_a_word_and_a_spoken_name(color):
    from saypark_pi.command import COLOR_WORDS
    from saypark_pi.voice import COLOR_KO
    cmd = parse_rules(COLOR_KO[color] + " 칸에 주차해")
    assert (cmd.kind, cmd.action, cmd.color, cmd.slot) == ("goal", "park", color, None)
    assert all(parse_rules(w + " 칸에 주차해").color == color for w in COLOR_WORDS[color])


def test_purple_command():
    cmd = parse_rules("보라색 칸에 주차해")
    assert cmd.color == "purple" and cmd.goal_body()["color"] == "purple"
    assert parse_rules("보라 칸은 피해").avoid == ["purple"]
    assert parse_rules("자주 가는 칸에 주차해") is None or parse_rules("자주 가는 칸에 주차해").color != "purple"


def test_color_slot_stop_means_park():
    for text, color in (("빨간 칸에 멈춰", "red"), ("빨간색 칸에 멈춰 줘", "red"), ("보라색 칸에서 멈춰!", "purple"),
                        ("빨간 칸에 정지해", "red"), ("빨간 칸에 멈추라고", "red")):
        cmd = CommandParser(None).parse(text)
        assert (cmd.kind, cmd.action, cmd.color) == ("goal", "park", color), text
    for text in ("멈춰", "정지", "지금 멈춰", "빨간 칸 멈춰", "빨간 칸에 가지 말고 멈춰", "빨간 칸에 멈춰 정지", "빨간 칸에 주차하지 말고 정지"):
        assert CommandParser(None).parse(text).kind == "stop", text
