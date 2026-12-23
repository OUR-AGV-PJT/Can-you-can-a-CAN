"""지금 카메라 각도 사진의 칸 마스크 초안. 색 범위로 칠하고, 경계는 255. 초안은 반드시 시트로 눈 확인."""
import cv2, numpy as np
C = ['red', 'orange', 'yellow', 'green', 'blue', 'purple']
H = {'red': [(0, 90, 90, 6, 255, 255), (168, 90, 90, 179, 255, 255)], 'orange': [(7, 110, 50, 19, 255, 255)], 'yellow': [(21, 90, 110, 36, 255, 255)],
     'green': [(60, 45, 60, 95, 255, 255)], 'blue': [(100, 70, 45, 122, 255, 255)], 'purple': [(122, 75, 45, 150, 255, 255), (122, 28, 135, 150, 255, 255)]}
def mask(f, colors, top=130, amin=250, split=None, loose=False):
    """split: 이 줄보다 위에 중심이 있는 보라 덩어리는 빛이 비친 파란 칸으로 봄. 작은 덩어리(1000점 미만)는 255"""
    h = cv2.cvtColor(cv2.GaussianBlur(f, (5, 5), 0), cv2.COLOR_BGR2HSV); g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    t = cv2.blur(np.abs(g - cv2.GaussianBlur(g, (9, 9), 0)), (9, 9)); o = np.zeros(f.shape[:2], np.uint8); band = o.copy()
    for c in colors:
        m = sum(cv2.inRange(h, l[:3], l[3:]).astype(int) for l in (H[c] if not (loose and c == 'purple') else [(122, 28, 45, 150, 255, 255)])); m = np.minimum(m, 255).astype(np.uint8); m[t > 5] = 0; m[:top] = 0
        m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5))), cv2.MORPH_CLOSE, np.ones((9, 9)))
        n, l, s, _ = cv2.connectedComponentsWithStats(m); m = np.isin(l, [i for i in range(1, n) if s[i, 4] > amin]).astype(np.uint8)
        n, l, s, _ = cv2.connectedComponentsWithStats(1 - m); m |= np.isin(l, [i for i in range(1, n) if s[i, 4] < 6000 and s[i, 0] > 0 and s[i, 1] + s[i, 3] < 480 and s[i, 0] + s[i, 2] < 640]).astype(np.uint8)   # 안쪽 구멍 메움
        n, l, s, ce = cv2.connectedComponentsWithStats(m)
        if c == 'yellow' and n > 2:               # 전선에 비친 띠와 전선 너머 좁은 띠: 가장 큰 덩어리만 칠하고 나머지는 무시
            q = (m > 0) & (l != 1 + s[1:, 4].argmax()); m[q] = 0; band |= cv2.dilate(q.astype(np.uint8), np.ones((7, 7), np.uint8)); n, l, s, ce = cv2.connectedComponentsWithStats(m)
        if c in ('purple', 'blue'):               # 반사광으로 파인 자리
            band |= ((cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))) > 0) & (m == 0)).astype(np.uint8)
        for i in range(1, n):
            o[l == i] = 5 if c == 'purple' and split and ce[i][1] < split else C.index(c) + 1
        far = np.isin(l, [i for i in range(1, n) if s[i, 4] < 1000]).astype(np.uint8); band |= cv2.dilate(far, np.ones((13, 13), np.uint8))
        k = np.ones((5, 5), np.uint8); band |= cv2.dilate(m, k) - cv2.erode(m, k, borderValue=1)
    if split:                                   # 한 파란 칸 안에서 갈린 경계는 다시 파랑으로
        b = cv2.morphologyEx((o == 5).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9))); b[int(split) + 20:] = 0
        k = np.ones((5, 5), np.uint8); inner = cv2.erode(b, k, borderValue=1); big = cv2.connectedComponentsWithStats(b)
        keep = np.isin(big[1], [i for i in range(1, big[0]) if big[2][i, 4] >= 1000]); o[(inner > 0) & keep] = 5; band[(inner > 0) & keep] = 0
    o[band > 0] = 255
    return o
