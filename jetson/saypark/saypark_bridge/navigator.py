"""목표 칸 판단: 뒤 카메라 후진 주차 (docs/SAYPARK.md 3.1, WBS #110·#115)

Pi 5가 보낸 목표(NAV_GOAL)와 칸 인식 결과(SLOT_STATUS)를 합쳐, 매 주기마다
"정지 요청을 낼지", "속도를 얼마나 줄일지", "주행 출력을 덮어쓸지(후진)"를 정합니다.
CAN은 직접 다루지 않고 bridge.py가 씁니다. 시간은 모두 인자 now로 받아 시험에서 바꿀 수 있습니다.

Pi 카메라는 차량 **뒤**에 달려 뒤쪽 바닥을 봅니다(2026-12-21 결정). 칸은 선 위 정면에 있습니다.

    IDLE ─(park 목표)→ SEARCH ─(뒤 카메라에 목표 칸 found_confirm번 연속)→ FOUND
      FOUND  : 정지 요청 + 출력 (0, 0). pause_s 기다린 뒤 주행 루프가 살아 있으면 REVERSING
      REVERSING: 정지 요청 해제 + 출력 (reverse_speed, 0) = 조향 없이 낮은 출력으로 똑바로 후진
        - 후진 시작 뒤 목표 칸을 본 적이 있고, 그 뒤 lost_confirm_s 동안 계속 안 보이면 PARKED
        - 아래 보호 장치에 걸리면 PARK_FAILED
      PARKED·PARK_FAILED: 정지 요청 + 출력 (0, 0). "다시 출발"이 올 때까지 유지

보호 장치 (사용자 결정 2026-12-21)
  (1) "안 보임"이 lost_confirm_s(0.3초) 이상 이어질 때만 완료. 잠깐 놓쳤다 다시 보이면 처음부터 다시 셈
  (2) 후진 시작 뒤 목표 칸을 실제로 본 적이 있어야 완료. first_seen_timeout_s 안에 한 번도 못 보면 실패
  (3) 칸 정보가 오지 않음(SLOT_STATUS가 SLOT_STALE_S 300ms 지남)은 "안 보임"이 아니라 즉시 실패·정지.
      Pi 하트비트 끊김은 bridge가 abort_park()를 불러 같은 처리
  (4) 후진 시간이 reverse_timeout_s(8초)를 넘으면 실패·정지
  (5) 후진 출력은 reverse_speed(-20%) 고정, 조향 0
  (6) 발견 뒤 pause_s(1초) 정지했다가 후진 시작
  (+) 주행 루프가 bridge.poll_drive_override()를 부르고 있지 않으면 후진하지 않음(정지 유지 → 실패)

그 밖의 규칙
  - 칸 정보는 받은 지 SLOT_STALE_S(300ms)가 지나면 쓰지 않습니다. 신뢰도가 min_confidence보다 낮으면 무시
  - 목표 색과 다른 색 칸은 무시합니다(피할 색 제외).
  - 피할 색 칸의 near ≥ stop_near 이면 AVOID_STOP → 정지 요청 (범위 축소안, #115).
    뒤 카메라라 이 정지는 칸을 지난 뒤에 일어납니다(SAYPARK.md 10장, 팀 재검토 필요).
  - park 목표를 받고 goal_timeout_s 안에 목표 칸을 찾지 못하면 FAILED → 정지 요청
값은 Pi 카메라 장착 각도(#108)와 칸 크기(#104)를 정한 뒤 실측으로 조정합니다.
"""
from . import protocol

# 출력 (0, 0)을 덮어쓰는 멈춘 상태
STOPPED_STATES = (protocol.NAV_FOUND, protocol.NAV_PARKED, protocol.NAV_PARK_FAILED, protocol.NAV_AVOID_STOP,
                  protocol.NAV_VOICE_STOP, protocol.NAV_FAILED)
# 후진 주차 진행 중 (Pi 연결이 끊기면 목표 취소가 아니라 정지·실패)
PARK_ACTIVE_STATES = (protocol.NAV_FOUND, protocol.NAV_REVERSING)


