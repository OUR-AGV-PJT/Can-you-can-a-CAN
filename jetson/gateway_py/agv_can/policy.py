"""인식 결과 → 주행 명령 변환 (#60), 표지판 정지 (#61), 비상정지 후 재출발 판단

기존 JETANK 인식 코드는 그대로 두고, 그 결과를 Perception 하나로 모아 AutoDriver.step()에 넘깁니다.

    perception = Perception(line_found=True, line_offset=offset_from_pixel(cx, width), stop_sign=found_sign)
    driver.step(perception)          # 프레임마다 한 번

부호 규칙 (DBC DRIVE_CMD와 같음)
  - line_offset: 선이 화면 가운데보다 오른쪽이면 +, 왼쪽이면 - (-1.0 ~ 1.0, 화면 반폭 기준)
  - Steering: + 오른쪽. 선이 오른쪽에 있으면 오른쪽으로 꺾습니다.
"""
import logging
import time

from .dbc import DriveMode, EstopCause, StopReason

log = logging.getLogger("agv_can.policy")


def clamp(value, low, high):
    return max(low, min(high, value))


def offset_from_pixel(cx, width):
    """선 중심 x 픽셀 → -1.0(왼쪽 끝) ~ 1.0(오른쪽 끝)"""
    half = width / 2.0
    return clamp((cx - half) / half, -1.0, 1.0)


class Perception(object):
    """한 프레임의 인식 결과

    line_found   선을 찾았는지
    line_offset  선 위치 (-1~1, +오른쪽)
    line_angle   선 기울기 (도, +오른쪽으로 휨). 모르면 0
    stop_sign    정지 표지판이 보이는지 (신뢰도 기준을 넘은 경우만 True)
    """

    __slots__ = ("line_found", "line_offset", "line_angle", "stop_sign", "timestamp")

    def __init__(self, line_found=False, line_offset=0.0, line_angle=0.0, stop_sign=False, timestamp=None):
        self.line_found = bool(line_found)
        self.line_offset = float(line_offset)
        self.line_angle = float(line_angle)
        self.stop_sign = bool(stop_sign)
        self.timestamp = time.monotonic() if timestamp is None else timestamp


# ====================================================================== #60 선 따라가기
class LineFollowPolicy(object):
    """선 위치 → (목표 출력, 조향량)

    조향 = kp·offset + kd·(offset 변화율) + ka·angle, ±max_steer로 제한
    출력 = base_speed에서 조향이 클수록 줄임(곡선 감속), 앞 물체가 가까우면 더 줄임
    선을 잃으면 lost_hold 동안 마지막 조향으로 천천히 가다가, 넘으면 정지
    """

    def __init__(self, base_speed=40, min_speed=15, max_steer=80,
                 kp=70.0, kd=8.0, ka=0.8, curve_slowdown=0.5,
                 lost_hold_s=0.3, lost_speed=15,
                 slow_dist_mm=500, stop_dist_mm=200):
        self.base_speed = base_speed
        self.min_speed = min_speed
        self.max_steer = max_steer
        self.kp, self.kd, self.ka = kp, kd, ka
        self.curve_slowdown = curve_slowdown
        self.lost_hold_s = lost_hold_s
        self.lost_speed = lost_speed
        # STM32 비상정지(150mm)보다 먼저 부드럽게 줄이는 구간 (README F6 ACC 유사)
        self.slow_dist_mm = slow_dist_mm
        self.stop_dist_mm = stop_dist_mm
        self.reset()

    def reset(self):
        self._prev_offset = None
        self._prev_time = None
        self._last_steer = 0
        self._lost_since = None

    def distance_factor(self, front_mm):
        """앞 거리에 따른 출력 배율 (0~1). 거리 모름(None)이면 1"""
        if front_mm is None or front_mm >= self.slow_dist_mm:
            return 1.0
        if front_mm <= self.stop_dist_mm:
            return 0.0
        return (front_mm - self.stop_dist_mm) / float(self.slow_dist_mm - self.stop_dist_mm)

    def compute(self, p, front_mm=None):
        """(speed, steer). 선을 오래 잃었으면 (0, 0)"""
        now = p.timestamp
        if not p.line_found:
            if self._lost_since is None:
                self._lost_since = now
            self._prev_offset = None
            if now - self._lost_since <= self.lost_hold_s:
                speed = self.lost_speed * self.distance_factor(front_mm)
                return int(round(speed)), self._last_steer
            return 0, 0
        self._lost_since = None

        deriv = 0.0
        if self._prev_offset is not None and now > self._prev_time:
            deriv = (p.line_offset - self._prev_offset) / (now - self._prev_time)
        self._prev_offset, self._prev_time = p.line_offset, now

        steer = self.kp * p.line_offset + self.kd * deriv + self.ka * p.line_angle
        steer = clamp(steer, -self.max_steer, self.max_steer)

        speed = self.base_speed * (1.0 - self.curve_slowdown * abs(steer) / 100.0)
        speed = max(self.min_speed, speed) * self.distance_factor(front_mm)

        self._last_steer = int(round(steer))
        return int(round(speed)), self._last_steer


