import pytest

from saypark_pi.command import CommandParser, extract_json, find_colors, find_slot, from_json, is_stop_keyword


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
