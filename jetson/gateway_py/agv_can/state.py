"""STM32 상태 메시지 해석과 최신 상태 보관

- 메시지마다 마지막 값, 받은 시각, 받은 개수, 롤링 카운터 오류 수를 기록합니다.
- 시각은 time.monotonic() 기준입니다(시스템 시계가 바뀌어도 나이 계산이 틀리지 않게).
- 값이 오래되면(주기의 3배 이상) 유효하지 않은 것으로 봅니다(README F14 '상태 유효성').
"""
import threading
import time

from . import dbc

STALE_FACTOR = 3.0          # 주기의 몇 배가 지나면 오래된 값으로 볼지
MIN_STALE_S = 0.1           # 최소 기준 (Linux 스케줄링 지연으로 10ms 메시지가 잠깐 늦어도 끊김으로 보지 않게)
EVENT_STALE_S = 1.0         # 주기가 없는(이벤트) 메시지에 쓰는 기준


class MessageTrack(object):
    """메시지 하나의 최신 값과 통계"""

    __slots__ = ("frame_id", "name", "cycle_s", "values", "raw", "rx_time", "count",
                 "counter_errors", "repeat_errors", "_last_counter", "counter_signal")

    def __init__(self, frame_id, name, cycle_s, counter_signal):
        self.frame_id = frame_id
        self.name = name
        self.cycle_s = cycle_s
        self.counter_signal = counter_signal
        self.values = None          # 신호 이름 → 물리값 (dict)
        self.raw = None             # 마지막 데이터 바이트
        self.rx_time = None         # 마지막 수신 시각 (monotonic)
        self.count = 0              # 받은 개수
        self.counter_errors = 0     # 카운터가 1보다 크게 건너뛴 횟수 (프레임 손실)
        self.repeat_errors = 0      # 카운터가 그대로인 횟수 (송신 측 멈춤 의심)
        self._last_counter = None

    def update(self, values, raw, now):
        if self.counter_signal is not None:
            c = int(values[self.counter_signal])
            if self._last_counter is not None:
                if c == self._last_counter:
                    self.repeat_errors += 1
                elif c != ((self._last_counter + 1) & 0x0F):
                    self.counter_errors += 1
            self._last_counter = c
        self.values = values
        self.raw = raw
        self.rx_time = now
        self.count += 1

    def age(self, now=None):
        """마지막 수신 뒤 지난 시간(초), 받은 적 없으면 None"""
        if self.rx_time is None:
            return None
        return (now if now is not None else time.monotonic()) - self.rx_time

    def stale_limit(self):
        if not self.cycle_s:
            return EVENT_STALE_S
        return max(self.cycle_s * STALE_FACTOR, MIN_STALE_S)

    def fresh(self, now=None):
        age = self.age(now)
        return age is not None and age < self.stale_limit()


class VehicleState(object):
    """STM32가 보낸 차량 상태 (스레드 안전)

    읽기 예
        st = gw.state
        st.estop_active(), st.motor(), st.front_distance_mm(), st.ecu_state()
    값이 없거나 오래되었으면 None을 돌려줍니다. ESTOP_STATUS는 비상정지 중에만 10ms마다 오므로,
    한동안 안 오면 '비활성'으로 봅니다(estop_active() → False).
    """

    def __init__(self, db):
        self._db = db
        self._lock = threading.Lock()
        self.tracks = {}
        for fid in dbc.RX_IDS:
            msg = db.get_message_by_frame_id(fid)
            self.tracks[fid] = MessageTrack(fid, msg.name, dbc.cycle_time_s(db, fid),
                                            dbc.COUNTER_SIGNAL.get(fid))
        self.unknown_frames = 0
        self.decode_errors = 0

    # ---------------------------------------------------------- 수신
    def feed(self, frame_id, data, now=None):
        """프레임 하나를 반영, 해석한 (이름, 값)을 돌려줌. 관심 없는 ID면 (None, None)"""
        now = now if now is not None else time.monotonic()
        track = self.tracks.get(frame_id)
        if track is None:
            with self._lock:
                self.unknown_frames += 1
            return None, None
        try:
            values = self._db.decode_message(frame_id, bytes(data), decode_choices=False)
        except Exception:  # 길이 오류 등
            with self._lock:
                self.decode_errors += 1
            return None, None
        with self._lock:
            track.update(values, bytes(data), now)
        return track.name, values

    # ---------------------------------------------------------- 공통 읽기
    def _fresh_values(self, frame_id, now=None):
        with self._lock:
            track = self.tracks[frame_id]
            if not track.fresh(now):
                return None
            return dict(track.values)

    def age(self, frame_id, now=None):
        with self._lock:
            return self.tracks[frame_id].age(now)

    # ---------------------------------------------------------- 신호별 읽기
    def estop(self, now=None):
        """(활성 여부, 원인). 최근 ESTOP_STATUS가 없으면 (False, NONE)"""
        v = self._fresh_values(dbc.ESTOP_STATUS, now)
        if v is None:
            return False, dbc.EstopCause.NONE
        return bool(v["EstopActive"]), int(v["EstopCause"])

    def estop_active(self, now=None):
        return self.estop(now)[0]

    def motor(self, now=None):
        """(왼쪽, 오른쪽) 적용 출력 %, 없으면 None"""
        v = self._fresh_values(dbc.MOTOR_STATUS, now)
        return None if v is None else (int(v["MotorLeft"]), int(v["MotorRight"]))

    def front_distance_mm(self, now=None):
        """전방 거리 mm. 측정 실패(0)거나 값이 없으면 None"""
        v = self._fresh_values(dbc.SENSOR_STATUS, now)
        if v is None or int(v["FrontDistance"]) == 0:
            return None
        return int(v["FrontDistance"])

    def attitude(self, now=None):
        """(롤, 피치) 도, 없으면 None"""
        v = self._fresh_values(dbc.SENSOR_STATUS, now)
        return None if v is None else (float(v["Roll"]), float(v["Pitch"]))

    def ecu_state(self, now=None):
        """EcuState 숫자, ECU_STATUS가 끊겼으면 None (STM32 생존 판단에 사용)"""
        v = self._fresh_values(dbc.ECU_STATUS, now)
        return None if v is None else int(v["EcuState"])

    def dtc_count(self, now=None):
        v = self._fresh_values(dbc.ECU_STATUS, now)
        return None if v is None else int(v["ActiveDtcCount"])

    def stm32_alive(self, now=None):
        return self.ecu_state(now) is not None

    def ready_to_drive(self, now=None):
        """ECU 정상이고 비상정지가 아님 (주행 명령을 보내도 되는 상태)"""
        return self.ecu_state(now) == dbc.EcuState.NORMAL and not self.estop_active(now)

    # ---------------------------------------------------------- 통계
    def stats(self):
        """메시지별 (개수, 나이, 카운터 손실, 카운터 반복)"""
        now = time.monotonic()
        with self._lock:
            return {t.name: {"count": t.count, "age": t.age(now), "lost": t.counter_errors,
                             "repeat": t.repeat_errors, "fresh": t.fresh(now)}
                    for t in self.tracks.values()}
