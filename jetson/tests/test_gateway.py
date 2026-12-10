"""게이트웨이 단위 시험 (python-can virtual 버스, 하드웨어·vcan 불필요)"""
import time

import can
import pytest

from agv_can import dbc
from agv_can.dbc import DriveMode, EcuState, EstopCause, JetsonState, StopReason
from agv_can.gateway import CanGateway


@pytest.fixture
def make_gw(channel, db):
    made = []

    def _make(**kw):
        bus = can.Bus(channel=channel, interface="virtual")
        gw = CanGateway(bus=bus, db=db, **kw)
        made.append((gw, bus))
        return gw

    yield _make
    for gw, bus in made:
        gw.stop()
        bus.shutdown()


def frames_of(frames, fid):
    return [(t, v) for t, i, v in frames if i == fid]


def test_periodic_heartbeat_and_drive(make_gw, stm32):
    gw = make_gw(cmd_timeout=None)
    gw.set_drive(30, -10, DriveMode.LANE_KEEP)
    gw.start()
    frames = stm32.collect(0.5)
    hb = frames_of(frames, dbc.JETSON_HEARTBEAT)
    drv = frames_of(frames, dbc.DRIVE_CMD)

    assert 20 <= len(hb) <= 30                       # 20ms 주기 → 0.5초에 약 25개
    assert abs(len(drv) - len(hb)) <= 1               # 수집 구간 경계에서 하나 차이 가능
    # 롤링 카운터가 1씩 증가 (15 다음 0)
    for (_, a), (_, b) in zip(hb, hb[1:]):
        assert b["HbCounter"] == (a["HbCounter"] + 1) & 0x0F
    for (_, a), (_, b) in zip(drv, drv[1:]):
        assert b["DriveCounter"] == (a["DriveCounter"] + 1) & 0x0F
    assert hb[-1][1]["JetsonState"] == JetsonState.RUNNING
    last = drv[-1][1]
    assert (last["TargetSpeed"], last["Steering"], last["DriveMode"]) == (30, -10, DriveMode.LANE_KEEP)


def test_command_is_clamped(make_gw, stm32):
    gw = make_gw()
    gw.set_drive(150, -170.6, DriveMode.MANUAL)
    gw.start()
    drv = frames_of(stm32.collect(0.1), dbc.DRIVE_CMD)
    assert (drv[-1][1]["TargetSpeed"], drv[-1][1]["Steering"]) == (100, -100)
    gw.set_drive(99.6, -40, DriveMode.MANUAL)       # 범위 안 (반올림 100)
    assert gw.tx_stats.clamped == 1                  # 잘린 횟수만 셈


def test_command_gap_recorded(make_gw):
    gw = make_gw()
    gw.set_drive(10, 0)
    time.sleep(0.12)                                 # 느린 판단 한 번
    gw.set_drive(10, 0)
    assert 0.11 <= gw.tx_stats.cmd_gap_max < 0.2
    assert gw.tx_stats.as_dict()["cmd_gap_max_ms"] >= 110


def test_no_command_yet_sends_stop(make_gw, stm32):
    gw = make_gw()
    gw.start()
    frames = stm32.collect(0.1)
    drv = frames_of(frames, dbc.DRIVE_CMD)
    assert drv and all(v["DriveMode"] == DriveMode.STOP and v["TargetSpeed"] == 0 for _, v in drv)
    assert all(v["JetsonState"] == JetsonState.RUNNING for _, v in frames_of(frames, dbc.JETSON_HEARTBEAT))
    assert gw.tx_stats.cmd_timeouts == 0


def test_command_timeout_zero_output_keeps_mode(make_gw, stm32):
    gw = make_gw(cmd_timeout=0.1)
    gw.start()
    gw.set_drive(40, 0, DriveMode.LANE_KEEP)
    time.sleep(0.25)                                  # 판단 로직이 멈춘 상황
    stm32.drain()
    frames = stm32.collect(0.1)
    drv = frames_of(frames, dbc.DRIVE_CMD)
    hb = frames_of(frames, dbc.JETSON_HEARTBEAT)
    # 출력 0, 모드는 유지 (STOP을 보내면 STM32 비상정지가 저절로 풀릴 수 있음)
    assert drv and all(v["DriveMode"] == DriveMode.LANE_KEEP and v["TargetSpeed"] == 0 for _, v in drv)
    assert all(v["JetsonState"] == JetsonState.DEGRADED for _, v in hb)
    assert gw.tx_stats.cmd_timeouts == 1
    # 다시 명령이 오면 복귀
    gw.set_drive(40, 0, DriveMode.LANE_KEEP)
    stm32.drain()
    time.sleep(0.03)
    drv = frames_of(stm32.collect(0.06), dbc.DRIVE_CMD)
    assert drv[-1][1]["TargetSpeed"] == 40
    assert gw.current_command()[3] == JetsonState.RUNNING


