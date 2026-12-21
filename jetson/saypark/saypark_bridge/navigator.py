"""목표 칸 판단 (docs/SAYPARK.md 3장, WBS #110·#115)

Pi 5가 보낸 목표(NAV_GOAL)와 칸 인식 결과(SLOT_STATUS)를 합쳐, 매 주기마다
"정지 요청을 낼지"와 "속도를 얼마나 줄일지"를 정합니다. CAN은 직접 다루지 않고 bridge.py가 씁니다.

판단 규칙
  - 칸 정보는 받은 지 SLOT_STALE_S(300ms)가 지나면 쓰지 않습니다.
  - 목표 칸이 보이고 near ≥ slow_near 이면 APPROACH (speed_scale로 감속)
  - 목표 칸의 near ≥ stop_near 이고 좌우 위치 |offset| ≤ max_offset 이면 ARRIVED → 정지 요청
  - 피할 색 칸의 near ≥ stop_near 이면 AVOID_STOP → 정지 요청 (갈림길 경로 선택이 없으므로
    범위 축소안 "피할 칸 앞 정지", #115). 피할 색이 목표 칸 색이면 목표가 우선입니다.
  - 목표를 받고 goal_timeout_s 안에 도착하지 못하면 FAILED → 정지 요청
값(stop_near 등)은 Pi 카메라 장착 각도(#108)를 정한 뒤 실측으로 조정합니다.
"""
from . import protocol


class NavDecision(object):
    def __init__(self, state, stop=False, speed_scale=1.0, detail=""):
        self.state = state
        self.stop = stop                # True면 bridge가 STOP_REQUEST(OPERATOR)를 냄
        self.speed_scale = speed_scale  # 주행 코드가 기본 출력에 곱할 값 (0~1)
        self.detail = detail

    def __repr__(self):
        return "NavDecision({}, stop={}, scale={})".format(self.state, self.stop, self.speed_scale)


class Navigator(object):
    def __init__(self, stop_near=0.85, slow_near=0.5, max_offset=0.5, approach_scale=0.5,
                 min_confidence=0.3, goal_timeout_s=180.0):
        self.stop_near = stop_near
        self.slow_near = slow_near
        self.max_offset = max_offset
        self.approach_scale = approach_scale
        self.min_confidence = min_confidence
        self.goal_timeout_s = goal_timeout_s

        self.goal_slot = None
        self.avoid = []
        self.state = protocol.NAV_IDLE
        self.goal_time = None
        self.slot = None                # 마지막 SLOT_STATUS dict
        self.slot_time = None
        self.passed_avoid = set()       # 출발 명령으로 지나가기로 한 피할 칸 색

    # ---------------------------------------------------------------- 입력
    def set_goal(self, action, slot=None, avoid=None, now=0.0):
        """NAV_GOAL 반영. 상태를 바꾼 경우 True"""
        if action == "park":
            self.goal_slot = slot
            self.avoid = list(avoid or self.avoid)
            self.goal_time = now
            self.passed_avoid = set()
            self.state = protocol.NAV_MOVING
        elif action == "avoid":
            self.avoid = list(avoid or [])
            self.passed_avoid = set()
            if self.state in (protocol.NAV_IDLE, protocol.NAV_FAILED, protocol.NAV_PI_LOST):
                self.state = protocol.NAV_MOVING if self.goal_slot else protocol.NAV_IDLE
        elif action == "go":
            self.clear()
        elif action == "resume":
            self.resume(now)
        elif action in ("stop", "status"):
            return False
        return True

    def resume(self, now=0.0):
        """멈춘 뒤 다시 출발: 도착했으면 목표를 비우고, 피할 칸 앞이면 그 칸은 지나갑니다."""
        if self.state == protocol.NAV_ARRIVED:
            self.clear()
        elif self.state == protocol.NAV_AVOID_STOP:
            if self.slot and self.slot.get("color"):
                self.passed_avoid.add(self.slot["color"])
            self.state = protocol.NAV_MOVING if self.goal_slot else protocol.NAV_IDLE
        elif self.state in (protocol.NAV_VOICE_STOP, protocol.NAV_FAILED, protocol.NAV_PI_LOST):
            self.state = protocol.NAV_MOVING if self.goal_slot else protocol.NAV_IDLE
            if self.goal_slot:
                self.goal_time = now

    def voice_stop(self):
        self.state = protocol.NAV_VOICE_STOP

    def cancel(self, state=protocol.NAV_PI_LOST):
        """Pi 연결이 끊기면 목표를 취소합니다 (선 따라가기 기본 주행으로 돌아감)."""
        self.goal_slot = None
        self.avoid = []
        self.goal_time = None
        self.state = state

    def clear(self):
        self.goal_slot = None
        self.avoid = []
        self.goal_time = None
        self.passed_avoid = set()
        self.state = protocol.NAV_IDLE

    def update_slot(self, msg, recv_time):
        self.slot = msg
        self.slot_time = recv_time

    def fresh_slot(self, now):
        if self.slot is None or self.slot_time is None or now - self.slot_time > protocol.SLOT_STALE_S:
            return None
        if not self.slot.get("detected") or self.slot.get("confidence", 0) < self.min_confidence:
            return None
        return self.slot

    # ---------------------------------------------------------------- 판단
    def step(self, now):
        # 멈춘 상태는 출발(resume) 명령이 올 때까지 유지
        if self.state in (protocol.NAV_ARRIVED, protocol.NAV_AVOID_STOP, protocol.NAV_VOICE_STOP,
                          protocol.NAV_FAILED):
            return NavDecision(self.state, stop=True, speed_scale=0.0)
        if self.state == protocol.NAV_PI_LOST:
            return NavDecision(self.state, stop=False, detail="목표 취소, 기본 주행")

        slot = self.fresh_slot(now)
        if slot is not None:
            color = slot["color"]
            is_goal = self.goal_slot is not None and slot.get("slot") == self.goal_slot
            if not is_goal and color in self.avoid and color not in self.passed_avoid \
                    and slot["near"] >= self.stop_near:
                self.state = protocol.NAV_AVOID_STOP
                return NavDecision(self.state, stop=True, speed_scale=0.0, detail="피할 칸({})".format(color))
            if is_goal:
                if slot["near"] >= self.stop_near and abs(slot["offset"]) <= self.max_offset:
                    self.state = protocol.NAV_ARRIVED
                    return NavDecision(self.state, stop=True, speed_scale=0.0)
                if slot["near"] >= self.slow_near:
                    self.state = protocol.NAV_APPROACH
                    return NavDecision(self.state, speed_scale=self.approach_scale)

        if self.goal_slot is not None:
            if self.goal_time is not None and now - self.goal_time > self.goal_timeout_s:
                self.state = protocol.NAV_FAILED
                return NavDecision(self.state, stop=True, speed_scale=0.0, detail="제한 시간 초과")
            # 목표 칸이 시야에서 사라지면 다시 찾는 중으로 (APPROACH → MOVING)
            self.state = protocol.NAV_MOVING
            return NavDecision(self.state)
        self.state = protocol.NAV_IDLE
        return NavDecision(self.state)
