"""SayPark Pi 5 ↔ Jetson Wi-Fi 메시지 정의 (docs/SAYPARK.md 5장)

이 파일은 raspberrypi5/saypark_pi/protocol.py와 jetson/saypark/saypark_bridge/protocol.py에
똑같이 들어 있습니다. 한쪽을 고치면 다른 쪽도 같이 고칩니다(시험에서 두 파일이 같은지 확인).
Jetson(Python 3.6)에서도 돌아가야 하므로 3.6 문법만 씁니다.

메시지는 MQTT 토픽 + JSON입니다. 모든 메시지에 공통 머리를 붙입니다.
    {"v": 1, "src": "pi5", "seq": 12, "ts": 1766300000.123, ...본문}
  - seq: 보내는 쪽이 토픽마다 1씩 올리는 순번 (빠짐·중복 확인)
  - ts : 보내는 쪽 시각(로그용). 두 기기 시계가 다를 수 있으므로 오래된 정보 판단은
         받는 쪽이 받은 시각(monotonic)으로 합니다.
"""
import json
import time

VERSION = 1

# ---------------------------------------------------------------- 토픽
TOPIC_PI_STOP = "saypark/pi/stop"            # Pi 5 → Jetson, 이벤트, QoS 1
TOPIC_NAV_GOAL = "saypark/nav/goal"          # Pi 5 → Jetson, 이벤트, QoS 1
TOPIC_SLOT_STATUS = "saypark/slot/status"    # Pi 5 → Jetson, 100ms, QoS 0
TOPIC_NAV_STATUS = "saypark/nav/status"      # Jetson → Pi 5, 100ms, QoS 0
TOPIC_PI_HEARTBEAT = "saypark/pi/heartbeat"  # Pi 5 → Jetson, 100ms, QoS 0
TOPIC_PI_VOICE = "saypark/pi/voice"          # Pi 5 → Jetson, 이벤트, QoS 0 (로그용)

QOS = {
    TOPIC_PI_STOP: 1,
    TOPIC_NAV_GOAL: 1,
    TOPIC_SLOT_STATUS: 0,
    TOPIC_NAV_STATUS: 0,
    TOPIC_PI_HEARTBEAT: 0,
    TOPIC_PI_VOICE: 0,
}

# ---------------------------------------------------------------- 주기·시간 기준 (초)
SLOT_PERIOD_S = 0.1          # SLOT_STATUS 송신 주기
HEARTBEAT_PERIOD_S = 0.1     # PI_HEARTBEAT 송신 주기
NAV_STATUS_PERIOD_S = 0.1    # NAV_STATUS 송신 주기
SLOT_STALE_S = 0.3           # 이보다 오래된 칸 정보는 쓰지 않음 (SAYPARK.md 3장)
PI_HEARTBEAT_TIMEOUT_S = 0.5  # Wi-Fi 지연을 고려한 초안. 실측 후 확정 (SAYPARK.md 5장)
NAV_STATUS_TIMEOUT_S = 1.0   # Pi 5가 Jetson 연결 끊김으로 판단하는 시간

# ---------------------------------------------------------------- 명령 값
ACTIONS = ("park", "go", "avoid", "stop", "resume", "status")
# 칸 색 6종 (칸은 색으로만 구분). Pi 5의 칸 인식 모델(saypark_pi/slotnet.json)의 분류 순서와 같아야 합니다.
COLORS = ("red", "orange", "yellow", "green", "blue", "purple")
SLOT_MIN = 1
SLOT_MAX = 9

