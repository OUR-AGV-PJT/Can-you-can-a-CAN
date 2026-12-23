"""음성 문장 → 내비게이션 명령 (docs/SAYPARK.md 4장, WBS #103·#107·#112)

처리 순서
  1. 키워드 정지: "정지·멈춰·브레이크·잠깐 서" 등은 LLM을 거치지 않고 바로 stop으로 처리합니다(#112).
  2. 규칙 해석: "주황색 칸에 주차해", "3번 칸에 주차해", "빨간 칸 피해", "출발" 같은 자주 쓰는 문장은
     규칙으로 바로 바꿉니다. 목표는 색 칸(빨강·주황·노랑·초록·파랑·보라)이 기본이고 칸 번호는 하위 호환입니다.
     Pi 5 로컬 LLM이 평균 6초 걸리므로(SAYPARK.md 8장) 지연을 줄이는 목적입니다.
  3. LLM 해석: 규칙으로 이해하지 못한 문장("보라색 하네 주하해"처럼 음성을 잘못 받아쓴 문장 포함)은 Ollama(agv-qwen3)에 물어 JSON을 받습니다.
     llm.remote_host(원격 LLM 서버, #128)가 있으면 먼저 부르고, 끊기거나 느리면 Pi 5 로컬 Ollama로
     자동 전환합니다(llm_client.FallbackLlm). 어느 쪽이 답했는지는 Command.llm_source에 남깁니다.
  4. 검사: action·목표 색·칸 번호·피할 색 이름을 protocol.check_goal로 확인하고, 맞지 않으면 unknown(재질문)입니다(#107).
"""
import json
import logging
import re
import time

from . import protocol
from .llm_client import SOURCE_LOCAL, SOURCE_REMOTE, FallbackLlm, LlmError, OllamaClient, make_llm   # noqa: F401  (OllamaClient는 다른 곳에서 씀)

log = logging.getLogger("saypark.command")

NO_PARK = "주차하라는 말이 없음"      # 색·칸은 알지만 할 일을 모르는 문장. LLM이 켜져 있으면 LLM에 다시 물음

STOP_KEYWORDS = ("정지", "멈춰", "멈춤", "멈추", "스톱", "그만", "stop", "브레이크")
# "서"는 "서쪽·서비스·서울"에도 들어가므로 낱자로 찾지 않고 정지로 쓰이는 꼴만 봅니다.
#   "잠깐 서", "잠깐 서 봐", "잠깐만 서 줘" / 문장 앞이나 띄어쓰기 뒤의 "서 봐", "서봐"
# 뒤에 다른 글자가 바로 붙으면("잠깐 서울", "서 봐야지"는 아님) 정지로 보지 않습니다.
_STOP_END = r"(?=$|[\s!?.,~])"
STOP_PATTERNS = (
    re.compile(r"잠깐(?:만)?\s*서(?:\s*(?:봐|줘)(?:요|라)?)?" + _STOP_END),
    re.compile(r"(?:^|\s)서\s*봐(?:요|라)?" + _STOP_END),
)
RESUME_WORDS = ("출발", "다시 가", "다시가", "계속 가", "재개", "가자", "가 줘", "가줘")
# 영어 출발 표현 ("stop"이 정지 키워드라 짝을 맞춤). 낱말 단위로만 찾습니다("restarting"·"started"는 아님).
# "go"는 "go"(선 따라가기 명령 이름)·"google"·"ago"와 헷갈려 넣지 않습니다.
_RESUME_EN = re.compile(r"(?<![a-z])(?:start|restart|resume|continue)(?![a-z])")
STATUS_WORDS = ("상태", "어디", "지금 뭐")
AVOID_WORDS = ("피해", "피하", "말고", "빼고", "제외")
# 색 칸을 목표로 삼는 말 ("주황색 칸에 주차해", "오렌지 칸으로 가")
PARK_WORDS = ("주차", "세워", "세우", "대 줘", "대줘", "넣어", "들어가")
# 칸 이름만으로는 출발하지 않습니다. 주차하거나 가라는 말이 함께 있어야 합니다("주황색 칸에 추천해"는 다시 묻기)
_MOVE_RE = re.compile(r"(?:으로|로|에|까지)\s*(?:좀\s*)?(?:가(?=$|[\s!?.,~]|줘|자|라|요|세요)|갈래|이동|차\s*대)|(?:으로|차\s*대)[\s!?.,~]*$")
_SLOT_STOP_RE = re.compile(r"멈춰|멈추|정지|서(?=$|[\s!?.,~])")      # "2번 칸에서 멈춰 서"
_NEGATIVE_RE = re.compile(r"지\s*(?:마(?!자)|말아|말라|않)|취소|금지")   # "주차하지 마" ("말고"는 피할 색에서 다룸)
# "빨강은 …", "파란 칸은 …"처럼 색 바로 뒤가 은·는이면 목표로 단정하지 않음 (피하라는 말이 뒤따르는 경우가 많음)
_TOPIC_RE = re.compile(r"^\s*(?:색)?\s*(?:칸|자리|구역|존)?\s*(?:은|는)(?![가-힣])")
_TARGET_RE = re.compile(r"^\s*(?:색)?\s*(?:칸|자리|구역|존)?\s*(?:에|으로|로)(?!\s*(?:는|은))")