# ====================================================================== #61 표지판 정지
class StopSignHandler(object):
    """정지 표지판 인식 → STOP_REQUEST 요청·해제

    IDLE ──(연속 confirm_frames 프레임 인식)──▶ STOPPING ──(hold_s 경과)──▶ COOLDOWN ──(cooldown_s 경과)──▶ IDLE
    - STOPPING에 들어갈 때 request_stop(STOP_SIGN), 나올 때 release_stop()
    - COOLDOWN 동안은 같은 표지판을 다시 인식해도 무시합니다(지나가는 중).
    """

    IDLE, STOPPING, COOLDOWN = "IDLE", "STOPPING", "COOLDOWN"

    def __init__(self, gateway, confirm_frames=3, hold_s=3.0, cooldown_s=5.0):
        self.gw = gateway
        self.confirm_frames = confirm_frames
        self.hold_s = hold_s
        self.cooldown_s = cooldown_s
        self.phase = self.IDLE
        self._seen = 0
        self._since = None

    def update(self, stop_sign, now):
        if self.phase == self.IDLE:
            self._seen = self._seen + 1 if stop_sign else 0
            if self._seen >= self.confirm_frames:
                self.phase, self._since, self._seen = self.STOPPING, now, 0
                self.gw.request_stop(StopReason.STOP_SIGN)
                log.info("정지 표지판 → 정지 요청")
        elif self.phase == self.STOPPING:
            if now - self._since >= self.hold_s:
                self.phase, self._since = self.COOLDOWN, now
                self.gw.release_stop()
                log.info("정지 %.1f초 완료 → 요청 해제", self.hold_s)
        elif self.phase == self.COOLDOWN:
            if now - self._since >= self.cooldown_s:
                self.phase = self.IDLE
        return self.phase

    @property
    def stopping(self):
        return self.phase == self.STOPPING


# ====================================================================== 조합
class AutoDriver(object):
    """인식 결과로 게이트웨이에 주행 명령을 넣는 판단 루프 한 단계

    비상정지(ESTOP) 처리
      - 비상정지 중에는 출력 0을 보냅니다.
      - STM32는 원인이 해소되고 STOP 명령이 와야 해제합니다(README 5.3). AutoDriver는 원인별로
        auto_release에 있는 원인만 스스로 STOP을 보내 해제하고 다시 출발합니다.
        기본값: 자기가 낸 정지 요청(STOP_REQUEST)만 자동 해제. 장애물·하트비트 끊김은 운용자가
        release()를 불러야 다시 출발합니다.
      - 해제하지 않을 때는 (0, 0, 현재 모드)를 보내 비상정지를 유지합니다(STOP을 보내면 해제되므로).
    """

    def __init__(self, gateway, policy=None, stop_sign=None, mode=DriveMode.LANE_KEEP,
                 auto_release=(EstopCause.STOP_REQUEST,)):
        self.gw = gateway
        self.policy = policy or LineFollowPolicy()
        self.stop_sign = stop_sign or StopSignHandler(gateway)
        self.mode = mode
        self.auto_release = set(auto_release)
        self._release_requested = False
        self._last_cause = EstopCause.NONE
        self.last_command = (0, 0, DriveMode.STOP)

    def release(self):
        """운용자 해제: 원인이 해소되어 있으면 다음 step에서 STOP을 보내 비상정지를 풉니다."""
        self._release_requested = True

    def step(self, p):
        st = self.gw.state
        now = p.timestamp
        self.stop_sign.update(p.stop_sign, now)

        if st.ecu_state() is None:
            # STM32 응답 없음: 아무것도 기대할 수 없으므로 STOP
            self.policy.reset()
            return self._send(0, 0, DriveMode.STOP)

        active, cause = st.estop()
        if active or not st.ready_to_drive():
            # 비상정지 중이거나 ECU가 INIT/SAFE_STOP/FAULT
            if active:
                self._last_cause = cause
            self.policy.reset()
            if self._last_cause in self.auto_release or self._release_requested:
                # STOP = 해제 명령. 원인이 남아 있으면 STM32가 무시하고, 해소되면 READY로 돌아감
                return self._send(0, 0, DriveMode.STOP)
            return self._send(0, 0, self.mode)       # 출력 0으로 비상정지 유지

        self._last_cause = EstopCause.NONE
        self._release_requested = False
        if self.stop_sign.stopping:
            return self._send(0, 0, self.mode)

        speed, steer = self.policy.compute(p, st.front_distance_mm())
        if speed == 0 and steer == 0 and not p.line_found:
            return self._send(0, 0, DriveMode.STOP)
        return self._send(speed, steer, self.mode)

    def _send(self, speed, steer, mode):
        self.gw.set_drive(speed, steer, mode)
        self.last_command = (speed, steer, mode)
        return self.last_command
