"""Navigator 시험: 뒤 카메라 후진 주차 상태기계와 보호 장치 (시간은 now로 직접 넣음)"""
import pytest

from saypark_bridge import protocol
from saypark_bridge.navigator import Navigator


def slot(color, slot_no=None, near=0.9, offset=0.0, conf=0.9, detected=True):
    return {"detected": detected, "slot": slot_no, "color": color, "near": near, "offset": offset, "confidence": conf}


NONE = {"detected": False, "slot": None, "color": None, "near": 0.0, "offset": 0.0, "confidence": 0.0}


class Feed(object):
    """100ms마다 SLOT_STATUS를 받고 판단하는 흉내 (t는 초)"""

    def __init__(self, nav, t=0.0):
        self.nav, self.t = nav, t
        self.log = []

    def run(self, msg, seconds, dt=0.1, loop_ok=True):
        """msg를 seconds 동안 dt마다 보내며 판단. 마지막 판단을 돌려줌"""
        d = None
        for _ in range(int(round(seconds / dt))):
            self.t = round(self.t + dt, 6)
            if msg is not None:
                self.nav.update_slot(msg, self.t)
            d = self.nav.step(self.t, loop_ok)
            self.log.append((self.t, d.state))
        return d


def park_orange_until_reversing(nav=None):
    nav = nav or Navigator()
    nav.set_goal("park", color="orange", now=0.0)
    f = Feed(nav)
    d = f.run(slot("orange", near=0.95), 0.2)                 # 2번 연속 보임 → FOUND
    assert d.state == protocol.NAV_FOUND and d.stop and d.override == (0, 0)
    d = f.run(slot("orange", near=0.95), nav.pause_s)         # 정지 대기 끝 → REVERSING
    assert d.state == protocol.NAV_REVERSING
    return nav, f


def test_idle_without_goal():
    nav = Navigator()
    d = nav.step(0.0)
    assert d.state == protocol.NAV_IDLE and not d.stop and d.speed_scale == 1.0 and d.override is None


def test_normal_reverse_park():
    """정상 주차: 발견 → 정지 대기 → 똑바로 후진 → 보이다가 0.3초 이상 안 보임 → PARKED"""
    nav = Navigator()
    nav.set_goal("park", color="orange", now=0.0)
    f = Feed(nav)
    d = f.run(NONE, 0.5)
    assert d.state == protocol.NAV_SEARCH and not d.stop and d.override is None and d.speed_scale == 1.0
    d = f.run(slot("orange", near=0.95), 0.1)
    assert d.state == protocol.NAV_SEARCH                     # 1번만 보임: 아직 발견 아님
    d = f.run(slot("orange", near=0.95), 0.1)
    assert d.state == protocol.NAV_FOUND and d.stop and d.override == (0, 0) and d.speed_scale == 0.0
    found_t = f.t
    d = f.run(slot("orange", near=0.9), 0.9)
    assert d.state == protocol.NAV_FOUND                      # (6) 1초 정지 대기 중
    d = f.run(slot("orange", near=0.9), 0.1)
    assert d.state == protocol.NAV_REVERSING and not d.stop and d.override == (-20, 0)
    assert f.t - found_t == pytest.approx(nav.pause_s)
    # 후진하면 칸이 화면 아래로 내려옴
    for near in (0.6, 0.7, 0.8, 0.9, 1.0):
        d = f.run(slot("orange", near=near), 0.1)
        assert d.state == protocol.NAV_REVERSING and d.override == (-20, 0)
    # 안 보임은 처음 "안 보임"을 받은 때부터 잽니다(100ms 주기면 4번째 "안 보임"에서 0.3초)
    d = f.run(NONE, 0.3)
    assert d.state == protocol.NAV_REVERSING                  # 안 보임 0.2초: 아직
    d = f.run(NONE, 0.1)
    assert d.state == protocol.NAV_PARKED and d.stop and d.override == (0, 0) and d.detail == "주차 완료"
    assert nav.step(f.t + 10).state == protocol.NAV_PARKED   # 출발 명령 전까지 정지 유지
    nav.resume(f.t + 11)
    assert nav.goal_color is None and nav.step(f.t + 11).state == protocol.NAV_IDLE


def test_brief_loss_is_not_parked():
    """(1) 잠깐(0.2초) 놓쳤다 다시 보이면 완료가 아니고, 안 보임 시간을 처음부터 다시 셈"""
    nav, f = park_orange_until_reversing()
    f.run(slot("orange", near=0.7), 0.3)
    for _ in range(3):
        assert f.run(NONE, 0.3).state == protocol.NAV_REVERSING     # 안 보임 메시지 3개 = 0.2초
        assert f.run(slot("orange", near=0.8), 0.1).state == protocol.NAV_REVERSING
    d = f.run(NONE, 0.4)
    assert d.state == protocol.NAV_PARKED