# Jetson 내비게이션 상태 (NAV_STATUS.state)
# 후진 주차 흐름 (Pi 카메라는 차량 뒤에 달려 뒤쪽 바닥을 봄, docs/SAYPARK.md 3.1)
#   SEARCH ─(뒤 카메라에 목표 칸)→ FOUND(정지·잠깐 대기) → REVERSING(똑바로 천천히 후진)
#          ─(목표 칸이 계속 보이다가 안 보임)→ PARKED
#   FOUND·REVERSING 중 보호 장치에 걸리면 PARK_FAILED (정지)
NAV_IDLE = "IDLE"              # 목표 없음, 선 따라가기 기본 주행
NAV_SEARCH = "SEARCH"          # 목표 칸을 찾으며 선 따라 전진
NAV_FOUND = "FOUND"            # 뒤 카메라에 목표 칸이 보여 정지, 후진 전 대기
NAV_REVERSING = "REVERSING"    # 조향 없이 낮은 출력으로 후진 중
NAV_PARKED = "PARKED"          # 후진 중 보이던 칸이 차체 밑으로 들어가 안 보임 → 주차 완료, 정지
NAV_PARK_FAILED = "PARK_FAILED"  # 후진 중 보호 장치(시간 초과·칸 정보 끊김·처음부터 안 보임 등)로 정지
NAV_AVOID_STOP = "AVOID_STOP"  # 피할 색 칸이 보여 정지 (범위 축소안, #115)
NAV_VOICE_STOP = "VOICE_STOP"  # 음성 정지 요청으로 정지
NAV_PI_LOST = "PI_LOST"        # 전진 탐색 중 Pi 하트비트 끊김으로 목표 취소
NAV_FAILED = "FAILED"          # 제한 시간 안에 목표 칸을 찾지 못함
NAV_STATES = (NAV_IDLE, NAV_SEARCH, NAV_FOUND, NAV_REVERSING, NAV_PARKED, NAV_PARK_FAILED,
              NAV_AVOID_STOP, NAV_VOICE_STOP, NAV_PI_LOST, NAV_FAILED)

# VOICE_STATE.result
VOICE_OK = "OK"
VOICE_KEYWORD_STOP = "KEYWORD_STOP"
VOICE_UNKNOWN = "UNKNOWN"
VOICE_STT_FAIL = "STT_FAIL"
VOICE_LLM_FAIL = "LLM_FAIL"


class ProtocolError(ValueError):
    """메시지 형식이 맞지 않음"""


class SeqCounter(object):
    """토픽마다 따로 올리는 순번 (0~65535 반복)"""

    def __init__(self):
        self._seq = {}

    def next(self, topic):
        value = self._seq.get(topic, -1) + 1
        if value > 0xFFFF:
            value = 0
        self._seq[topic] = value
        return value


def encode(topic, body, src, seq, now=None):
    """본문 dict에 공통 머리를 붙여 JSON 바이트로 만듭니다."""
    msg = {"v": VERSION, "src": src, "seq": int(seq),
           "ts": round(time.time() if now is None else now, 3)}
    msg.update(body)
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def decode(topic, payload):
    """JSON을 읽고 토픽별 형식을 검사해 dict로 돌려줍니다. 맞지 않으면 ProtocolError."""
    try:
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8")
        msg = json.loads(payload)
    except (UnicodeDecodeError, ValueError) as error:
        raise ProtocolError("JSON이 아님: {}".format(error))
    if not isinstance(msg, dict):
        raise ProtocolError("객체가 아님")
    if msg.get("v") != VERSION:
        raise ProtocolError("버전이 다름: {}".format(msg.get("v")))
    if not isinstance(msg.get("seq"), int):
        raise ProtocolError("seq 없음")
    checker = _CHECKERS.get(topic)
    if checker is not None:
        checker(msg)
    return msg


# ---------------------------------------------------------------- 본문 만들기
def stop_body(stop, source="voice_keyword"):
    return {"stop": bool(stop), "source": source}


def goal_body(action, slot=None, avoid=None, text="", color=None):
    """NAV_GOAL 본문

    park 목표는 색(color) 또는 칸 번호(slot) 중 **하나만** 씁니다. 기본은 색 목표입니다.
        {"action": "park", "color": "orange", "slot": null, ...}   "주황색 칸에 주차해"
        {"action": "park", "color": null, "slot": 3, ...}          "3번 칸에 주차해" (하위 호환)
    칸 번호 목표는 Pi 비전이 SLOT_STATUS.slot에 넣는 번호(vision.slot_colors 색 → 번호)와 비교합니다.
    """
    body = {"action": action, "color": color, "slot": slot, "avoid": list(avoid or []), "text": text}
    check_goal(body)
    return body


def slot_body(detected, slot=None, color=None, offset=0.0, near=0.0, confidence=0.0):
    """칸 인식 결과 (Pi 카메라는 차량 **뒤**에 달려 뒤쪽 바닥을 봅니다)

    slot  : vision.slot_colors로 색에서 바꾼 칸 번호 (없으면 null). 판단은 색으로 합니다.
    offset: 칸 중심의 좌우 위치. **카메라 화면 기준** -1 화면 왼쪽 끝 ~ +1 화면 오른쪽 끝, 0 = 가운데.
            카메라가 뒤를 보므로 차량 진행 방향 기준으로는 좌우가 반대입니다(+ = 화면 오른쪽 = 차량 왼쪽).
            후진은 조향 없이 똑바로 하므로 offset은 발견 판단(칸이 선 위 정면인지)과 기록에만 씁니다.
    near  : 칸 아래쪽 끝이 화면 아래에서 얼마나 가까운지 (0 = 화면 위 = 차량에서 먼 쪽,
            1 = 화면 맨 아래 = 뒤 범퍼 바로 뒤). 후진하면 칸이 화면 아래로 내려오며 near가 커지고,
            차체 밑으로 들어가면 화면에서 사라집니다(detected false) → 주차 완료 판단.
    """
    return {"detected": bool(detected), "slot": slot, "color": color,
            "offset": round(float(offset), 3), "near": round(float(near), 3),
            "confidence": round(float(confidence), 3)}


