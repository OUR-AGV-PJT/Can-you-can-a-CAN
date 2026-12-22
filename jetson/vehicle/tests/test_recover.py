# -*- coding: utf-8 -*-
"""초음파 끊김으로 STM32가 잠겼을 때 다시 시작하는 조건 시험 (차·CAN 없이 Session.recover만 확인)"""
import io, os, threading, time, types

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web_go.py')


def session(ecu=(3, 0), dist=280, applied=(0, 0)):
    src = io.open(SRC, encoding='utf-8').read()
    env = dict(time=time)
    exec(src[src.index('class Session'):src.index('def make_unlock')], env)
    hw = types.SimpleNamespace(ecu=ecu, dist=dist, applied=applied, fault='고장', trace=[])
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