def test_never_seen_after_reverse_start_fails():
    """(2) 후진 시작 뒤 한 번도 못 보면 '안 보임'이어도 완료가 아니라 실패"""
    nav = Navigator()
    nav.set_goal("park", color="orange", now=0.0)
    f = Feed(nav)
    f.run(slot("orange"), 0.2)
    assert nav.state == protocol.NAV_FOUND
    f.run(slot("orange"), 0.9)
    d = f.run(NONE, 0.1)                                      # 대기 끝나는 순간부터 안 보임
    assert d.state == protocol.NAV_REVERSING
    d = f.run(NONE, nav.first_seen_timeout_s - 0.1)
    assert d.state == protocol.NAV_REVERSING                  # 0.3초 넘게 안 보였지만 본 적이 없어 완료 아님
    d = f.run(NONE, 0.1)
    assert d.state == protocol.NAV_PARK_FAILED and d.stop and d.override == (0, 0)
    assert d.detail == "후진 중 목표 칸이 보이지 않음"


def test_slot_info_stale_stops_immediately():
    """(3) SLOT_STATUS가 300ms 넘게 오지 않으면 '안 보임'이 아니라 즉시 실패·정지"""
    nav, f = park_orange_until_reversing()
    f.run(slot("orange", near=0.8), 0.3)
    last = f.t
    assert nav.step(last + protocol.SLOT_STALE_S - 0.01).state == protocol.NAV_REVERSING
    d = nav.step(last + protocol.SLOT_STALE_S + 0.01)
    assert d.state == protocol.NAV_PARK_FAILED and d.stop and d.detail == "칸 정보 끊김"


def test_abort_park_on_pi_loss_and_only_while_parking():
    """(3) Pi 하트비트 끊김: bridge가 abort_park → 즉시 실패·정지. 전진 탐색 중에는 바꾸지 않음"""
    nav, f = park_orange_until_reversing()
    assert nav.abort_park("Pi 연결 끊김") is True
    d = nav.step(f.t)
    assert d.state == protocol.NAV_PARK_FAILED and d.stop and d.detail == "Pi 연결 끊김"
    nav2 = Navigator()
    nav2.set_goal("park", color="red", now=0.0)
    assert nav2.abort_park("Pi 연결 끊김") is False and nav2.state == protocol.NAV_SEARCH


def test_reverse_timeout_fails():
    """(4) 칸이 계속 보이는 채로 후진 시간 상한을 넘으면 실패·정지"""
    nav, f = park_orange_until_reversing(Navigator(reverse_timeout_s=3.0))
    d = f.run(slot("orange", near=0.8), 3.0)
    assert d.state == protocol.NAV_REVERSING
    d = f.run(slot("orange", near=0.8), 0.1)
    assert d.state == protocol.NAV_PARK_FAILED and d.stop and d.detail == "후진 시간 초과"


def test_reverse_output_fixed_and_validated():
    """(5) 후진 출력은 설정값 고정, 조향 0. 전진·너무 빠른 값은 거부"""
    nav, f = park_orange_until_reversing(Navigator(reverse_speed=-15))
    assert f.run(slot("orange", near=0.5, offset=0.4), 0.1).override == (-15, 0)
    for bad in (0, 10, -60):
        with pytest.raises(ValueError):
            Navigator(reverse_speed=bad)


def test_other_colors_ignored():
    """다른 색 칸은 무시하고 탐색 계속, 후진 중에는 '안 보임'으로 셈"""
    nav = Navigator()
    nav.set_goal("park", color="orange", now=0.0)
    f = Feed(nav)
    for color in ("red", "yellow", "green", "blue"):
        assert f.run(slot(color, near=0.95), 0.5).state == protocol.NAV_SEARCH
    nav, f = park_orange_until_reversing()
    f.run(slot("orange", near=0.9), 0.2)
    d = f.run(slot("red", near=0.5), 0.4)                     # 목표 칸이 사라지고 다른 색만 보임
    assert d.state == protocol.NAV_PARKED


def test_found_requires_centered_and_confident_and_fresh():
    nav = Navigator()
    nav.set_goal("park", color="green", now=0.0)
    f = Feed(nav)
    assert f.run(slot("green", offset=0.8), 0.5).state == protocol.NAV_SEARCH      # 선 밖(옆 칸)
    assert f.run(slot("green", conf=0.1), 0.5).state == protocol.NAV_SEARCH        # 낮은 신뢰도
    nav.update_slot(slot("green"), f.t)
    nav.update_slot(slot("green"), f.t)
    assert nav.step(f.t + protocol.SLOT_STALE_S + 0.01).state == protocol.NAV_SEARCH   # 오래된 정보


