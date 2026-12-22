"""검은 길 세그멘테이션 추론기.

픽셀마다 길인지 구한 뒤, 화면 아래에서 위로 길을 따라 올라가 목표점을 정합니다.
predict()는 RoadModel과 같은 (x, y, 확신도)를 돌려주므로 제어기 쪽 코드는 그대로 씁니다.
"""
import numpy as np

SIZE = 112           # 모델 입력 한 변
GRID = 56            # 모델 출력 한 변
LOOK = 37            # 목표 x를 읽는 줄 (224 px 화면의 150번째 줄, 기존 라벨과 같은 줄)
START_MIN = 45       # 길이 이 줄보다 아래까지 내려와 있어야 출발합니다.
GAP = 6              # 반사광으로 끊긴 줄은 이만큼까지 이어 봅니다.


def runs(row):
    """1차원 bool 배열의 연속 구간 [(시작, 끝)]."""
    d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def trace(prob, thr=0.5):
    """길 확률 지도에서 (x, y, 확신도)를 구합니다. 길이 없으면 확신도 0."""
    mask = prob > thr
    lost = (0.0, LOOK * 2.0 / GRID - 1, 0.0)
    start = None
    for y in range(GRID - 1, START_MIN - 1, -1):
        found = [r for r in runs(mask[y]) if r[1] - r[0] >= 3]
        if found:
            # 화면 가운데(차량 정면)에 가장 가까운 길에서 시작
            start = (y, min(found, key=lambda r: abs((r[0] + r[1]) / 2.0 - GRID / 2.0)))
            break
    if start is None:
        return lost
    y0, (a, b) = start
    path = {y0: (a + b) / 2.0}
    probs = [prob[y0, a:b].mean()]
    slope, gap = 0.0, 0
    x = path[y0]
    for y in range(y0 - 1, LOOK - 1, -1):
        guess = x + slope
        near = [r for r in runs(mask[y]) if r[1] - r[0] >= 2 and r[0] - 3 <= guess <= r[1] + 3]
        if not near:
            gap += 1
            if gap > GAP:
                return lost
            x = guess
            continue
        gap = 0
        a, b = min(near, key=lambda r: abs((r[0] + r[1]) / 2.0 - guess))
        center = (a + b) / 2.0
        if b - a > 22:                 # 갈림길에서 넓게 붙은 구간은 진행 방향을 유지
            center = min(max(guess, a), b)
        slope = 0.7 * slope + 0.3 * max(-3.0, min(3.0, center - x))
        x = center
        path[y] = x
        probs.append(prob[y, a:b].mean())
    if len(path) < 5 or LOOK not in path:
        return lost
    coverage = len(path) / float(y0 - LOOK + 1)
    return (float(x / (GRID / 2.0) - 1), LOOK * 2.0 / GRID - 1, float(np.mean(probs) * (0.5 + 0.5 * coverage)))


def build_net():
    import torch
    from torch import nn
    import torch.nn.functional as F

    def block(i, o, stride=1, dil=1):
        return nn.Sequential(nn.Conv2d(i, o, 3, stride=stride, padding=dil, dilation=dil, bias=False),
                             nn.BatchNorm2d(o), nn.ReLU())


    class RoadSeg(nn.Module):
        def __init__(self):
            super(RoadSeg, self).__init__()
            self.e1 = block(3, 16, 2)                                       # 56
            self.e2 = nn.Sequential(block(16, 32, 2), block(32, 32))        # 28
            self.e3 = nn.Sequential(block(32, 48, 2), block(48, 48))        # 14
            self.mid = nn.Sequential(block(48, 64, 1, 2), block(64, 48, 1, 4))
            self.d2 = block(48 + 32, 32)
            self.d1 = block(32 + 16, 16)
            self.out = nn.Conv2d(16, 1, 1)

        def forward(self, x):
            a = self.e1(x)
            b = self.e2(a)
            c = self.mid(self.e3(b))
            c = F.interpolate(c, scale_factor=2, mode='nearest')
            c = self.d2(torch.cat((c, b), 1))
            c = F.interpolate(c, scale_factor=2, mode='nearest')
            return self.out(self.d1(torch.cat((c, a), 1)))

    return torch, RoadSeg()


class SegModel(object):
    def __init__(self, payload, device="auto"):
        torch, net = build_net()
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.torch, self.device = torch, torch.device(device)
        self.trained_angle = payload.get("angle")
        net.load_state_dict(payload["weights"])
        self.net = net.to(self.device).eval()
        self.last_prob = None
        self.predict(np.zeros((224, 224, 3), dtype=np.uint8))

    def probability(self, frame):
        import cv2
        rgb = cv2.cvtColor(cv2.resize(frame, (SIZE, SIZE), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        tensor = self.torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float()
        tensor = tensor.div_(127.5).sub_(1).unsqueeze(0).to(self.device)
        with self.torch.no_grad():
            return self.net(tensor)[0, 0].sigmoid().cpu().numpy()

    def predict(self, frame):
        self.last_prob = self.probability(frame)
        return trace(self.last_prob)
