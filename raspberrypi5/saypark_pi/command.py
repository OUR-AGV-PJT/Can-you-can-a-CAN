"""음성 문장 → 내비게이션 명령 (docs/SAYPARK.md 4장, WBS #103·#107·#112)

처리 순서
  1. 키워드 정지: "정지·멈춰" 등은 LLM을 거치지 않고 바로 stop으로 처리합니다(#112).
  2. 규칙 해석: "3번 칸에 주차해", "빨간 칸 피해", "출발" 같은 자주 쓰는 문장은 규칙으로 바로 바꿉니다.
     Pi 5 로컬 LLM이 평균 6초 걸리므로(SAYPARK.md 8장) 지연을 줄이는 목적입니다.
  3. LLM 해석: 규칙에 맞지 않으면 Ollama(agv-qwen3)에 물어 JSON을 받습니다.
     주소는 OLLAMA_HOST, 모델은 LLM_MODEL 설정으로 바꿉니다. 원격 LLM 서버(#128)도 주소만 바꾸면 됩니다.
  4. 검사: action·칸 번호·색 이름을 protocol.check_goal로 확인하고, 맞지 않으면 unknown(재질문)입니다(#107).
"""
import json
import logging
import re
import time

try:
    from urllib.request import Request, urlopen
except ImportError:                     # pragma: no cover
    Request = urlopen = None

from . import protocol

log = logging.getLogger("saypark.command")

STOP_KEYWORDS = ("정지", "멈춰", "멈춤", "멈추", "스톱", "그만", "stop")
RESUME_WORDS = ("출발", "다시 가", "다시가", "계속 가", "재개", "가자", "가 줘", "가줘")
STATUS_WORDS = ("상태", "어디", "지금 뭐")
AVOID_WORDS = ("피해", "피하", "말고", "빼고", "제외")

COLOR_WORDS = {
    "red": ("빨간", "빨강", "적색", "레드"),
    "blue": ("파란", "파랑", "청색", "블루"),
    "green": ("초록", "녹색", "그린"),
    "yellow": ("노란", "노랑", "황색", "옐로"),
}
KOREAN_NUMBERS = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9,
                  "한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4,
                  "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_SLOT_RE = re.compile(r"(\d+|하나|다섯|여섯|일곱|여덟|아홉|[일이삼사오육칠팔구한두세네둘셋넷])\s*번\s*(?:칸|자리|구역)?")

LLM_PROMPT = (
    "너는 AGV 내비게이션 명령 변환기다. 작업자 문장을 JSON 한 줄로만 답한다.\n"
    "형식: {{\"action\": \"park|go|avoid|stop|resume|status|unknown\", \"slot\": 정수 또는 null, "
    "\"avoid\": [\"red|blue|green|yellow\" ...]}}\n"
    "규칙: 칸에 세우라는 말은 park와 slot. 특정 색 칸을 피하라는 말은 avoid 목록. "
    "그냥 출발·계속은 resume. 목표 없이 따라가기는 go. 관계없는 말은 unknown.\n"
    "문장: {text}\nJSON:"
)


class Command(object):
    """해석 결과

    kind: "stop"(키워드 정지), "goal"(NAV_GOAL로 보낼 명령), "unknown"(다시 묻기)
    """

    def __init__(self, kind, action=None, slot=None, avoid=None, text="", used_llm=False,
                 parse_ms=0.0, error=""):
        self.kind = kind
        self.action = action
        self.slot = slot
        self.avoid = list(avoid or [])
        self.text = text
        self.used_llm = used_llm
        self.parse_ms = parse_ms
        self.error = error

    def goal_body(self):
        return protocol.goal_body(self.action, self.slot, self.avoid, self.text)

    def as_dict(self):
        return {"kind": self.kind, "action": self.action, "slot": self.slot, "avoid": self.avoid}

    def __repr__(self):
        return "Command({})".format(self.as_dict())


