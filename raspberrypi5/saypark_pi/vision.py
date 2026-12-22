"""Pi 카메라 색 칸 인식 (docs/SAYPARK.md 3.1·4장, WBS #118·#122)

Pi 카메라는 차량 **뒤**에 달려 뒤쪽 바닥을 봅니다. 바닥의 색 칸(빨강·주황·노랑·초록·파랑·보라 6색)을
AI 분할 모델(ModelSlotDetector, slotnet.py)로 찾고 칸 하나를 SLOT_STATUS로 보냅니다. 목표 색(prefer)이 화면에 있으면 그 색을,
없으면 가장 큰 칸을 보냅니다. near·offset의 뜻은 protocol.slot_body 설명을 따릅니다
(near 1 = 화면 맨 아래 = 뒤 범퍼 바로 뒤, offset은 화면 기준).

칸 구분
  칸은 색으로만 구분합니다(2026-12-21 결정). Jetson은 색으로 목표 칸을 찾습니다.
  하위 호환으로 설정의 slot_colors(칸 번호 → 색)로 SLOT_STATUS.slot 번호도 채웁니다
  (기본 1=red, 2=blue, 3=green, 4=yellow, 5=orange: 예전 4색 번호를 그대로 두고 주황을 5번, 보라를 6번으로 추가).

SlotDetector는 모델을 넣기 전의 HSV 색 분할 방식입니다. 비교와 비상용으로 남겨 두었고 보라색은 없습니다.
HSV 기준값은 조명 3종 × 거리 3단계 촬영(#113) 뒤 config.json의 hsv_ranges로 조정합니다.
빨강·주황·노랑은 색상(H)이 붙어 있어 기본 범위 사이에 빈 칸을 두었습니다(아래 DEFAULT_HSV).
"""
import logging

log = logging.getLogger("saypark.vision")

try:
    import cv2
    import numpy as np
except ImportError:                     # pragma: no cover - PC 시험 환경에 따라
    cv2 = None
    np = None

# OpenCV HSV: H 0~179(도/2), S·V 0~255. 빨강은 색상환 양 끝이라 범위가 둘입니다.
# H 범위가 겹치지 않게 경계마다 1~2칸씩 비워 둡니다: 빨강 ~6 | 주황 8~18 | 노랑 21~34 | 초록 40~85 | 파랑 95~128
#   예) 주황 RGB(255,140,0) H≈16, 빨강 RGB(220,40,40) H=0, 노랑 RGB(230,220,40) H≈28
DEFAULT_HSV = {
    "red": [[[0, 120, 80], [6, 255, 255]], [[170, 120, 80], [179, 255, 255]]],
    "orange": [[[8, 120, 100], [18, 255, 255]]],
    "yellow": [[[21, 120, 100], [34, 255, 255]]],
    "green": [[[40, 80, 60], [85, 255, 255]]],
    "blue": [[[95, 120, 60], [128, 255, 255]]],
}
DEFAULT_SLOT_COLORS = {"1": "red", "2": "blue", "3": "green", "4": "yellow", "5": "orange", "6": "purple"}


class SlotObservation(object):
    def __init__(self, detected=False, slot=None, color=None, offset=0.0, near=0.0,
                 confidence=0.0, bbox=None):
        self.detected = detected
        self.slot = slot
        self.color = color
        self.offset = offset
        self.near = near
        self.confidence = confidence
        self.bbox = bbox

    def body(self):
        from . import protocol
        return protocol.slot_body(self.detected, self.slot, self.color, self.offset, self.near, self.confidence)

    def __repr__(self):
        return "SlotObservation(detected={}, slot={}, color={}, offset={:.2f}, near={:.2f}, conf={:.2f})".format(
            self.detected, self.slot, self.color, self.offset, self.near, self.confidence)


