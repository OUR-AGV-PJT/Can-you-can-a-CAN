"""주행 명령 변환·표지판 정지·비상정지 해제 판단 시험 (버스 없이)"""
import pytest

from agv_can.dbc import DriveMode, EcuState, EstopCause, StopReason
from agv_can.policy import (AutoDriver, LineFollowPolicy, Perception, StopSignHandler,
                            offset_from_pixel)


class FakeState(object):
    def __init__(self):
        self.ecu = EcuState.NORMAL
        self.active = False
        self.cause = EstopCause.NONE
        self.dist = None

    def ecu_state(self):
        return self.ecu

    def estop(self):
        return self.active, self.cause

    def estop_active(self):
        return self.active

    def ready_to_drive(self):
        return self.ecu == EcuState.NORMAL and not self.active

    def front_distance_mm(self):
        return self.dist


class FakeGateway(object):
    def __init__(self):
        self.state = FakeState()
        self.calls = []
        self.cmd = None

    def set_drive(self, speed, steer, mode=DriveMode.LANE_KEEP):
        self.cmd = (speed, steer, mode)

    def request_stop(self, reason=StopReason.STOP_SIGN):
        self.calls.append(("request", reason))

    def release_stop(self):
        self.calls.append(("release",))


def P(offset=0.0, t=0.0, found=True, sign=False, angle=0.0):
    return Perception(line_found=found, line_offset=offset, line_angle=angle, stop_sign=sign, timestamp=t)


# ------------------------------------------------------------------ #60
def test_offset_from_pixel():
    assert offset_from_pixel(320, 640) == 0.0
    assert offset_from_pixel(640, 640) == 1.0
    assert offset_from_pixel(0, 640) == -1.0
    assert offset_from_pixel(800, 640) == 1.0


def test_line_right_steers_right_and_slows():
    pol = LineFollowPolicy(base_speed=40, kd=0)
    s0, st0 = pol.compute(P(0.0, 0.0))
    s1, st1 = pol.compute(P(0.5, 0.1))
    assert (s0, st0) == (40, 0)
    assert st1 > 0                    # 선이 오른쪽 → 오른쪽(+)으로
    assert s1 < s0                    # 곡선 감속
    _, st2 = pol.compute(P(-0.5, 0.2))
    assert st2 < 0


def test_steer_limited():
    pol = LineFollowPolicy(max_steer=60)
    _, st = pol.compute(P(1.0, 0.0, angle=45))
    assert st == 60


def test_line_lost_hold_then_stop():
    pol = LineFollowPolicy(lost_hold_s=0.3, lost_speed=15, kd=0)
    _, st = pol.compute(P(0.4, 0.0))
    assert pol.compute(P(found=False, t=0.1)) == (15, st)     # 잠깐은 마지막 조향 유지
    assert pol.compute(P(found=False, t=0.5)) == (0, 0)       # 오래 잃으면 정지


def test_distance_slowdown():
    pol = LineFollowPolicy(base_speed=40, slow_dist_mm=500, stop_dist_mm=200)
    assert pol.compute(P(0, 0.0), front_mm=None)[0] == 40
    assert pol.compute(P(0, 0.1), front_mm=350)[0] == 20      # 절반 구간
    assert pol.compute(P(0, 0.2), front_mm=150)[0] == 0


# ------------------------------------------------------------------ #61
def test_stop_sign_debounce_hold_cooldown():
    gw = FakeGateway()
    h = StopSignHandler(gw, confirm_frames=3, hold_s=2.0, cooldown_s=4.0)
    h.update(True, 0.0)
    h.update(False, 0.1)              # 한 번 끊기면 다시 셈
    h.update(True, 0.2)
    h.update(True, 0.3)
    assert gw.calls == []
    assert h.update(True, 0.4) == h.STOPPING
    assert gw.calls == [("request", StopReason.STOP_SIGN)]
    assert h.update(True, 2.0) == h.STOPPING
    assert h.update(True, 2.4) == h.COOLDOWN
    assert gw.calls[-1] == ("release",)
    for t in (2.5, 2.6, 2.7, 2.8):    # 지나가는 동안 같은 표지판 무시
        h.update(True, t)
    assert len(gw.calls) == 2
    assert h.update(False, 6.5) == h.IDLE


# ------------------------------------------------------------------ AutoDriver
def test_autodriver_normal():
    gw = FakeGateway()
    d = AutoDriver(gw, LineFollowPolicy(base_speed=40))
    assert d.step(P(0.0, 0.0)) == (40, 0, DriveMode.LANE_KEEP)


def test_autodriver_stm32_lost_sends_stop():
    gw = FakeGateway()
    gw.state.ecu = None
    d = AutoDriver(gw)
    assert d.step(P(0.0, 0.0)) == (0, 0, DriveMode.STOP)


def test_autodriver_stop_request_auto_release():
    gw = FakeGateway()
    d = AutoDriver(gw, stop_sign=StopSignHandler(gw, confirm_frames=1, hold_s=1.0))
    d.step(P(0, 0.0, sign=True))
    assert gw.calls == [("request", StopReason.STOP_SIGN)]
    assert gw.cmd[:2] == (0, 0)
    gw.state.active, gw.state.cause, gw.state.ecu = True, EstopCause.STOP_REQUEST, EcuState.SAFE_STOP
    assert d.step(P(0, 0.5)) == (0, 0, DriveMode.STOP)       # 자기 요청이라 해제 명령 준비
    d.step(P(0, 1.1))                                          # 1초 지나 요청 해제
    assert gw.calls[-1] == ("release",)
    gw.state.active, gw.state.cause, gw.state.ecu = False, EstopCause.NONE, EcuState.NORMAL
    assert d.step(P(0, 1.2))[0] > 0                            # 다시 주행


def test_autodriver_obstacle_needs_operator_release():
    gw = FakeGateway()
    d = AutoDriver(gw)
    gw.state.active, gw.state.cause, gw.state.ecu = True, EstopCause.OBSTACLE, EcuState.SAFE_STOP
    assert d.step(P(0, 0.0)) == (0, 0, DriveMode.LANE_KEEP)   # STOP을 보내지 않아 비상정지 유지
    gw.state.active = False                                    # 원인 해소, ECU는 여전히 SAFE_STOP
    assert d.step(P(0, 0.1)) == (0, 0, DriveMode.LANE_KEEP)
    d.release()
    assert d.step(P(0, 0.2)) == (0, 0, DriveMode.STOP)        # 운용자 해제 → STOP
    gw.state.ecu = EcuState.NORMAL
    assert d.step(P(0, 0.3))[0] > 0


@pytest.mark.parametrize("cause", [EstopCause.HEARTBEAT_TIMEOUT, EstopCause.TILT])
def test_autodriver_holds_other_causes(cause):
    gw = FakeGateway()
    d = AutoDriver(gw)
    gw.state.active, gw.state.cause, gw.state.ecu = True, cause, EcuState.SAFE_STOP
    assert d.step(P(0, 0.0))[2] != DriveMode.STOP
