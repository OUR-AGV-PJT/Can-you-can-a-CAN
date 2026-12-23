# -*- coding: utf-8 -*-
"""눈으로 검수한 결과를 초벌 마스크에 반영합니다. 번호는 data/labels.csv의 행 번호(0부터)."""
import cv2
import numpy as np
from label_road import mat_mask, _near

# 애매함(128)으로 남았지만 실제로는 길인 사진
PROMOTE = (list(range(515, 519)) + [529, 539, 540] + list(range(759, 764)) + [903, 904]
           + list(range(1029, 1036)) + list(range(1046, 1084)))
UNSURE = [206, 207, 764]               # 칸 모서리를 길로 칠함 -> 학습 제외
DROP_SMALL = [219, 222]                # 작은 오검출 덩어리 제거
DROP_RIGHT = [1030, 1043, 1044]        # 케이블/카펫 (화면 오른쪽) 제거


def comps(m):
    n, lab, st, cen = cv2.connectedComponentsWithStats(m.astype(np.uint8), 8)
    return [(lab == i, st[i], cen[i]) for i in range(1, n)]


def fix(i, image, frame, mask):
    m = mask.copy()
    if image.startswith('c1/'):        # 카펫 사진: 길 없음. 왼쪽 끝에 걸친 선만 학습 제외
        keep = (m > 0) & (np.arange(224)[None, :] < 30)
        m[:] = 0
        m[keep] = 128
        return m
    if i in PROMOTE:
        for c, st, cen in comps(m == 128):
            if st[4] >= 100 and cen[1] > 75:
                m[c] = 255
    if i in UNSURE:
        m[m == 255] = 128
    if i in DROP_SMALL:
        for c, st, cen in comps(m == 255):
            if st[4] < 500:
                m[c] = 0
    if i in DROP_RIGHT:
        for c, st, cen in comps(m == 255):
            if cen[0] > 85:
                m[c] = 0
    # 반사광으로 끊긴 길: 길 근처에서 양옆이 매트인데 흰색도 색깔 칸도 아닌 회색 -> 학습 제외
    road = (m == 255).astype(np.uint8)
    if road.any():
        hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (5, 5), 0), cv2.COLOR_BGR2HSV)
        left, right = _near(mat_mask(frame), 55)
        near = cv2.dilate(road, np.ones((111, 41), np.uint8)) > 0
        grey = (hsv[..., 1] < 95) & (hsv[..., 2] < 160) & left & right & near & (m == 0)
        dark = (hsv[..., 2] < 92) & (hsv[..., 1] < 95) & near & (m == 0)
        dark &= cv2.dilate(mat_mask(frame), np.ones((41, 41), np.uint8)) > 0
        grey |= dark                   # 검은데 길로 못 잡은 곳도 '길 아님'으로 가르치지 않음
        grey[:75] = False
        m[grey] = 128
    return m