def test_drive_loop_required_before_reversing():
    """주행 루프가 drive_override를 읽지 않으면 후진하지 않고 정지 유지 → 실패"""
    nav = Navigator()
    nav.set_goal("park", color="blue", now=0.0)
    f = Feed(nav)
    f.run(slot("blue"), 0.2)
    d = f.run(slot("blue"), nav.pause_s + 0.5, loop_ok=False)
    assert d.state == protocol.NAV_FOUND and d.stop and d.detail == "주행 루프 대기"
    d = f.run(slot("blue"), 0.5, loop_ok=False)
    assert d.state == protocol.NAV_PARK_FAILED and d.detail == "주행 루프가 후진 요청을 받지 않음"
    nav, f = park_orange_until_reversing()
    assert f.run(slot("orange"), 0.1, loop_ok=False).state == protocol.NAV_PARK_FAILED


def test_park_failed_resume_searches_again():
    nav, f = park_orange_until_reversing(Navigator(reverse_timeout_s=1.0))
    f.run(slot("orange"), 1.2)
    assert nav.state == protocol.NAV_PARK_FAILED
    nav.resume(f.t)
    assert nav.state == protocol.NAV_SEARCH and nav.goal_color == "orange" and nav.fail_reason == ""
    assert nav.step(f.t).override is None


def test_resume_ignored_while_parking():
    nav, f = park_orange_until_reversing()
    nav.resume(f.t)
    assert nav.state == protocol.NAV_REVERSING


def test_slot_number_goal_backward_compatible():
    """칸 번호 목표(하위 호환): SLOT_STATUS.slot 번호로 같은 후진 흐름"""
    nav = Navigator()
    nav.set_goal("park", 3, now=0.0)
    assert nav.goal_slot == 3 and nav.goal_color is None
    f = Feed(nav)
    assert f.run(slot("red", 1), 0.3).state == protocol.NAV_SEARCH
    f.run(slot("green", 3), 0.2)
    assert nav.state == protocol.NAV_FOUND
    f.run(slot("green", 3), nav.pause_s)
    f.run(slot("green", 3, near=0.9), 0.3)
    assert f.run(NONE, 0.4).state == protocol.NAV_PARKED


def test_color_goal_wins_over_slot_and_avoid():
    nav = Navigator()
    nav.set_goal("park", 2, ["orange", "red"], now=0.0, color="orange")
    assert nav.goal_slot is None and nav.goal_color == "orange" and nav.avoid == ["red"]
    f = Feed(nav)
    f.run(slot("orange", 5, near=0.95), 0.2)
    assert nav.state == protocol.NAV_FOUND


def test_avoid_stop_and_pass_after_resume():
    nav = Navigator()
    nav.set_goal("park", color="green", avoid=["red"], now=0.0)
    nav.update_slot(slot("red", near=0.9), 0.1)
    d = nav.step(0.15)
    assert d.state == protocol.NAV_AVOID_STOP and d.stop
    nav.resume(0.2)
    nav.update_slot(slot("red", near=0.95), 0.25)
    assert nav.step(0.3).state == protocol.NAV_SEARCH          # 출발 명령 뒤에는 그 색을 지나감


def test_avoid_without_goal():
    nav = Navigator()
    nav.set_goal("avoid", avoid=["yellow"], now=0.0)
    nav.update_slot(slot("yellow", near=0.9), 0.1)
    assert nav.step(0.15).state == protocol.NAV_AVOID_STOP


def test_search_timeout_fails():
    nav = Navigator(goal_timeout_s=10)
    nav.set_goal("park", color="yellow", now=0.0)
    d = nav.step(10.5)
    assert d.state == protocol.NAV_FAILED and d.stop
    nav.resume(11.0)
    assert nav.step(11.1).state == protocol.NAV_SEARCH        # 다시 찾기 시작 (제한 시간 새로)


def test_voice_stop_during_reverse_and_resume_and_go_and_cancel():
    nav, f = park_orange_until_reversing()
    nav.voice_stop()
    d = nav.step(f.t + 0.1)
    assert d.state == protocol.NAV_VOICE_STOP and d.stop and d.override == (0, 0)
    nav.set_goal("resume", now=f.t + 0.2)
    assert nav.step(f.t + 0.3).state == protocol.NAV_SEARCH   # 처음부터 다시 찾음
    nav.cancel()
    d = nav.step(f.t + 0.4)
    assert d.state == protocol.NAV_PI_LOST and not d.stop and nav.goal_color is None
    nav.set_goal("go", now=f.t + 0.5)
    assert nav.step(f.t + 0.6).state == protocol.NAV_IDLE