class SlotDetector(object):
    """frame(BGR) → SlotObservation

    min_area_ratio : 화면 넓이 대비 이보다 작은 덩어리는 잡음으로 버림
    full_area_ratio: 이 넓이 비율 이상이면 신뢰도 1.0
    """

    def __init__(self, hsv_ranges=None, slot_colors=None, min_area_ratio=0.01, full_area_ratio=0.08,
                 blur=5, roi_top=0.0):
        if cv2 is None:
            raise RuntimeError("opencv-python과 numpy가 필요합니다 (pip install opencv-python-headless numpy)")
        self.hsv_ranges = hsv_ranges or DEFAULT_HSV
        slot_colors = slot_colors or DEFAULT_SLOT_COLORS
        self.color_to_slot = {color: int(slot) for slot, color in slot_colors.items()}
        self.min_area_ratio = min_area_ratio
        self.full_area_ratio = full_area_ratio
        self.blur = blur
        self.roi_top = roi_top          # 화면 위쪽 이 비율은 무시 (먼 바닥·벽)
        self._kernel = np.ones((5, 5), np.uint8)

    def slot_for(self, color):
        return self.color_to_slot.get(color)

    def mask(self, hsv, color):
        total = None
        for low, high in self.hsv_ranges[color]:
            m = cv2.inRange(hsv, np.array(low, np.uint8), np.array(high, np.uint8))
            total = m if total is None else cv2.bitwise_or(total, m)
        total = cv2.morphologyEx(total, cv2.MORPH_OPEN, self._kernel)
        return cv2.morphologyEx(total, cv2.MORPH_CLOSE, self._kernel)

    def detect(self, frame, prefer=None):
        """prefer: 목표 색. 그 색 칸이 화면에 있으면 다른 색이 더 커도 목표 색 칸을 보냅니다."""
        h, w = frame.shape[:2]
        top = int(h * self.roi_top)
        img = frame[top:, :]
        if self.blur:
            img = cv2.GaussianBlur(img, (self.blur, self.blur), 0)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        best = None
        for color in self.hsv_ranges:
            contours = cv2.findContours(self.mask(hsv, color), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < self.min_area_ratio * w * h:
                    continue
                # 목표 색이면 우선, 같은 우선순위끼리는 큰 것
                rank = (color == prefer, area)
                if best is None or rank > best[3]:
                    best = (area, color, cv2.boundingRect(cnt), rank)
        if best is None:
            return SlotObservation(False)
        area, color, (x, y, bw, bh), _ = best
        cx = x + bw / 2.0
        bottom = top + y + bh
        offset = max(-1.0, min(1.0, (cx - w / 2.0) / (w / 2.0)))
        near = max(0.0, min(1.0, bottom / float(h)))
        confidence = max(0.0, min(1.0, area / (self.full_area_ratio * w * h)))
        return SlotObservation(True, self.slot_for(color), color, offset, near, confidence,
                               (x, top + y, bw, bh))


class ModelSlotDetector(object):
    """frame(BGR) → SlotObservation. 칸은 AI 모델이 색별로 나눈 화면에서 찾습니다.

    last_classes: 마지막 화면의 분류 번호. 칸 위치 계산처럼 같은 마스크가 필요한 곳에서 씁니다.
    net: frame → 분류 번호 화면. 주지 않으면 slotnet.SlotNet을 씁니다.
    """

    def __init__(self, slot_colors=None, min_area_ratio=0.01, full_area_ratio=0.08, roi_top=0.0, net=None):
        if cv2 is None:
            raise RuntimeError("opencv-python과 numpy가 필요합니다 (pip install opencv-python-headless numpy)")
        from . import slotnet
        self.colors, self.pick = slotnet.COLORS, slotnet.pick
        self.net = net or slotnet.SlotNet()
        self.color_to_slot = {color: int(slot) for slot, color in (slot_colors or DEFAULT_SLOT_COLORS).items()}
        self.min_area_ratio = min_area_ratio
        self.full_area_ratio = full_area_ratio
        self.roi_top = roi_top
        self.last_classes = None

    def slot_for(self, color):
        return self.color_to_slot.get(color)

    def detect(self, frame, prefer=None):
        """prefer: 목표 색. 그 색 칸이 화면에 있으면 다른 색이 더 커도 목표 색 칸을 보냅니다."""
        h, w = frame.shape[:2]
        self.last_classes = self.net(frame)
        best = None
        for color in self.colors:
            mask = self.pick(self.last_classes, color)
            mask[:int(h * self.roi_top)] = 0
            n, _, stats, centers = cv2.connectedComponentsWithStats(mask)
            for k in range(1, n):
                x, y, bw, bh, area = [int(v) for v in stats[k]]
                rank = (color == prefer, area)
                if area >= self.min_area_ratio * w * h and (best is None or rank > best[0]):
                    best = (rank, color, (x, y, bw, bh), x + bw / 2.0)
        if best is None:
            return SlotObservation(False)
        (_, area), color, (x, y, bw, bh), cx = best
        return SlotObservation(True, self.slot_for(color), color, max(-1.0, min(1.0, cx / (w / 2.0) - 1.0)),
                               min(1.0, (y + bh) / float(h)), min(1.0, area / (self.full_area_ratio * w * h)),
                               (x, y, bw, bh))


def draw(frame, obs):
    """디버그 화면: 찾은 칸에 상자와 글자를 그립니다."""
    if obs.detected and obs.bbox:
        x, y, w, h = obs.bbox
        cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 255, 255), 2)
        cv2.putText(frame, "slot {} {} near {:.2f}".format(obs.slot, obs.color, obs.near), (x, max(15, y - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return frame


class CameraSource(object):
    """Pi 카메라(picamera2)를 먼저 쓰고, 없으면 OpenCV 카메라·영상 파일을 씁니다."""

    def __init__(self, source="picamera2", width=640, height=480, rotate180=False):
        self.source = source
        self.width = width
        self.height = height
        self.rotate180 = rotate180
        self._picam = None
        self._cap = None

    def open(self):
        if self.source == "picamera2":
            try:
                from picamera2 import Picamera2
                self._picam = Picamera2()
                config = self._picam.create_video_configuration(
                    main={"size": (self.width, self.height), "format": "RGB888"})
                self._picam.configure(config)
                self._picam.start()
                return self
            except Exception as error:      # picamera2가 없거나 카메라 미연결
                log.warning("picamera2를 쓸 수 없어 OpenCV 카메라 0번으로 바꿉니다: %s", error)
                self.source = 0
        src = int(self.source) if str(self.source).isdigit() else self.source
        self._cap = cv2.VideoCapture(src)
        if not self._cap.isOpened():
            raise RuntimeError("카메라를 열 수 없음: {}".format(self.source))
        return self

    def read(self):
        frame = self._read()
        return cv2.rotate(frame, cv2.ROTATE_180) if frame is not None and self.rotate180 else frame

    def _read(self):
        if self._picam is not None:
            # RGB888 형식은 메모리 배치가 BGR이라 OpenCV에 바로 넣을 수 있습니다.
            return self._picam.capture_array()
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self):
        if self._picam is not None:
            self._picam.stop()
        if self._cap is not None:
            self._cap.release()
