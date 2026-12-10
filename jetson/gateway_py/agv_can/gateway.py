"""Jetson CAN 게이트웨이 (README F12 1차, #37)

하는 일
  - 20ms마다 JETSON_HEARTBEAT(0x080)와 DRIVE_CMD(0x100)를 송신합니다. 롤링 카운터는 프레임마다 +1.
  - 정지 요청이 바뀌면 STOP_REQUEST(0x110)를 한 번 송신합니다(DBC: Event).
  - STM32 상태(0x010, 0x200, 0x220, 0x300, 0x400)를 받아 VehicleState에 반영합니다.

안전 장치
  - 판단 로직이 cmd_timeout(기본 0.3초) 동안 set_drive()를 부르지 않으면 DRIVE_CMD 출력·조향을 0으로 바꾸고
    JetsonState를 DEGRADED로 보냅니다. 판단 스레드가 멈췄는데 마지막 명령이 계속 나가는 것을 막습니다.
    모드는 그대로 둡니다(STOP은 비상정지 해제 명령이므로 저절로 보내지 않음).
    (게이트웨이 프로세스 전체가 멈추면 하트비트가 끊겨 STM32가 200ms 안에 정지합니다. README F7)
  - 주행 명령 값은 -100~100으로 잘라서 보냅니다.

사용
    from agv_can import CanGateway, DriveMode
    gw = CanGateway(channel="vcan0")
    gw.start()
    gw.set_drive(30, 0, DriveMode.LANE_KEEP)     # 판단 루프에서 매 프레임 호출
    print(gw.state.motor(), gw.state.estop())
    gw.stop()
"""
import logging
import threading
import time

from . import dbc
from .bus import open_bus, make_message
from .dbc import DriveMode, EstopCause, JetsonState, StopReason
from .state import VehicleState

log = logging.getLogger("agv_can.gateway")

PERIOD_S = 0.02             # 하트비트·DRIVE_CMD 주기 (DBC GenMsgCycleTime 20ms)
CMD_TIMEOUT_S = 0.3         # 판단 로직이 이 시간 동안 명령을 안 주면 STOP
SHUTDOWN_STOP_FRAMES = 3    # 종료할 때 STOP 명령을 몇 번 보내고 멈출지
CLAMP_WARN_INTERVAL_S = 5.0 # 값 잘림 경고 간격


def clamp(value, low=-100, high=100):
    return int(max(low, min(high, round(value))))


class TxStats(object):
    """송신 주기 통계 (하트비트 기준)"""

    def __init__(self):
        self.frames = 0
        self.overruns = 0           # 한 주기 넘게 늦은 횟수
        self.max_interval = 0.0
        self.send_errors = 0
        self.cmd_timeouts = 0
        self.clamped = 0                # 명령 값이 ±100을 넘어 잘린 횟수
        self.cmd_gap_max = 0.0          # 판단 로직의 set_drive() 호출 간격 최댓값 (초)
        self._last = None

    def tick(self, now, period):
        if self._last is not None:
            interval = now - self._last
            self.max_interval = max(self.max_interval, interval)
            if interval > 2 * period:
                self.overruns += 1
        self._last = now
        self.frames += 1

    def as_dict(self):
        return {"frames": self.frames, "overruns": self.overruns,
                "max_interval_ms": round(self.max_interval * 1000, 1),
                "send_errors": self.send_errors, "cmd_timeouts": self.cmd_timeouts,
                "clamped": self.clamped, "cmd_gap_max_ms": round(self.cmd_gap_max * 1000, 1)}