def nav_status_body(state, goal_slot=None, avoid=None, estop=False, estop_cause="NONE",
                    pi_link=True, detail="", goal_color=None):
    """detail: 실패·정지 이유 등 사람이 읽는 설명 (예: "후진 시간 초과")"""
    return {"state": state, "goal_color": goal_color, "goal_slot": goal_slot, "avoid": list(avoid or []),
            "estop": bool(estop), "estop_cause": estop_cause, "pi_link": bool(pi_link),
            "detail": detail}


def heartbeat_body(stt="ok", vision="ok", tts="ok"):
    return {"stt": stt, "vision": vision, "tts": tts}


def voice_body(text, result, stt_ms=None, parse_ms=None, used_llm=False, command=None):
    return {"text": text, "result": result, "stt_ms": stt_ms, "parse_ms": parse_ms,
            "used_llm": bool(used_llm), "command": command}


# ---------------------------------------------------------------- 형식 검사
def check_goal(msg):
    action = msg.get("action")
    if action not in ACTIONS:
        raise ProtocolError("알 수 없는 action: {}".format(action))
    slot = msg.get("slot")
    color = msg.get("color")            # 색 목표가 없던 옛 메시지는 color 키가 없음 → None
    if action == "park":
        if color is not None and slot is not None:
            raise ProtocolError("park에는 색(color)과 칸 번호(slot) 중 하나만 씀")
        if color is None and slot is None:
            raise ProtocolError("park에는 목표 색 또는 {}~{} 칸 번호가 필요함".format(SLOT_MIN, SLOT_MAX))
        if color is not None and color not in COLORS:
            raise ProtocolError("목표 색 이름이 잘못됨: {}".format(color))
        if slot is not None and (not isinstance(slot, int) or isinstance(slot, bool)
                                 or not SLOT_MIN <= slot <= SLOT_MAX):
            raise ProtocolError("park 칸 번호는 {}~{}: {}".format(SLOT_MIN, SLOT_MAX, slot))
    else:
        if slot is not None:
            raise ProtocolError("{}에는 칸 번호를 쓰지 않음".format(action))
        if color is not None:
            raise ProtocolError("{}에는 목표 색을 쓰지 않음".format(action))
    avoid = msg.get("avoid", [])
    if not isinstance(avoid, list) or any(c not in COLORS for c in avoid):
        raise ProtocolError("avoid 색 이름이 잘못됨: {}".format(avoid))
    if action == "avoid" and not avoid:
        raise ProtocolError("avoid에는 피할 색이 하나 이상 필요함")
    if color is not None and color in avoid:
        raise ProtocolError("목표 색({})을 피할 색에 넣을 수 없음".format(color))


def _check_stop(msg):
    if not isinstance(msg.get("stop"), bool):
        raise ProtocolError("stop은 true/false")


def _check_slot(msg):
    if not isinstance(msg.get("detected"), bool):
        raise ProtocolError("detected는 true/false")
    if msg["detected"]:
        if msg.get("color") not in COLORS:
            raise ProtocolError("칸 색이 잘못됨: {}".format(msg.get("color")))
        for key, low, high in (("offset", -1.0, 1.0), ("near", 0.0, 1.0), ("confidence", 0.0, 1.0)):
            value = msg.get(key)
            if not isinstance(value, (int, float)) or not low <= value <= high:
                raise ProtocolError("{} 범위 밖: {}".format(key, value))


def _check_nav_status(msg):
    if msg.get("state") not in NAV_STATES:
        raise ProtocolError("알 수 없는 state: {}".format(msg.get("state")))


_CHECKERS = {
    TOPIC_PI_STOP: _check_stop,
    TOPIC_NAV_GOAL: check_goal,
    TOPIC_SLOT_STATUS: _check_slot,
    TOPIC_NAV_STATUS: _check_nav_status,
}
