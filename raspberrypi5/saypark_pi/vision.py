"""Pi 카메라 색 칸 인식 (docs/SAYPARK.md 4장, WBS #118·#122)

바닥의 색 칸(빨강·파랑·초록·노랑)을 OpenCV HSV 색 분할로 찾고, 가장 큰 칸 하나를 SLOT_STATUS로 보냅니다.

칸 번호
  칸 규격(#104)이 정해지기 전까지는 "칸마다 색이 하나"라고 가정하고, 설정의 slot_colors로
  색 → 칸 번호를 정합니다(예: 1=red, 2=blue, 3=green, 4=yellow). 번호 표식을 쓰기로 하면
  SlotDetector.slot_for()만 바꾸면 됩니다.

HSV 기준값은 조명 3종 × 거리 3단계 촬영(#113) 뒤 config.json의 hsv_ranges로 조정합니다.
"""
import logging

log = logging.getLogger("saypark.vision")

try:
    import cv2
    import numpy as np
except ImportError:                     # pragma: no cover - PC 시험 환경에 따라
    cv2 = None
    np = None

# OpenCV HSV: H 0~179, S·V 0~255. 빨강은 색상환 양 끝이라 범위가 둘입니다.
DEFAULT_HSV = {
    "red": [[[0, 120, 80], [8, 255, 255]], [[170, 120, 80], [179, 255, 255]]],
    "yellow": [[[20, 120, 100], [34, 255, 255]]],
    "green": [[[40, 80, 60], [85, 255, 255]]],
    "blue": [[[95, 120, 60], [128, 255, 255]]],
}
DEFAULT_SLOT_COLORS = {"1": "red", "2": "blue", "3": "green", "4": "yellow"}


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

    def detect(self, frame):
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
                if best is None or area > best[0]:
                    best = (area, color, cv2.boundingRect(cnt))
        if best is None:
            return SlotObservation(False)
        area, color, (x, y, bw, bh) = best
        cx = x + bw / 2.0
        bottom = top + y + bh
        offset = max(-1.0, min(1.0, (cx - w / 2.0) / (w / 2.0)))
        near = max(0.0, min(1.0, bottom / float(h)))
        confidence = max(0.0, min(1.0, area / (self.full_area_ratio * w * h)))
        return SlotObservation(True, self.slot_for(color), color, offset, near, confidence,
                               (x, top + y, bw, bh))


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

    def __init__(self, source="picamera2", width=640, height=480):
        self.source = source
        self.width = width
        self.height = height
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