COLOR_WORDS = {
    "red": ("빨간", "빨강", "적색", "레드"),
    "orange": ("주황", "오렌지"),
    "yellow": ("노란", "노랑", "황색", "옐로"),
    "green": ("초록", "녹색", "그린"),
    "blue": ("파란", "파랑", "청색", "블루"),
    "purple": ("보라", "자주색", "퍼플"),
}
# "빨간 칸에 멈춰"처럼 문장 전체가 "색 칸에 멈추라"는 말이면 정지가 아니라 그 칸에 주차하라는 뜻입니다.
# 다른 말이 섞이면 안전하게 정지로 봅니다.
_COLOR_STOP_RE = re.compile(
    r"(?:" + "|".join(w for words in COLOR_WORDS.values() for w in words) + r")\s*색?\s*(?:칸|자리|구역)\s*(?:에|에서)\s*"
    r"(?:멈춰|멈추|정지)\s*(?:서|줘|줘요|주세요|라|라고|세요|해|해줘|해 줘|하라고)?\s*[!?.,~]*")
KOREAN_NUMBERS = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9,
                  "한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4,
                  "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_SLOT_RE = re.compile(r"(\d+|하나|다섯|여섯|일곱|여덟|아홉|[일이삼사오육칠팔구한두세네둘셋넷])\s*번\s*(?:칸|자리|구역)?")

_COLOR_CHOICES = "|".join(protocol.COLORS)
LLM_PROMPT = (
    "너는 AGV 내비게이션 명령 변환기다. 작업자 문장을 JSON 한 줄로만 답한다.\n"
    "형식: {{\"action\": \"park|go|avoid|stop|resume|status|unknown\", "
    "\"color\": \"" + _COLOR_CHOICES + "\" 또는 null, \"slot\": 정수 또는 null, "
    "\"avoid\": [\"" + _COLOR_CHOICES + "\" ...]}}\n"
    "규칙: 색 칸에 세우라는 말은 park와 color(slot은 null). 몇 번 칸에 세우라는 말은 park와 slot(color는 null). "
    "특정 색 칸을 피하라는 말은 avoid 목록. 그냥 출발·계속은 resume. 목표 없이 따라가기는 go. "
    "관계없는 말은 unknown.\n"
    "문장: {text}\nJSON:"
)


class Command(object):
    """해석 결과

    kind: "stop"(키워드 정지), "goal"(NAV_GOAL로 보낼 명령), "unknown"(다시 묻기)
    source: 누가 해석했는지. "keyword"(정지 키워드), "rules"(규칙), "remote"(원격 LLM), "local"(로컬 LLM),
            "llm_fail"(LLM 모두 실패), ""(빈 문장 등)
    llm_fallback: 원격 LLM이 실패해서 로컬로 바꿔 부른 경우 True
    """

    def __init__(self, kind, action=None, slot=None, avoid=None, text="", used_llm=False,
                 parse_ms=0.0, error="", source="", llm_fallback=False, color=None):
        self.kind = kind
        self.action = action
        self.color = color              # park 색 목표 (protocol.COLORS), 칸 번호 목표면 None
        self.slot = slot
        self.avoid = list(avoid or [])
        self.text = text
        self.used_llm = used_llm
        self.parse_ms = parse_ms
        self.error = error
        self.source = source or ("llm" if used_llm else "")
        self.llm_fallback = llm_fallback
        self.refused = None             # 보내지 않은 이유 (app.handle_text의 check)

    @property
    def llm_source(self):
        """LLM이 답했으면 "remote"/"local", 아니면 """""
        return self.source if self.source in (SOURCE_REMOTE, SOURCE_LOCAL) else ""

    def goal_body(self):
        return protocol.goal_body(self.action, self.slot, self.avoid, self.text, color=self.color)

    def as_dict(self):
        return {"kind": self.kind, "action": self.action, "color": self.color, "slot": self.slot,
                "avoid": self.avoid}

    def log_dict(self):
        """PI_VOICE command 필드용: 해석 결과 + 해석한 쪽(원격·로컬·규칙) + 전환 여부"""
        out = self.as_dict()
        out.update({"source": self.source, "llm_source": self.llm_source, "llm_fallback": self.llm_fallback})
        if self.error:
            out["error"] = self.error
        return out

    def __repr__(self):
        return "Command({})".format(self.as_dict())


