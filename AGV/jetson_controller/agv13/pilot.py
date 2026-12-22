"""자동 주행 판단 (PJT08 drive_core.motor_command 기반).

추론 방식
- model : RoadNet 예측(x, y, 확신도)만 사용
- opencv: OpenCV 테이프 검출 x만 사용
- hybrid: 모델이 확신하고(confidence 이상) 테이프 위치와 tape_agreement 안에서 일치할 때만
          모델 값으로 주행합니다. 하나라도 아니면 정지합니다.
"""
import math

OPENCV_Y = 0.5        # 테이프 검출은 x만 주므로 고정 전방 거리(y)를 가정합니다.


def motor_command(x, y, cfg):
    """목표점(x, y)을 좌우 모터 출력으로 바꿉니다. x는 오른쪽이 +, 화면 하단 중앙이 차량 기준점."""
    bearing = math.atan2(x, max(cfg["min_y"], 1 - y))
    turn = max(-cfg["steer_limit"], min(cfg["steer_limit"], cfg["steer_gain"] * bearing))
    speed = cfg["base_speed"] - cfg["slow_gain"] * min(1.0, abs(bearing))
    if abs(x) >= cfg["slow_at_x"]:
        speed *= 0.7
    return max(0.0, speed + turn), max(0.0, speed - turn)


class Pilot(object):
    START_FRAMES = 3   # 연속으로 유효한 프레임이 이만큼 쌓여야 출발합니다 (오검출 출발 방지).

    def __init__(self, cfg):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.good = 0
        self.state = "WAITING"
        self.source = "-"

    def decide(self, method, pred, tape_x):
        """pred=(x, y, conf) 또는 None. 반환: (left, right, source)."""
        cfg = self.cfg
        target = None
        model_ok = (pred is not None and all(math.isfinite(v) for v in pred)
                    and pred[2] >= cfg["confidence"])
        if method == "model" and model_ok:
            target, self.source = (pred[0], pred[1]), "model"
        elif method == "opencv" and tape_x is not None:
            target, self.source = (tape_x, OPENCV_Y), "opencv"
        elif method == "hybrid":
            # 모델이 확신하고 테이프 위치와도 맞을 때만 주행합니다 (2026-12-21 변경).
            # 예전에는 둘이 어긋나면 테이프 값으로 계속 갔는데, 매트 밖 카펫 경계를 선으로 착각해 길을 벗어났습니다.
            if model_ok and tape_x is not None and abs(tape_x - pred[0]) < cfg["tape_agreement"]:
                target, self.source = (pred[0], pred[1]), "model"
        if target is None:
            self.good = 0
            self.state = "LOST" if self.state != "WAITING" else "WAITING"
            self.source = "-"
            return 0.0, 0.0, self.source
        self.good += 1
        if self.good < self.START_FRAMES and self.state in ("WAITING", "LOST"):
            return 0.0, 0.0, self.source
        left, right = motor_command(target[0], target[1], cfg)
        self.state = "SLOW" if abs(target[0]) >= cfg["slow_at_x"] else "FOLLOW"
        return left, right, self.source
