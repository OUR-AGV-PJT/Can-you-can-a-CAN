# -*- coding: utf-8 -*-
"""후방 카메라 바닥 좌표 (parkpose.py에서 옮김)"""
import cv2, numpy as np

F, PH, RO, K, A = 528.1, 0.400, 0.087, 0.134, 1.177
HT = 0.66      # 14:43 촬영본의 칸 모서리로 다시 구함: 카메라가 22번 때보다 12도 더 숙고 높이는 약 2/3. 길이 단위는 22번 때 카메라 높이 그대로
#     # 초점, 숙인 각, 기운 각, 왜곡, 칸 반 변
W, H = 640, 480


def ground(uv):
    x = (np.asarray(uv, float) - [W / 2, H / 2]) / F
    x = x * (1 + K * (x ** 2).sum(-1, keepdims=True))
    c, s = np.cos(RO), np.sin(RO)
    a, b = c * x[..., 0] + s * x[..., 1], -s * x[..., 0] + c * x[..., 1]
    d = np.maximum(b * np.cos(PH) + np.sin(PH), 1e-3)
    return np.stack([a / d, (np.cos(PH) - b * np.sin(PH)) / d], -1) * HT


def mat_edges(f):
    """후방 화면에서 흰 매트와 거친 카펫의 경계선 최대 3개. [(n, d, 점 수)]: 바닥에서 n·p = d (d > 0)"""
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    t = cv2.blur(np.abs(g - cv2.GaussianBlur(g, (9, 9), 0)), (13, 13)) > 4.0
    # 길·칸 테두리처럼 가는 띠는 빼고 넓은 거친 면(카펫)만 남김
    t = cv2.morphologyEx(t.astype(np.uint8), cv2.MORPH_OPEN, np.ones((21, 21), np.uint8)) > 0
    s = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    P = []
    for x in range(8, W - 6, 8):
        c = t[:, x]
        # 거친 면이 25픽셀 이상 이어지는 가장 아래 위치
        k = np.convolve(c[::-1].astype(int), np.ones(26, int), 'valid') >= 25
        if not k.any():
            continue
        y = H - 1 - int(k.argmax())
        if y < 60 or y > H - 12:
            continue
        w = s[min(y + 12, H - 12):min(y + 26, H - 2), x]
        if len(w) and np.median(w[:, 2]) > 120 and np.median(w[:, 1]) < 60:     # 바로 아래가 흰 매트
            P.append((x, y - 6))                # 흐림 때문에 12픽셀 아래로 치우치는 것을 뺌
    L = []
    if len(P) < 12:
        return L
    Q = ground(np.array(P, float))
    Q = Q[(Q[:, 1] < 9) & (Q[:, 1] > 0)]
    for _ in range(3):
        best = None
        for i in range(0, len(Q) - 5, 3):
            for j in range(i + 5, len(Q), 4):
                v = Q[j] - Q[i]
                n = np.array([-v[1], v[0]]) / max(np.hypot(*v), 1e-6)
                r = np.abs((Q - Q[i]).dot(n)) < 0.03 * Q[:, 1]
                if best is None or r.sum() > best.sum():
                    best = r
        if best is None or best.sum() < 12:
            break
        q = Q[best]
        w = 1 / q[:, 1] ** 2
        m = (q * w[:, None]).sum(0) / w.sum()
        n = np.linalg.eigh(((q - m) * w[:, None]).T.dot(q - m))[1][:, 0]
        d = float(n.dot(m))
        if d < 0:
            n, d = -n, -d
        L.append((n, d, int(best.sum())))
        Q = Q[~best]
    return L
