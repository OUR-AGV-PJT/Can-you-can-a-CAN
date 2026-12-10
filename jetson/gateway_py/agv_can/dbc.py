"""DBC 로드와 메시지·값 상수 (can/control.dbc 기준)

- DBC 경로: 환경 변수 AGV_DBC가 있으면 그 파일, 없으면 이 파일에서 위로 올라가며 can/control.dbc를 찾습니다.
- 상수 이름은 DBC의 메시지·VAL_ 이름과 같게 둡니다. DBC를 바꾸면 여기도 함께 확인합니다.
"""
import os

import cantools

# ---------------------------------------------------------------- CAN ID
ESTOP_STATUS = 0x010
JETSON_HEARTBEAT = 0x080
DRIVE_CMD = 0x100
STOP_REQUEST = 0x110
MOTOR_STATUS = 0x200
SENSOR_STATUS = 0x220
ECU_STATUS = 0x300
LOG_DATA = 0x400

# Jetson이 받는 메시지 (STM32 → Jetson)
RX_IDS = (ESTOP_STATUS, MOTOR_STATUS, SENSOR_STATUS, ECU_STATUS, LOG_DATA)

# 메시지별 롤링 카운터 신호 이름 (LOG_DATA는 LogSeq로 따로 처리)
COUNTER_SIGNAL = {
    ESTOP_STATUS: "EstopCounter",
    JETSON_HEARTBEAT: "HbCounter",
    DRIVE_CMD: "DriveCounter",
    STOP_REQUEST: "StopCounter",
    MOTOR_STATUS: "MotorCounter",
    SENSOR_STATUS: "SensorCounter",
    ECU_STATUS: "EcuCounter",
}


# ---------------------------------------------------------------- 값 테이블 (VAL_)
class EstopCause:
    NONE = 0
    OBSTACLE = 1
    HEARTBEAT_TIMEOUT = 2
    STOP_REQUEST = 3
    TILT = 4
    COLLISION = 5


class JetsonState:
    INIT = 0
    RUNNING = 1
    DEGRADED = 2
    SHUTDOWN = 3


class DriveMode:
    STOP = 0
    MANUAL = 1
    LANE_KEEP = 2
    FOLLOW = 3


class StopReason:
    NONE = 0
    STOP_SIGN = 1
    OBJECT = 2
    OPERATOR = 3


class EcuState:
    INIT = 0
    NORMAL = 1
    SAFE_STOP = 2
    FAULT = 3


def value_name(cls, value):
    """값 테이블 클래스에서 숫자의 이름을 찾음 (없으면 '?<숫자>')"""
    for key, val in vars(cls).items():
        if not key.startswith("_") and val == value:
            return key
    return "?{}".format(value)


def parse_value(cls, text):
    """'LANE_KEEP'이나 '2'를 숫자로 바꿈"""
    text = str(text).strip()
    if text.isdigit():
        return int(text)
    try:
        return getattr(cls, text.upper())
    except AttributeError:
        raise ValueError("{}에 없는 값: {}".format(cls.__name__, text))


# ---------------------------------------------------------------- DBC 로드
def find_dbc(start=None):
    """AGV_DBC 또는 상위 폴더의 can/control.dbc 경로"""
    env = os.environ.get("AGV_DBC")
    if env:
        return env
    here = os.path.abspath(start or os.path.dirname(__file__))
    while True:
        cand = os.path.join(here, "can", "control.dbc")
        if os.path.isfile(cand):
            return cand
        parent = os.path.dirname(here)
        if parent == here:
            raise FileNotFoundError("can/control.dbc를 찾지 못함 (AGV_DBC 환경 변수로 지정)")
        here = parent


_db_cache = {}


def load_db(path=None):
    """cantools 데이터베이스 (경로별로 한 번만 읽음)"""
    path = path or find_dbc()
    if path not in _db_cache:
        _db_cache[path] = cantools.database.load_file(path, encoding="utf-8")  # 한글 주석
    return _db_cache[path]


def cycle_time_s(db, frame_id):
    """DBC의 GenMsgCycleTime (초), 이벤트 메시지는 None"""
    msg = db.get_message_by_frame_id(frame_id)
    return (msg.cycle_time / 1000.0) if msg.cycle_time else None
