"""뒤 카메라 화면에서 주차 칸을 색별로 나누는 AI 모델 (작은 분할 모델, OpenCV DNN + ONNX)

칸 색 목록은 slotnet.json의 classes입니다. protocol.COLORS와 다르면 불러올 때 멈춥니다.
입력은 색 보정을 하지 않은 카메라 화면(바로 선 방향)입니다.
"""
import json
import os

import cv2
import numpy as np

from . import protocol

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "slotnet.json"), encoding="utf-8") as _f:
    META = json.load(_f)
CLASSES = tuple(META["classes"])        # ("background", "red", ...) 순서 = 모델 출력 번호
COLORS = CLASSES[1:]
if COLORS != protocol.COLORS:
    raise RuntimeError("모델의 칸 색 {}과 protocol.COLORS {}가 다릅니다".format(COLORS, protocol.COLORS))


class SlotNet(object):
    def __init__(self, path=None, threads=3):
        cv2.setNumThreads(threads)
        self.net = cv2.dnn.readNetFromONNX(path or os.path.join(HERE, META["model"]))
        self.w, self.h = META["input"]

    def __call__(self, frame):
        """frame(BGR) → 같은 크기의 분류 번호 화면 (0 배경, 1.. 칸 색)"""
        h, w = frame.shape[:2]
        x = cv2.resize(frame, (self.w, self.h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255 - 0.5
        self.net.setInput(x.transpose(2, 0, 1)[None])
        out = self.net.forward()[0]
        out = np.stack([cv2.resize(c, (w, h), interpolation=cv2.INTER_LINEAR) for c in out])
        return out.argmax(0).astype(np.uint8)


def pick(classes, color):
    """분류 번호 화면에서 한 색만 0/255 마스크로"""
    if color not in COLORS:
        return np.zeros_like(classes)
    return ((classes == CLASSES.index(color)) * 255).astype(np.uint8)