class NavDecision(object):
    def __init__(self, state, stop=False, speed_scale=1.0, detail="", override=None):
        self.state = state
        self.stop = stop                # True면 bridge가 STOP_REQUEST(OPERATOR)를 냄
        self.speed_scale = speed_scale  # 주행 코드가 기본 출력에 곱할 값 (0~1)
        self.override = override        # None: 평소 주행(선 따라가기), (speed, steer): 이 출력으로 덮어씀
        self.detail = detail

    def __repr__(self):
        return "NavDecision({}, stop={}, scale={}, override={})".format(
            self.state, self.stop, self.speed_scale, self.override)


class Navigator(object):
    def __init__(self, stop_near=0.85, max_offset=0.5, min_confidence=0.3, goal_timeout_s=180.0,
                 found_confirm=2, pause_s=1.0, reverse_speed=-20, reverse_timeout_s=8.0,
                 lost_confirm_s=0.3, first_seen_timeout_s=1.5, loop_wait_s=1.0,
                 slot_stale_s=protocol.SLOT_STALE_S):
        if not -50 <= reverse_speed < 0:
            raise ValueError("reverse_speed는 -50 이상 0 미만(후진 저속)이어야 함: {}".format(reverse_speed))
        self.stop_near = stop_near                  # 피할 색 칸 정지 기준
        self.max_offset = max_offset                # 발견 판단: 칸이 화면 가운데(선 위)에 있어야 함
        self.min_confidence = min_confidence
        self.goal_timeout_s = goal_timeout_s        # 전진 탐색 제한 시간
        self.found_confirm = found_confirm          # 목표 칸이 연속 몇 번 보여야 발견으로 볼지
        self.pause_s = pause_s                      # (6) 발견 뒤 후진 전 정지 시간
        self.reverse_speed = int(reverse_speed)     # (5) 후진 출력(%), 조향은 0
        self.reverse_timeout_s = reverse_timeout_s  # (4) 후진 시간 상한
        self.lost_confirm_s = lost_confirm_s        # (1) 이 시간 이상 계속 안 보여야 완료
        self.first_seen_timeout_s = first_seen_timeout_s   # (2) 후진 시작 뒤 이 안에 한 번은 보여야 함
        self.loop_wait_s = loop_wait_s              # 대기가 끝난 뒤 주행 루프를 기다리는 시간
        self.slot_stale_s = slot_stale_s            # (3) 칸 정보가 이보다 오래되면 끊김

        self.goal_color = None
        self.goal_slot = None
        self.avoid = []
        self.state = protocol.NAV_IDLE
        self.goal_time = None
        self.slot = None                # 마지막 SLOT_STATUS dict
        self.slot_time = None
        self.passed_avoid = set()       # 출발 명령으로 지나가기로 한 피할 칸 색
        self.fail_reason = ""
        self._reset_park()

    def _reset_park(self):
        self.seen_count = 0             # SEARCH: 목표 칸이 연속으로 보인 SLOT_STATUS 수
        self.found_time = None
        self.reverse_start = None
        self.seen_in_reverse = False    # (2) 후진 시작 뒤 목표 칸을 본 적이 있는지
        self.unseen_since = None        # (1) 마지막으로 본 뒤 처음 "안 보임"을 받은 시각
        self.last_seen_time = None

    @property
    def has_goal(self):
        return self.goal_color is not None or self.goal_slot is not None

    # ---------------------------------------------------------------- 입력
    def set_goal(self, action, slot=None, avoid=None, now=0.0, color=None):
        """NAV_GOAL 반영. 상태를 바꾼 경우 True"""
        if action == "park":
            self.goal_color = color
            self.goal_slot = None if color is not None else slot
            self.avoid = list(avoid or self.avoid)
            if self.goal_color in self.avoid:
                self.avoid.remove(self.goal_color)
            self.goal_time = now
            self.passed_avoid = set()
            self.fail_reason = ""
            self._reset_park()
            self.state = protocol.NAV_SEARCH
        elif action == "avoid":
            self.avoid = [c for c in (avoid or []) if c != self.goal_color]
            self.passed_avoid = set()
            if self.state in (protocol.NAV_IDLE, protocol.NAV_FAILED, protocol.NAV_PI_LOST):
                self.state = protocol.NAV_SEARCH if self.has_goal else protocol.NAV_IDLE
        elif action == "go":
            self.clear()
        elif action == "resume":
            self.resume(now)
        elif action in ("stop", "status"):
            return False
        return True

    def resume(self, now=0.0):
        """멈춘 뒤 다시 출발

        PARKED: 목표를 비우고 선 따라가기. AVOID_STOP: 그 색은 지나감.
        PARK_FAILED·VOICE_STOP·FAILED·PI_LOST: 목표가 있으면 전진 탐색부터 다시(제한 시간 새로).
        FOUND·REVERSING 중의 출발 명령은 무시합니다(주차 진행 중).
        """
        if self.state == protocol.NAV_PARKED:
            self.clear()
        elif self.state == protocol.NAV_AVOID_STOP:
            if self.slot and self.slot.get("color"):
                self.passed_avoid.add(self.slot["color"])
            self.state = protocol.NAV_SEARCH if self.has_goal else protocol.NAV_IDLE
        elif self.state in (protocol.NAV_VOICE_STOP, protocol.NAV_FAILED, protocol.NAV_PI_LOST,
                            protocol.NAV_PARK_FAILED):
            self.state = protocol.NAV_SEARCH if self.has_goal else protocol.NAV_IDLE
            self.fail_reason = ""
            self._reset_park()
            if self.has_goal:
                self.goal_time = now

    def voice_stop(self):
        self.state = protocol.NAV_VOICE_STOP

    def cancel(self, state=protocol.NAV_PI_LOST):
        """전진 탐색 중 Pi 연결이 끊기면 목표를 취소합니다 (선 따라가기 기본 주행으로 돌아감)."""
        self.goal_color = None
        self.goal_slot = None
        self.avoid = []
        self.goal_time = None
        self._reset_park()
        self.state = state

    def abort_park(self, reason):
        """후진 주차 진행 중(FOUND·REVERSING)이면 즉시 실패·정지. 바꿨으면 True (Pi 하트비트 끊김 등)"""
        if self.state in PARK_ACTIVE_STATES:
            self._fail(reason)
            return True
        return False

    def clear(self):
        self.goal_color = None
        self.goal_slot = None
        self.avoid = []
        self.goal_time = None
        self.passed_avoid = set()
        self.fail_reason = ""
        self._reset_park()
        self.state = protocol.NAV_IDLE

    def is_target(self, msg):
        """이 SLOT_STATUS가 목표 칸을 보고 있는지 (색 목표면 색, 칸 번호 목표면 번호로 비교)"""
        if not msg or not msg.get("detected") or msg.get("confidence", 0) < self.min_confidence:
            return False
        if self.goal_color is not None:
            return msg.get("color") == self.goal_color
        return self.goal_slot is not None and msg.get("slot") == self.goal_slot

    def update_slot(self, msg, recv_time):
        """SLOT_STATUS를 받을 때마다 호출. 보임·안 보임은 받은 메시지마다 셉니다(판단 주기와 무관)."""
        self.slot = msg
        self.slot_time = recv_time
        visible = self.is_target(msg)
        if self.state == protocol.NAV_SEARCH:
            centered = visible and abs(msg.get("offset", 0.0)) <= self.max_offset
            self.seen_count = self.seen_count + 1 if centered else 0
        elif self.state == protocol.NAV_REVERSING:
            if visible:
                self.seen_in_reverse = True
                self.last_seen_time = recv_time
                self.unseen_since = None
            elif self.unseen_since is None:
                self.unseen_since = recv_time

    def slot_fresh(self, now):
        """칸 정보가 SLOT_STALE_S 안에 왔는지 (보임·안 보임과 상관없이 Pi에서 정보가 오는지)"""
        return self.slot_time is not None and now - self.slot_time <= self.slot_stale_s

    def fresh_slot(self, now):
        if self.slot is None or not self.slot_fresh(now):
            return None
        if not self.slot.get("detected") or self.slot.get("confidence", 0) < self.min_confidence:
            return None
        return self.slot

    # ---------------------------------------------------------------- 판단
    def _stopped(self, detail=""):
        return NavDecision(self.state, stop=True, speed_scale=0.0, detail=detail, override=(0, 0))

    def _reversing(self, detail=""):
        return NavDecision(self.state, stop=False, speed_scale=0.0, detail=detail,
                           override=(self.reverse_speed, 0))

    def _fail(self, reason):
        self.state = protocol.NAV_PARK_FAILED
        self.fail_reason = reason
        return self._stopped(reason)

    def step(self, now, drive_loop_ok=True):
        """drive_loop_ok: 주행 루프가 drive_override를 읽고 있는지 (bridge가 판단)"""
        # 멈춘 상태는 출발(resume) 명령이 올 때까지 유지
        if self.state in (protocol.NAV_PARKED, protocol.NAV_PARK_FAILED, protocol.NAV_AVOID_STOP,
                          protocol.NAV_VOICE_STOP, protocol.NAV_FAILED):
            return self._stopped(self.fail_reason)
        if self.state == protocol.NAV_PI_LOST:
            return NavDecision(self.state, stop=False, detail="목표 취소, 기본 주행")
        if self.state == protocol.NAV_FOUND:
            return self._found_step(now, drive_loop_ok)
        if self.state == protocol.NAV_REVERSING:
            return self._reverse_step(now, drive_loop_ok)

        slot = self.fresh_slot(now)
        if slot is not None:
            color = slot["color"]
            is_goal = self.is_target(slot)
            if not is_goal and color in self.avoid and color not in self.passed_avoid \
                    and slot["near"] >= self.stop_near:
                self.state = protocol.NAV_AVOID_STOP
                self.fail_reason = "피할 칸({})".format(color)
                return self._stopped(self.fail_reason)
            if is_goal and self.state == protocol.NAV_SEARCH and self.seen_count >= self.found_confirm:
                self.state = protocol.NAV_FOUND
                self.found_time = now
                return self._stopped("목표 칸 발견, 후진 대기")

        if self.has_goal:
            if self.goal_time is not None and now - self.goal_time > self.goal_timeout_s:
                self.state = protocol.NAV_FAILED
                self.fail_reason = "제한 시간 초과"
                return self._stopped(self.fail_reason)
            self.state = protocol.NAV_SEARCH
            return NavDecision(self.state)
        self.state = protocol.NAV_IDLE
        return NavDecision(self.state)

    def _found_step(self, now, drive_loop_ok):
        waited = now - self.found_time
        if waited < self.pause_s:                                    # (6) 후진 전 정지 시간
            return self._stopped("목표 칸 발견, 후진 대기")
        if not drive_loop_ok:
            if waited >= self.pause_s + self.loop_wait_s:
                return self._fail("주행 루프가 후진 요청을 받지 않음")
            return self._stopped("주행 루프 대기")
        if not self.slot_fresh(now):                                 # (3) 후진 시작 전에도 칸 정보 확인
            return self._fail("칸 정보 끊김")
        self.state = protocol.NAV_REVERSING
        self.reverse_start = now
        self.seen_in_reverse = False
        self.unseen_since = None
        return self._reversing("후진 시작")

    def _reverse_step(self, now, drive_loop_ok):
        if not drive_loop_ok:
            return self._fail("주행 루프 끊김")
        if not self.slot_fresh(now):                                 # (3) 안 보임이 아니라 정보 끊김
            return self._fail("칸 정보 끊김")
        elapsed = now - self.reverse_start
        if elapsed > self.reverse_timeout_s:                         # (4)
            return self._fail("후진 시간 초과")
        if self.seen_in_reverse:
            if self.unseen_since is not None and now - self.unseen_since >= self.lost_confirm_s:   # (1)
                self.state = protocol.NAV_PARKED
                self.fail_reason = ""
                return self._stopped("주차 완료")
            if self.unseen_since is not None:
                return self._reversing("목표 칸 안 보임 {:.0f}ms".format((now - self.unseen_since) * 1000))
            return self._reversing("후진 중, 목표 칸 보임")
        if elapsed >= self.first_seen_timeout_s:                     # (2)
            return self._fail("후진 중 목표 칸이 보이지 않음")
        return self._reversing("후진 중, 목표 칸 확인 대기")
