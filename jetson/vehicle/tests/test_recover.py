# -*- coding: utf-8 -*-
"""초음파 끊김으로 STM32가 잠겼을 때 다시 시작하는 조건 시험 (차·CAN 없이 Session.recover만 확인)"""
import io, os, threading, time, types

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web_go.py')


def session(ecu=(3, 0), dist=280, applied=(0, 0)):
    src = io.open(SRC, encoding='utf-8').read()
    env = dict(time=time, CAN_STALE=0.5)
    exec(src[src.index('class Session'):src.index('def make_unlock')], env)
    hw = types.SimpleNamespace(ecu=ecu, dist=dist, applied=applied, fault='고장', trace=[], estop=(0, 0), enabled=False)
    br = types.SimpleNamespace(_lock=threading.RLock())
    s = env['Session'](types.SimpleNamespace(hw=hw), br, lambda *a: None, None, None, None, 1)
    s.count = 0

    def unlock():
        s.count += 1
        hw.ecu = (1, 0)
    s.unlock = unlock
    return s, hw


def run(s, sec, hook=None):
    for k in range(int(sec * 50)):
        if hook:
            hook(k / 50.0)
        s.recover(1000.0 + k / 50.0)


def test_unlock_after_10s():
    s, hw = session()
    run(s, 9.9)
    assert s.count == 0
    run(s, 10.2)
    assert s.count == 1 and hw.fault is None


def test_not_when_normal_or_still_faulty():
    for ecu, dist in (((1, 0), 280), ((3, 1), 280), ((3, 0), 0)):
        s, _ = session(ecu, dist)
        run(s, 30)
        assert s.count == 0


def test_not_while_moving_or_busy():
    s, _ = session(applied=(20, 20))
    run(s, 30)
    assert s.count == 0
    s, _ = session()
    s.order = (1, 0)
    run(s, 30)
    assert s.count == 0


def test_not_when_sensor_keeps_dropping():
    s, hw = session()
    run(s, 30, lambda t: setattr(hw, 'dist', 0 if t % 5 < 0.1 else 280))
    assert s.count == 0


def test_other_fault_stays_locked():
    s, hw = session()
    s.unlock = lambda: '충돌 고장'
    run(s, 15)
    assert s.lock_text == '충돌 고장' and hw.ecu == (3, 0) and not s.fixing


def test_manual_fault_waits_for_can_clear_and_stays_idle():
    s, hw = session()
    hw.estop = (1, 5)
    hw.fault = 'STM32 비상정지 원인 5'
    hw.stop = lambda: setattr(hw, 'target', (0, 0))
    run(s, 20)
    assert not s.count and s.manual_fault
    hw.estop = (0, 0)
    hw.trace = [(1020,)]
    s.recover(1020)
    assert hw.fault
    hw.ecu = (1, 0)
    s.recover(1021)  # 오래된 출력 보고
    assert hw.fault
    hw.trace = [(1021,)]
    s.recover(1021)
    assert hw.fault is None and s.recovered and not s.order
    assert hw.target == (0, 0) and not hw.enabled and s.br.goal_after is None


def test_manual_recovery_keeps_unrelated_failure():
    s, hw = session()
    hw.estop = (1, 4)
    hw.stop = lambda: None
    s.recover(1000)
    hw.estop, hw.ecu, hw.trace = (0, 0), (1, 0), [(1001,)]
    s.recover(1001)
    assert hw.fault == '고장' and not s.count


def test_no_reset_on_wrong_firmware_address():
    env = {}
    src = io.open(SRC, encoding='utf-8').read()
    exec(src[src.index('def make_unlock'):src.index('def web_go')], env)
    link = types.SimpleNamespace(connect=lambda: None, read=lambda *_: bytes(56), close=lambda: None)
    ac = types.SimpleNamespace(fix_stlink=lambda: None, DEM_RECORDS=0)
    unlock = env['make_unlock'](ac, types.SimpleNamespace(STLink=lambda: link))
    assert '주소' in unlock()


def test_recovered_bridge_requires_goal_after_new_heartbeat():
    class Base:
        def _on_goal(self, msg, t):
            self.accepted = True

        def _on_heartbeat(self, msg, t):
            pass

    src = io.open(SRC, encoding='utf-8').read()
    env = dict(time=time, SayParkBridge=Base, LATE=1.0)
    exec(src[src.index('class CarBridge'):src.index('def make_bridge')], env)
    br = env['CarBridge'].__new__(env['CarBridge'])
    br._lock, br.clk, br.goal_after = threading.RLock(), [], None
    br._note, br.clock = lambda *_: None, time.monotonic
    br.car = types.SimpleNamespace(n=0, recovered=True, blocker=lambda: None, order=None)
    br.gateway = types.SimpleNamespace(hw=types.SimpleNamespace(fault=None))
    msg = dict(action='park', ts=99.9)
    br._on_goal(msg, 0)
    assert br.car.order is None
    br._on_heartbeat(dict(ts=100), 0)
    br._on_goal(msg, 0)
    assert br.car.order is None
    br._on_goal(dict(msg, ts=100.1), 0)
    assert br.accepted and br.car.order
