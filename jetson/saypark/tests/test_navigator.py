from saypark_bridge import protocol
from saypark_bridge.navigator import Navigator


def slot(color, slot_no, near, offset=0.0, conf=0.9, detected=True):
    return {"detected": detected, "slot": slot_no, "color": color, "near": near, "offset": offset, "confidence": conf}


def test_idle_without_goal():
    nav = Navigator()
    d = nav.step(0.0)
    assert d.state == protocol.NAV_IDLE and not d.stop and d.speed_scale == 1.0


def test_park_approach_then_arrive():
    nav = Navigator()
    nav.set_goal("park", 3, now=0.0)
    assert nav.step(0.1).state == protocol.NAV_MOVING
    nav.update_slot(slot("green", 3, 0.6), 0.2)
    d = nav.step(0.25)
    assert d.state == protocol.NAV_APPROACH and d.speed_scale == 0.5 and not d.stop
    nav.update_slot(slot("green", 3, 0.9, offset=0.2), 0.3)
    d = nav.step(0.35)
    assert d.state == protocol.NAV_ARRIVED and d.stop
    # 칸이 안 보여도 출발 명령 전까지 멈춤 유지
    assert nav.step(5.0).stop


def test_arrive_requires_centered():
    nav = Navigator()
    nav.set_goal("park", 1, now=0.0)
    nav.update_slot(slot("red", 1, 0.95, offset=0.8), 0.1)
    assert nav.step(0.15).state == protocol.NAV_APPROACH


def test_other_slot_does_not_stop_and_stale_ignored():
    nav = Navigator()
    nav.set_goal("park", 3, now=0.0)
    nav.update_slot(slot("red", 1, 0.95), 0.1)
    assert nav.step(0.15).state == protocol.NAV_MOVING
    nav.update_slot(slot("green", 3, 0.95), 0.2)
    assert nav.step(0.2 + protocol.SLOT_STALE_S + 0.01).state == protocol.NAV_MOVING   # 300ms 지난 정보


def test_low_confidence_ignored():
    nav = Navigator()
    nav.set_goal("park", 3, now=0.0)
    nav.update_slot(slot("green", 3, 0.95, conf=0.1), 0.1)
    assert nav.step(0.15).state == protocol.NAV_MOVING


def test_avoid_stop_and_pass_after_resume():
    nav = Navigator()
    nav.set_goal("park", 3, ["red"], now=0.0)
    nav.update_slot(slot("red", 1, 0.9), 0.1)
    d = nav.step(0.15)
    assert d.state == protocol.NAV_AVOID_STOP and d.stop
    nav.resume(0.2)
    nav.update_slot(slot("red", 1, 0.95), 0.25)
    assert nav.step(0.3).state == protocol.NAV_MOVING          # 출발 명령 뒤에는 그 색을 지나감


def test_goal_color_wins_over_avoid():
    nav = Navigator()
    nav.set_goal("park", 1, ["red"], now=0.0)
    nav.update_slot(slot("red", 1, 0.9), 0.1)
    assert nav.step(0.15).state == protocol.NAV_ARRIVED


def test_avoid_without_goal():
    nav = Navigator()
    nav.set_goal("avoid", avoid=["yellow"], now=0.0)
    nav.update_slot(slot("yellow", 4, 0.9), 0.1)
    assert nav.step(0.15).state == protocol.NAV_AVOID_STOP


def test_timeout_fails():
    nav = Navigator(goal_timeout_s=10)
    nav.set_goal("park", 2, now=0.0)
    d = nav.step(10.5)
    assert d.state == protocol.NAV_FAILED and d.stop
    nav.resume(11.0)
    assert nav.step(11.1).state == protocol.NAV_MOVING        # 다시 찾기 시작 (제한 시간 새로)


def test_voice_stop_and_resume_and_go_and_cancel():
    nav = Navigator()
    nav.set_goal("park", 2, now=0.0)
    nav.voice_stop()
    assert nav.step(0.1).stop
    nav.set_goal("resume", now=0.2)
    assert nav.step(0.3).state == protocol.NAV_MOVING
    nav.cancel()
    d = nav.step(0.4)
    assert d.state == protocol.NAV_PI_LOST and not d.stop and nav.goal_slot is None
    nav.set_goal("go", now=0.5)
    assert nav.step(0.6).state == protocol.NAV_IDLE


def test_arrived_resume_clears_goal():
    nav = Navigator()
    nav.set_goal("park", 2, now=0.0)
    nav.update_slot(slot("blue", 2, 0.9), 0.1)
    nav.step(0.1)
    nav.resume(0.2)
    assert nav.goal_slot is None and nav.step(0.2).state == protocol.NAV_IDLE