class CanGateway(object):
    """하트비트·주행 명령 송신과 STM32 상태 수신

    콜백 (수신 스레드에서 호출되므로 짧게 처리)
      on_estop(active, cause)      비상정지 상태가 바뀔 때
      on_stm32_link(alive)         ECU_STATUS가 끊기거나(False) 다시 올 때(True)
      on_log_batch(records)        LOG_DATA 전송이 끝났을 때 (LogLast=1), 레코드 dict 목록
    """

    def __init__(self, channel="vcan0", interface="socketcan", bus=None, db=None,
                 period=PERIOD_S, cmd_timeout=CMD_TIMEOUT_S,
                 on_estop=None, on_stm32_link=None, on_log_batch=None):
        self.db = db or dbc.load_db()
        self._own_bus = bus is None
        self.bus = bus or open_bus(channel, interface, rx_ids=dbc.RX_IDS)
        self.period = period
        self.cmd_timeout = cmd_timeout
        self.state = VehicleState(self.db)
        self.tx_stats = TxStats()

        self.on_estop = on_estop
        self.on_stm32_link = on_stm32_link
        self.on_log_batch = on_log_batch

        self._lock = threading.Lock()
        self._tx_lock = threading.Lock()
        self._speed = 0
        self._steer = 0
        self._mode = DriveMode.STOP
        self._cmd_time = None           # 마지막 set_drive 시각 (None = 아직 없음 → STOP)
        self._jetson_state = JetsonState.INIT
        self._stop_active = False
        self._stop_reason = StopReason.NONE

        self._hb_counter = 0
        self._drive_counter = 0
        self._stop_counter = 0
        self._last_sent = None          # 마지막으로 보낸 (speed, steer, mode, jetson_state)
        self._expired = False           # 직전 송신 때 명령 시간 초과였는지
        self._last_clamp_warn = None

        self._estop_seen = (False, EstopCause.NONE)
        self._link_alive = None
        self._log_records = []

        self._running = False
        self._paused = False
        self._tx_thread = None
        self._rx_thread = None

    # ================================================================ 시작·종료
    def start(self, jetson_state=JetsonState.RUNNING):
        self._jetson_state = jetson_state
        self._running = True
        self._rx_thread = threading.Thread(target=self._rx_loop, name="agv-can-rx")
        self._tx_thread = threading.Thread(target=self._tx_loop, name="agv-can-tx")
        self._rx_thread.daemon = True
        self._tx_thread.daemon = True
        self._rx_thread.start()
        self._tx_thread.start()
        return self

    def stop(self):
        """STOP 명령을 몇 번 보내고 송수신을 멈춤. 이후 STM32는 하트비트 끊김으로 정지 상태를 유지합니다."""
        if not self._running:
            return
        with self._lock:
            self._jetson_state = JetsonState.SHUTDOWN
            self._mode = DriveMode.STOP
            self._speed = self._steer = 0
            self._cmd_time = time.monotonic()
        time.sleep(self.period * SHUTDOWN_STOP_FRAMES)
        self._running = False
        for th in (self._tx_thread, self._rx_thread):
            if th is not None:
                th.join(1.0)
        if self._own_bus:
            self.bus.shutdown()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def pause_tx(self, paused=True):
        """송신 일시 중지 (하트비트 끊김 시험용)"""
        self._paused = paused

    # ================================================================ 명령 입력 (판단 로직이 호출)
    def set_drive(self, speed, steer, mode=DriveMode.LANE_KEEP):
        """목표 출력(%, +전진), 조향량(%, +오른쪽), 주행 모드. 매 판단 주기마다 호출합니다.

        ±100을 넘는 값은 잘라서 보내고, 잘린 횟수를 tx_stats.clamped에 세며 5초에 한 번 경고합니다.
        호출 간격 최댓값은 tx_stats.cmd_gap_max에 남깁니다(모델이 느려졌는지 확인용).
        """
        now = time.monotonic()
        c_speed, c_steer = clamp(speed), clamp(steer)
        if c_speed != int(round(speed)) or c_steer != int(round(steer)):
            self.tx_stats.clamped += 1
            if self._last_clamp_warn is None or now - self._last_clamp_warn >= CLAMP_WARN_INTERVAL_S:
                self._last_clamp_warn = now
                log.warning("명령 값이 범위를 넘어 잘림: 출력 %.0f→%d, 조향 %.0f→%d (누적 %d회)",
                            speed, c_speed, steer, c_steer, self.tx_stats.clamped)
        with self._lock:
            if self._cmd_time is not None:
                self.tx_stats.cmd_gap_max = max(self.tx_stats.cmd_gap_max, now - self._cmd_time)
            self._speed = c_speed
            self._steer = c_steer
            self._mode = int(mode)
            self._cmd_time = now

    def stop_drive(self):
        """STOP 명령. 비상정지 원인이 해소된 뒤 STOP을 보내면 STM32가 비상정지를 해제합니다(README 5.3)."""
        self.set_drive(0, 0, DriveMode.STOP)

    def set_jetson_state(self, state):
        with self._lock:
            self._jetson_state = int(state)

    def request_stop(self, reason=StopReason.STOP_SIGN):
        """정지 요청 (표지판 등). 상태가 바뀔 때만 STOP_REQUEST를 송신합니다."""
        self._set_stop_request(True, reason)

    def release_stop(self):
        """정지 요청 해제"""
        self._set_stop_request(False, StopReason.NONE)

    @property
    def stop_requested(self):
        return self._stop_active

    def _set_stop_request(self, active, reason):
        with self._lock:
            if self._stop_active == active and self._stop_reason == reason:
                return
            self._stop_active = active
            self._stop_reason = int(reason)
        data = self.db.encode_message(dbc.STOP_REQUEST, {
            "StopRequest": int(active), "StopReason": int(reason), "StopCounter": self._stop_counter})
        self._stop_counter = (self._stop_counter + 1) & 0x0F
        self._send(dbc.STOP_REQUEST, data)
        log.info("STOP_REQUEST %s (%s)", int(active), dbc.value_name(StopReason, reason))

    def current_command(self):
        """지금 송신 중인 (speed, steer, mode, jetson_state)"""
        return self._last_sent

    # ================================================================ 송신
    def _send(self, frame_id, data):
        try:
            with self._tx_lock:
                self.bus.send(make_message(frame_id, data))
            return True
        except Exception as exc:  # 버스 오프, 송신 버퍼 가득 등
            self.tx_stats.send_errors += 1
            log.warning("송신 실패 0x%03X: %s", frame_id, exc)
            return False

    def _command_snapshot(self, now):
        """송신할 명령. 판단 로직의 명령이 오래되었으면 출력 0 + DEGRADED (모드는 유지)

        STOP 모드로 바꾸지 않는 이유: STOP은 STM32 비상정지 해제 명령이라, 판단 로직이 멈춘 사이
        장애물 원인이 사라지면 비상정지가 저절로 풀려 버립니다. 출력 0만으로도 모터는 멈춥니다.
        """
        with self._lock:
            speed, steer, mode, js = self._speed, self._steer, self._mode, self._jetson_state
            expired = (self._cmd_time is None
                       or (self.cmd_timeout is not None and now - self._cmd_time > self.cmd_timeout))
        if expired:
            if not self._expired and self._cmd_time is not None:
                self.tx_stats.cmd_timeouts += 1
                log.warning("판단 명령 %.0fms 없음 → 출력 0", (self.cmd_timeout or 0) * 1000)
            speed, steer = 0, 0
            if js == JetsonState.RUNNING and self._cmd_time is not None:
                js = JetsonState.DEGRADED
        self._expired = expired
        return speed, steer, mode, js

    def _tx_once(self, now):
        speed, steer, mode, js = self._command_snapshot(now)
        hb = self.db.encode_message(dbc.JETSON_HEARTBEAT, {
            "HbCounter": self._hb_counter, "JetsonState": js})
        drv = self.db.encode_message(dbc.DRIVE_CMD, {
            "TargetSpeed": speed, "Steering": steer, "DriveMode": mode,
            "DriveCounter": self._drive_counter})
        self._send(dbc.JETSON_HEARTBEAT, hb)
        self._send(dbc.DRIVE_CMD, drv)
        self._hb_counter = (self._hb_counter + 1) & 0x0F
        self._drive_counter = (self._drive_counter + 1) & 0x0F
        self._last_sent = (speed, steer, mode, js)
        self.tx_stats.tick(now, self.period)

    def _tx_loop(self):
        next_t = time.monotonic()
        while self._running:
            now = time.monotonic()
            if not self._paused:
                self._tx_once(now)
            next_t += self.period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif -delay > self.period:
                # 한 주기 이상 밀렸으면 몰아서 보내지 않고 지금부터 다시 맞춤
                next_t = time.monotonic()

    # ================================================================ 수신
    def _rx_loop(self):
        while self._running:
            try:
                msg = self.bus.recv(0.05)
            except Exception as exc:
                log.warning("수신 실패: %s", exc)
                time.sleep(0.05)
                continue
            if msg is not None and not msg.is_error_frame and not msg.is_extended_id:
                name, values = self.state.feed(msg.arbitration_id, msg.data)
                if name is not None:
                    self._on_frame(msg.arbitration_id, values)
            self._check_link()

    def _on_frame(self, frame_id, values):
        if frame_id == dbc.ESTOP_STATUS:
            cur = (bool(values["EstopActive"]), int(values["EstopCause"]))
            if cur != self._estop_seen:
                self._estop_seen = cur
                log.info("ESTOP %s 원인=%s", int(cur[0]), dbc.value_name(EstopCause, cur[1]))
                self._call(self.on_estop, cur[0], cur[1])
        elif frame_id == dbc.LOG_DATA:
            self._log_records.append(dict(values))
            if int(values["LogLast"]) == 1:
                records = sorted(self._log_records, key=lambda r: r["LogSeq"])
                self._log_records = []
                self._call(self.on_log_batch, records)

    def _check_link(self):
        # 비활성 프레임을 놓쳐도 ESTOP_STATUS가 끊기면(활성 중엔 10ms마다 옴) 해제된 것으로 봄
        if self._estop_seen[0] and not self.state.estop_active():
            self._estop_seen = (False, EstopCause.NONE)
            self._call(self.on_estop, False, EstopCause.NONE)

        alive = self.state.stm32_alive()
        if self._link_alive is None:
            if alive:
                self._link_alive = True
                self._call(self.on_stm32_link, True)
            return
        if alive != self._link_alive:
            self._link_alive = alive
            log.warning("STM32 %s", "연결됨" if alive else "응답 없음 (ECU_STATUS 끊김)")
            self._call(self.on_stm32_link, alive)

    @staticmethod
    def _call(cb, *args):
        if cb is None:
            return
        try:
            cb(*args)
        except Exception:
            log.exception("콜백 오류")

    # ================================================================ 편의
    def wait_for(self, predicate, timeout):
        """predicate(state)가 참이 될 때까지 기다림. 걸린 시간(초) 또는 None"""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if predicate(self.state):
                return time.monotonic() - t0
            time.sleep(0.005)
        return None