def normalize(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def find_colors(text):
    found = []
    for color, words in COLOR_WORDS.items():
        positions = [text.find(w) for w in words if w in text]
        if positions:
            found.append((min(positions), color))
    return [c for _, c in sorted(found)]


def find_slot(text):
    match = _SLOT_RE.search(text)
    if not match:
        return None
    token = match.group(1)
    value = int(token) if token.isdigit() else KOREAN_NUMBERS.get(token)
    return value


def is_stop_keyword(text):
    """정지 키워드. "정지선", "멈춰 서" 같은 주차 표현과 섞이면 규칙 해석에 맡깁니다."""
    t = normalize(text)
    if find_slot(t) is not None:
        return False
    return any(k in t for k in STOP_KEYWORDS)


def parse_rules(text):
    """규칙으로 해석. 맞는 규칙이 없으면 None"""
    t = normalize(text)
    slot = find_slot(t)
    colors = find_colors(t)
    avoid_said = any(w in t for w in AVOID_WORDS)
    avoid = colors if avoid_said else []

    if slot is not None:
        if not protocol.SLOT_MIN <= slot <= protocol.SLOT_MAX:
            return Command("unknown", text=text, error="칸 번호 범위 밖: {}".format(slot))
        return Command("goal", "park", slot, avoid, text)
    if avoid:
        return Command("goal", "avoid", None, avoid, text)
    if any(w in t for w in STATUS_WORDS):
        return Command("goal", "status", text=text)
    if any(w in t for w in RESUME_WORDS):
        return Command("goal", "resume", text=text)
    if "따라" in t and ("가" in t or "주행" in t):
        return Command("goal", "go", text=text)
    return None


def from_json(obj, text):
    """LLM이 준 dict를 Command로. 형식이 틀리면 unknown"""
    if not isinstance(obj, dict):
        return Command("unknown", text=text, error="JSON 객체가 아님")
    action = obj.get("action")
    if action == "unknown" or action is None:
        return Command("unknown", text=text, used_llm=True)
    if action == "stop":
        return Command("stop", "stop", text=text, used_llm=True)
    slot = obj.get("slot")
    if isinstance(slot, str) and slot.isdigit():
        slot = int(slot)
    if action != "park":
        slot = None
    avoid = obj.get("avoid") or []
    if isinstance(avoid, str):
        avoid = [avoid]
    body = {"action": action, "slot": slot, "avoid": avoid}
    try:
        protocol.check_goal(body)
    except protocol.ProtocolError as error:
        return Command("unknown", text=text, used_llm=True, error=str(error))
    return Command("goal", action, slot, avoid, text, used_llm=True)


def extract_json(reply):
    """LLM 답에서 첫 번째 {...}를 꺼냅니다 (앞뒤 설명 문장 무시)."""
    start = reply.find("{")
    end = reply.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("JSON 없음")
    return json.loads(reply[start:end + 1])


class OllamaClient(object):
    """Ollama /api/generate 호출 (AGV/qt_controller의 LlmThread와 같은 방식)"""

    def __init__(self, host="http://127.0.0.1:11434", model="agv-qwen3", timeout=15.0, num_predict=64):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_predict = num_predict

    def generate(self, prompt):
        payload = json.dumps({"model": self.model, "prompt": prompt, "stream": False, "think": False,
                              "options": {"temperature": 0.1, "num_predict": self.num_predict}}).encode("utf-8")
        req = Request(self.host + "/api/generate", data=payload, headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8")).get("response", "").strip()


class CommandParser(object):
    def __init__(self, llm=None, use_llm=True):
        self.llm = llm
        self.use_llm = use_llm and llm is not None

    def parse(self, text):
        start = time.monotonic()
        cmd = self._parse(text)
        cmd.parse_ms = round((time.monotonic() - start) * 1000, 1)
        return cmd

    def _parse(self, text):
        if not normalize(text):
            return Command("unknown", text=text, error="빈 문장")
        if is_stop_keyword(text):
            return Command("stop", "stop", text=text)
        rule = parse_rules(text)
        if rule is not None:
            return rule
        if not self.use_llm:
            return Command("unknown", text=text, error="규칙에 맞지 않음 (LLM 꺼짐)")
        try:
            reply = self.llm.generate(LLM_PROMPT.format(text=text))
            return from_json(extract_json(reply), text)
        except Exception as error:      # 연결 실패·시간 초과·JSON 오류 모두 재질문
            log.warning("LLM 해석 실패: %s", error)
            return Command("unknown", text=text, used_llm=True, error="LLM 실패: {}".format(error))
