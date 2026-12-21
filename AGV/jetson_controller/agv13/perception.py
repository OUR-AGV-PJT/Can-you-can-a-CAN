"""Road Following 인식부 (PJT08 road.py · line_check.py에서 가져옴).

- RoadNet: 96x96 입력, (x, y, 길 보임 logit)을 출력하는 회귀 CNN (PJT08 학습 모델)
- stripe_position: 25° 카메라 각도에서 바닥 테이프의 x 위치를 찾는 OpenCV 규칙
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


def stripe_position(frame):
    """어두운 테이프 줄을 아래쪽 여러 행에서 찾아 x(-1~1)를 돌려줍니다. 못 찾으면 None."""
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
        model = RoadModel(checkpoint)
        return model, "RoadNet 로드 완료 ({}, 학습 각도 {}°)".format(model.device, model.trained_angle)
    except Exception as error:
        return None, "RoadNet 로드 실패 → OpenCV 주행만 사용: {}".format(error)