def test_stop_request_sent_only_on_change(make_gw, stm32):
    gw = make_gw()
    gw.start()
    gw.request_stop(StopReason.STOP_SIGN)
    gw.request_stop(StopReason.STOP_SIGN)             # 같은 요청 반복 → 송신 안 함
    gw.release_stop()
    stops = frames_of(stm32.collect(0.1), dbc.STOP_REQUEST)
    assert len(stops) == 2
    assert (stops[0][1]["StopRequest"], stops[0][1]["StopReason"]) == (1, StopReason.STOP_SIGN)
    assert (stops[1][1]["StopRequest"], stops[1][1]["StopReason"]) == (0, StopReason.NONE)
    assert stops[1][1]["StopCounter"] == (stops[0][1]["StopCounter"] + 1) & 0x0F


def test_stop_sends_stop_then_silence(make_gw, stm32):
    gw = make_gw()
    gw.set_drive(50, 0, DriveMode.LANE_KEEP)
    gw.start()
    time.sleep(0.1)
    gw.stop()
    stm32.drain()
    assert stm32.collect(0.1) == []                   # 종료 뒤에는 아무것도 안 보냄 → STM32 하트비트 타임아웃


def test_receive_status(make_gw, stm32):
    events = []
    gw = make_gw(on_estop=lambda a, c: events.append(("estop", a, c)),
                 on_stm32_link=lambda alive: events.append(("link", alive)))
    gw.start()
    stm32.ecu(EcuState.NORMAL, dtc=2)
    stm32.send(dbc.MOTOR_STATUS, MotorLeft=-20, MotorRight=35)
    stm32.send(dbc.SENSOR_STATUS, FrontDistance=350, Roll=-12.5, Pitch=3.0)
    stm32.send(dbc.ESTOP_STATUS, EstopActive=1, EstopCause=EstopCause.OBSTACLE)
    assert gw.wait_for(lambda s: s.estop_active(), 0.5) is not None

    st = gw.state
    assert st.ecu_state() == EcuState.NORMAL and st.dtc_count() == 2
    assert st.motor() == (-20, 35)
    assert st.front_distance_mm() == 350
    assert st.attitude() == pytest.approx((-12.5, 3.0))
    assert st.estop() == (True, EstopCause.OBSTACLE)
    assert not st.ready_to_drive()
    time.sleep(0.1)
    assert ("link", True) in events
    assert ("estop", True, EstopCause.OBSTACLE) in events


def test_estop_release_detected_even_if_inactive_frame_lost(make_gw, stm32):
    events = []
    gw = make_gw(on_estop=lambda a, c: events.append((a, c)))
    gw.start()
    stm32.send(dbc.ESTOP_STATUS, EstopActive=1, EstopCause=EstopCause.STOP_REQUEST)
    time.sleep(0.05)
    # 비활성 프레임 없이 ESTOP_STATUS가 끊김
    time.sleep(0.2)
    assert events == [(True, EstopCause.STOP_REQUEST), (False, EstopCause.NONE)]


def test_stm32_link_lost(make_gw, stm32):
    events = []
    gw = make_gw(on_stm32_link=events.append)
    gw.start()
    for _ in range(3):
        stm32.ecu()
        time.sleep(0.1)
    assert gw.state.stm32_alive()
    t = gw.wait_for(lambda s: not s.stm32_alive(), 1.0)  # ECU_STATUS 100ms × 3 = 300ms
    assert t is not None
    time.sleep(0.1)
    assert events == [True, False]


def test_zero_distance_means_invalid(make_gw, stm32):
    gw = make_gw()
    gw.start()
    stm32.send(dbc.SENSOR_STATUS, FrontDistance=0, Roll=0, Pitch=0)
    gw.wait_for(lambda s: s.attitude() is not None, 0.5)
    assert gw.state.front_distance_mm() is None


def test_counter_errors_counted(make_gw, stm32):
    gw = make_gw()
    gw.start()
    for c in (0, 1, 3, 3):                            # 2 빠짐, 3 반복
        stm32.send(dbc.MOTOR_STATUS, MotorLeft=0, MotorRight=0, MotorCounter=c)
    time.sleep(0.1)
    s = gw.state.stats()["MOTOR_STATUS"]
    assert (s["count"], s["lost"], s["repeat"]) == (4, 1, 1)


def test_log_data_batch(make_gw, stm32):
    batches = []
    gw = make_gw(on_log_batch=batches.append)
    gw.start()
    base = dict(LogAge=0, LogMotorLeft=0, LogMotorRight=0, LogFrontDistance=100,
                LogEstopActive=0, LogHbLost=1)
    stm32.send(dbc.LOG_DATA, LogSeq=1, LogLast=0, **base)
    stm32.send(dbc.LOG_DATA, LogSeq=0, LogLast=0, **base)
    stm32.send(dbc.LOG_DATA, LogSeq=2, LogLast=1, **base)
    time.sleep(0.1)
    assert len(batches) == 1
    assert [r["LogSeq"] for r in batches[0]] == [0, 1, 2]
