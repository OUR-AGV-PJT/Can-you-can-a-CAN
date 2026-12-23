# -*- coding: utf-8 -*-
"""검은 길 영역 초벌 마스크 생성 (224x224, 0=길 아님, 255=길)."""
import cv2
import numpy as np


def dark_mask(frame, top=0.30):
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (5, 5), 0), cv2.COLOR_BGR2HSV)
    s = hsv[..., 1].astype(np.int16)
    v = hsv[..., 2].astype(np.int16)
    bg = cv2.blur(hsv[..., 2], (61, 61)).astype(np.int16)
    m = ((v < bg - 20) & (v < 140) & (s < 90)).astype(np.uint8)
    m[:int(h * top)] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    out = np.zeros((h, w), np.uint8)
    for i in range(1, n):
        if st[i][4] >= 200:
            out[lab == i] = 255
    return out


def mat_mask(frame, top=0.30):
    """매트 바탕: 흰 부분 + 색깔 칸. 초록 카펫(올리브색)은 뺍니다."""
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (5, 5), 0), cv2.COLOR_BGR2HSV)
    hue, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    t, _ = cv2.threshold(v[int(h * top):], 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    white = (v > max(138, min(t, 165))) & (s < 70)
    tile = (s >= 90) & (v > 60) & ~((hue > 30) & (hue < 58))
    m = (white | tile).astype(np.uint8)
    m[:int(h * top)] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    for i in range(1, n):
        if st[i][4] < 250:
            m[lab == i] = 0
    return m


def _near(m, k):
    """(왼쪽, 오른쪽) k픽셀 안에 매트가 있는지."""
    h, w = m.shape
    c = np.concatenate([np.zeros((h, 1), np.int32), np.cumsum(m, axis=1, dtype=np.int32)], axis=1)
    x = np.arange(w)
    left = c[:, x] - c[:, np.maximum(0, x - k)] >= 4
    right = c[:, np.minimum(w, x + 1 + k)] - c[:, x + 1] >= 4
    return left, right


def draft_mask(frame, top=0.30, k=55):
    d = dark_mask(frame, top) > 0
    m = mat_mask(frame, top)
    h, w = d.shape
    v = cv2.GaussianBlur(frame, (5, 5), 0).max(axis=2)
    left, right = _near(m, k)
    up, down = [a.T for a in _near(m.T, k)]
    x = np.arange(w)[None, :]
    y = np.arange(h)[:, None]
    black = v < 92                      # 화면 끝에 걸친 부분은 확실히 검을 때만 인정
    left = left | ((x < k) & black)
    right = right | ((x >= w - k) & black)
    down = down | ((y >= h - k) & black)
    keep = (d & ((left & right) | (up & down))).astype(np.uint8)
    keep = cv2.morphologyEx(keep, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(keep, 8)
    out = np.zeros((h, w), np.uint8)
    ring_k = np.ones((9, 9), np.uint8)
    for i in range(1, n):
        if st[i][4] < 150:
            continue
        c = (lab == i).astype(np.uint8)
        ring = (cv2.dilate(c, ring_k) > 0) & (c == 0)
        need = 0.25 if np.median(v[c > 0]) < 82 else 0.45   # 확실히 검으면 둘레 조건 완화
        if m[ring].mean() >= need:
            out[c > 0] = 255
    # 128 = 애매함(학습 제외): 매트 근처의 검은 픽셀인데 길로 확정하지 못한 곳
    near_mat = cv2.dilate(m, np.ones((15, 15), np.uint8)) > 0
    unsure = d & black & near_mat & (out == 0)
    out[unsure] = 128
    return out


def overlay(frame, mask):
    o = frame.copy()
    for val, col in ((255, (0, 255, 0)), (128, (0, 0, 255))):
        k = mask == val
        o[k] = (0.45 * o[k] + 0.55 * np.array(col)).astype(np.uint8)
    return o