def normalize(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _color_hits(text):
    """[(위치, 색, 찾은 낱말)] 색마다 처음 나온 곳, 위치 순

    낱말이 겹치면 먼저 시작한 낱말만 씁니다. "주황색"의 "황색"(노랑)을 노란색으로 잡지 않기 위해서입니다.
    """
    occ = []
    for color, words in COLOR_WORDS.items():
        for w in words:
            start = text.find(w)
            while start >= 0:
                occ.append((start, -len(w), color, w))
                start = text.find(w, start + 1)
    found, taken_until, seen = [], -1, set()
    for start, neg_len, color, word in sorted(occ):
        if start < taken_until:
            continue                    # 앞 낱말과 겹침
        taken_until = start - neg_len
        if color not in seen:
            seen.add(color)
            found.append((start, color, word))
    return found


def find_colors(text):
    return [c for _, c, _ in _color_hits(text)]


def split_colors(text):
    """문장 속 색을 목표 색과 피할 색으로 나눕니다. (목표 색 목록, 피할 색 목록)

    색 낱말 뒤부터 다음 색 낱말 앞까지를 그 색의 구간으로 보고
      - 구간에 피하라는 말("피해·빼고·말고·제외")이 있으면 피할 색
      - 구간이 "에·으로·로"(예: "주황색 칸에")로 이어지거나 주차하라는 말이 있으면 목표 색
      - 둘 다 아니면 보류: 문장 어딘가에 주차하라는 말이 있고 목표 색이 없으면 목표 색,
        그렇지 않고 피하라는 말이 있으면 피할 색("노란 칸이랑 초록 칸은 빼고")
    """
    hits = _color_hits(text)
    targets, avoids, pending = [], [], []
    for i, (pos, color, word) in enumerate(hits):
        end = hits[i + 1][0] if i + 1 < len(hits) else len(text)
        seg = text[pos + len(word):end]
        slot_match = _SLOT_RE.search(seg)
        if slot_match:
            seg = seg[:slot_match.start()]  # 칸 번호 뒤의 "세워"는 번호 목표의 말 ("빨강은 건너뛰고 6번에 세워")
        if any(w in seg for w in AVOID_WORDS):
            avoids.append((pos, color))
        elif _TARGET_RE.search(seg) or (any(w in seg for w in PARK_WORDS) and not _TOPIC_RE.search(seg)):
            targets.append((pos, color))
        else:
            pending.append((pos, color))
    if pending:
        if not targets and find_slot(text) is None and any(w in text for w in PARK_WORDS):
            targets += pending
        elif any(w in text for w in AVOID_WORDS):
            avoids += pending
    return [c for _, c in sorted(targets)], [c for _, c in sorted(avoids)]


def find_slot(text):
    match = _SLOT_RE.search(text)
    if not match:
        return None
    token = match.group(1)
    value = int(token) if token.isdigit() else KOREAN_NUMBERS.get(token)
    return value


def is_color_stop(text):
    """"빨간 칸에 멈춰"처럼 색 칸에 멈추라는 문장"""
    return _COLOR_STOP_RE.fullmatch(normalize(text)) is not None


def is_stop_keyword(text):
    """정지 키워드. "정지선", "멈춰 서" 같은 주차 표현과 섞이면 규칙 해석에 맡깁니다."""
    t = normalize(text)
    if find_slot(t) is not None or is_color_stop(t):
        return False
    return any(k in t for k in STOP_KEYWORDS) or any(p.search(t) for p in STOP_PATTERNS)


def parse_rules(text):
    """규칙으로 해석. 맞는 규칙이 없으면 None"""
    t = normalize(text)
    slot = find_slot(t)
    colors = find_colors(t)
    avoid_said = any(w in t for w in AVOID_WORDS)
    targets, avoid_colors = split_colors(t)

    if _NEGATIVE_RE.search(t) and not avoid_said:
        if colors and not any(w in t for w in PARK_WORDS + RESUME_WORDS):
            return Command("goal", "avoid", None, colors, text)     # "초록색 자리는 가지 마"
        return Command("unknown", text=text, error="하지 말라는 말이 있음")
    asked = any(w in t for w in PARK_WORDS) or _MOVE_RE.search(t) or is_color_stop(t)
    if targets and not asked:
        return Command("unknown", text=text, error=NO_PARK)
    if targets:
        # 색 목표가 기본. 칸 번호가 같이 나와도 색으로 찾습니다.
        if len(targets) > 1:
            return Command("unknown", text=text, error="목표 색이 둘 이상: {}".format(targets))
        return Command("goal", "park", None, avoid_colors, text, color=targets[0])
    avoid = colors if avoid_said else []
    if slot is not None:
        if not protocol.SLOT_MIN <= slot <= protocol.SLOT_MAX:
            return Command("unknown", text=text, error="칸 번호 범위 밖: {}".format(slot))
        if not asked and not _SLOT_STOP_RE.search(t):
            return Command("unknown", text=text, error=NO_PARK)
        return Command("goal", "park", slot, avoid, text)
    if avoid:
        return Command("goal", "avoid", None, avoid, text)
    if any(w in t for w in STATUS_WORDS):
        return Command("goal", "status", text=text)
    if any(w in t for w in RESUME_WORDS) or _RESUME_EN.search(t):
        return Command("goal", "resume", text=text)
    if "따라" in t and ("가" in t or "주행" in t):
        return Command("goal", "go", text=text)
    return None


def from_json(obj, text, source="llm"):
    """LLM이 준 dict를 Command로. 형식이 틀리면 unknown. source는 답한 쪽("remote"/"local")"""
    if not isinstance(obj, dict):
        return Command("unknown", text=text, used_llm=True, error="JSON 객체가 아님", source=source)
    action = obj.get("action")
    if action == "unknown" or action is None:
        return Command("unknown", text=text, used_llm=True, source=source)
    if action == "stop":
        return Command("stop", "stop", text=text, used_llm=True, source=source)
    slot = obj.get("slot")
    if isinstance(slot, str) and slot.isdigit():
        slot = int(slot)
    color = obj.get("color") or None
    if action != "park":
        slot = None
        color = None
    elif color is not None:
        slot = None                     # 색 목표가 있으면 색으로 찾음 (protocol: 둘 중 하나만)
    avoid = obj.get("avoid") or []
    if isinstance(avoid, str):
        avoid = [avoid]
    body = {"action": action, "color": color, "slot": slot, "avoid": avoid}
    try:
        protocol.check_goal(body)
    except protocol.ProtocolError as error:
        return Command("unknown", text=text, used_llm=True, error=str(error), source=source)
    return Command("goal", action, slot, avoid, text, used_llm=True, source=source, color=color)


def same_target(cmd, text):
    """LLM이 고른 목표가 문장에 나온 색·칸 번호와 맞는지. 다르면 엉뚱한 칸으로 가지 않게 버립니다.
    문장에서 색·번호를 찾지 못했으면("포라색", "셋째") LLM의 답을 믿습니다."""
    t = normalize(text)
    colors, slot = find_colors(t), find_slot(t)
    if cmd.color is not None:
        return not colors or cmd.color in colors
    return cmd.slot == slot if slot is not None else not colors or bool(cmd.avoid)


def extract_json(reply):
    """LLM 답에서 첫 번째 {...}를 꺼냅니다 (앞뒤 설명 문장 무시)."""
    start = reply.find("{")
    end = reply.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("JSON 없음")
    return json.loads(reply[start:end + 1])


class CommandParser(object):
    """llm은 FallbackLlm(원격 → 로컬) 또는 generate(prompt)만 있는 객체(OllamaClient, 시험용 가짜)"""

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
            return Command("stop", "stop", text=text, source="keyword")
        rule = parse_rules(text)
        if rule is not None and not (self.use_llm and rule.error == NO_PARK):
            rule.source = "rules"
            return rule
        if not self.use_llm:
            return Command("unknown", text=text, error="규칙에 맞지 않음 (LLM 꺼짐)", source="rules")
        prompt = LLM_PROMPT.format(text=text)
        try:
            if hasattr(self.llm, "generate_ex"):
                reply, source = self.llm.generate_ex(prompt)
            else:
                reply, source = self.llm.generate(prompt), SOURCE_LOCAL
        except Exception as error:      # 원격·로컬 모두 연결 실패·시간 초과면 재질문
            log.warning("LLM 해석 실패: %s", error)
            return Command("unknown", text=text, used_llm=True, error="LLM 실패: {}".format(error),
                           source="llm_fail", llm_fallback=getattr(self.llm, "last_fallback", False))
        fallback = getattr(self.llm, "last_fallback", False)
        try:
            cmd = from_json(extract_json(reply), text, source)
        except ValueError as error:     # JSON이 아니거나 깨짐 → 재질문 (서버 장애가 아니므로 전환 안 함)
            log.warning("LLM 답 해석 실패(%s): %r", source, reply)
            cmd = Command("unknown", text=text, used_llm=True, error="LLM 실패: {}".format(error), source=source)
        if cmd.action == "park" and not same_target(cmd, text):
            log.warning("LLM 목표가 문장과 다름: %r → %s", text, cmd)
            cmd = Command("unknown", text=text, used_llm=True, error="LLM 목표가 문장의 색·칸과 다름", source=source)
        cmd.llm_fallback = fallback
        return cmd
