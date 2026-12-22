"""Road Following 인식부 (PJT08 road.py · line_check.py에서 가져옴).

- RoadNet: 96x96 입력, (x, y, 길 보임 logit)을 출력하는 회귀 CNN (PJT08 학습 모델)
- stripe_position: 굵은 검은 선(thick_line_position)을 먼저 찾고, 없으면 얇은 테이프 규칙(thin_stripe_position)을 씁니다
torch와 cv2는 Jetson에 설치되어 있으며, PC 검증에서는 없어도 OpenCV 대체 경로가 동작합니다.
"""
import os

import numpy as np

SIZE = 96
STRIPE_ROWS = (162, 174, 186, 198, 210)

try:
    import cv2
except ImportError:  # PC 검증 환경
    cv2 = None


def to_gray(frame):
    if cv2 is not None:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return frame[..., :3].astype(np.float32).dot([0.114, 0.587, 0.299])


def thin_stripe_position(frame):
    """(기존 규칙) 어두운 얇은 테이프 줄을 아래쪽 여러 행에서 찾아 x(-1~1)를 돌려줍니다. 못 찾으면 None."""
    gray = to_gray(frame)
    h, w = gray.shape
    scale = 224.0 / w
    rows = [min(h - 1, int(r / scale)) for r in STRIPE_ROWS]
    xs = np.arange(12, w - 12)
    found = []
    for y in rows:
        cs = np.concatenate(([0.0], np.cumsum(gray[y])))
        center = (cs[xs + 4] - cs[xs - 3]) / 7.0
        left = (cs[xs - 7] - cs[xs - 12]) / 5.0
        right = (cs[xs + 13] - cs[xs + 8]) / 5.0
        contrast = np.minimum(left, right) - center
        ok = (center < 115) & (contrast >= 14)
        if ok.any():
            masked = np.where(ok, contrast, -np.inf)
            best = np.flatnonzero(masked == masked.max())[-1]
            found.append(int(xs[best]))
    if len(found) < 3 or any(abs(a - b) > 18 for a, b in zip(found, found[1:])):
        return None
    return found[len(found) // 2] / (w / 2.0) - 1


LINE_TOP = 0.45          # 화면 위에서 45% 아래쪽만 봅니다.
LINE_LOOK_ROW = 150      # 224 px 화면 기준 목표 x를 읽는 줄 (RoadNet 학습 라벨과 같은 줄)


def thick_line_position(frame):
    """굵은 검은 선(폭 30~40 px, 인쇄 매트)의 x(-1~1). 못 찾으면 None.

    - 무채색(채도 < 90)이면서 주변 평균보다 25 이상 어두운 부분만 선으로 봅니다.
      보라·파랑·주황 사각형은 채도가 높아 빠지고, 조명 반사로 밝아진 선도 잡힙니다.
    - 화면 아래 30줄 안까지 내려오는 덩어리 중 크고 가운데에 가까운 것을 고릅니다.
    """
    if cv2 is None:
        return None
    h, w = frame.shape[:2]
    top = int(h * LINE_TOP)
    hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (5, 5), 0), cv2.COLOR_BGR2HSV)
    s = hsv[..., 1].astype(np.int16)
    v = hsv[..., 2].astype(np.int16)
    bg = cv2.blur(hsv[..., 2], (61, 61)).astype(np.int16)
    mask = ((v < bg - 25) & (v < 140) & (s < 90)).astype(np.uint8)[top:]
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    best, best_score = None, -1e9
    for i in range(1, count):
        _x0, y0, width, height, area = stats[i]
        if area < 200 or y0 + height < mask.shape[0] - 40 or width > w * 0.8:
            continue
        low = y0 + height                      # 덩어리의 가장 아래 10줄 (반사로 맨 아래가 끊겨도 됨)
        bottom = np.flatnonzero((labels[max(0, low - 10):low] == i).any(axis=0))
        if len(bottom) == 0:
            continue
        score = area - 6 * abs(bottom.mean() - w / 2.0)
        if score > best_score:
            best, best_score = i, score
    if best is None:
        return None
    row = min(mask.shape[0] - 1, max(0, int(LINE_LOOK_ROW * h / 224.0) - top))
    for r in list(range(row, mask.shape[0])) + list(range(row, 0, -1)):
        xs = np.flatnonzero(labels[r] == best)
        if len(xs):
            return float(xs.mean() / (w / 2.0) - 1)
    return None


def stripe_position(frame):
    """선 x(-1~1). 굵은 선 검출을 먼저 쓰고, 못 찾으면 기존 얇은 테이프 규칙을 씁니다."""
    x = thick_line_position(frame)
    return x if x is not None else thin_stripe_position(frame)


class RoadModel(object):
    """프로그램 시작 시 한 번만 로드해 두는 RoadNet 추론기 (F1303)."""

    def __init__(self, checkpoint, device="auto"):
        import torch
        from torch import nn

        class RoadNet(nn.Module):
            def __init__(self):
                super(RoadNet, self).__init__()
                self.features = nn.Sequential(
                    nn.Conv2d(3, 16, 5, stride=2, padding=2), nn.ReLU(),
                    nn.Conv2d(16, 24, 3, stride=2, padding=1), nn.ReLU(),
                    nn.Conv2d(24, 32, 3, stride=2, padding=1), nn.ReLU(),
                    nn.Conv2d(32, 48, 3, stride=2, padding=1), nn.ReLU(),
                    nn.AdaptiveAvgPool2d((3, 3)),
                )
                self.head = nn.Sequential(nn.Linear(48 * 9, 64), nn.ReLU(), nn.Linear(64, 3))

            def forward(self, images):
                result = self.head(self.features(images).flatten(1))
                return torch.cat((result[:, :2].tanh(), result[:, 2:]), dim=1)

        if not os.path.isfile(checkpoint):
            raise IOError("모델 파일이 없습니다: " + checkpoint)
        payload = torch.load(checkpoint, map_location="cpu")
        self.trained_angle = payload.get("angle")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.torch = torch
        self.device = torch.device(device)
        self.net = RoadNet()
        self.net.load_state_dict(payload["weights"])
        self.net.to(self.device).eval()
        # 첫 추론은 CUDA 초기화로 느리므로 로드 단계에서 미리 한 번 돌려 둡니다.
        self.predict(np.zeros((224, 224, 3), dtype=np.uint8))

    def predict(self, frame):
        resized = cv2.resize(frame, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        tensor = self.torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float()
        tensor = tensor.div_(127.5).sub_(1).unsqueeze(0).to(self.device)
        with self.torch.no_grad():
            out = self.net(tensor)[0]
        x, y = out[:2].tolist()
        return x, y, float(out[2].sigmoid())


def try_load_model(checkpoint):
    """모델 로드를 시도하고 (모델, 메시지)를 돌려줍니다. 실패하면 모델은 None입니다."""
    try:
        import torch
        payload = torch.load(checkpoint, map_location="cpu")
        if payload.get("kind") == "seg":          # 길 영역 세그멘테이션 모델
            from .segment import SegModel
            model, name = SegModel(payload), "길 세그멘테이션"
        else:
            model, name = RoadModel(checkpoint), "RoadNet"
        return model, "{} 로드 완료 ({}, 학습 각도 {}°)".format(name, model.device, model.trained_angle)
    except Exception as error:
        return None, "RoadNet 로드 실패 → OpenCV 주행만 사용: {}".format(error)
