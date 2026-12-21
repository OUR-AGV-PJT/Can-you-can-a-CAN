import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from saypark_pi.vision import SlotDetector  # noqa: E402

BGR = {"red": (40, 40, 220), "blue": (220, 80, 30), "green": (60, 180, 60), "yellow": (40, 220, 230)}


def floor(w=640, h=480):
    img = np.full((h, w, 3), 120, np.uint8)     # 회색 바닥
    cv2.line(img, (w // 2, 0), (w // 2, h), (20, 20, 20), 12)   # 검은 선
    return img


def patch(img, color, x0, y0, x1, y1):
    cv2.rectangle(img, (x0, y0), (x1, y1), BGR[color], -1)
    return img


@pytest.mark.parametrize("color, slot", [("red", 1), ("blue", 2), ("green", 3), ("yellow", 4)])
def test_each_color_maps_to_slot(color, slot):
    obs = SlotDetector().detect(patch(floor(), color, 240, 300, 400, 420))
    assert obs.detected and obs.color == color and obs.slot == slot
    assert abs(obs.offset) < 0.05
    assert obs.near == pytest.approx(421 / 480, abs=0.02)
    assert obs.confidence > 0.5


def test_offset_and_largest_wins():
    img = patch(floor(), "red", 20, 100, 80, 160)          # 작은 빨강 (왼쪽 위)
    img = patch(img, "green", 480, 250, 640, 470)          # 큰 초록 (오른쪽 아래)
    obs = SlotDetector().detect(img)
    assert obs.color == "green" and obs.offset > 0.5 and obs.near > 0.95


def test_nothing_on_plain_floor_and_tiny_noise():
    det = SlotDetector()
    assert not det.detect(floor()).detected
    assert not det.detect(patch(floor(), "blue", 100, 100, 110, 110)).detected


def test_roi_top_ignores_far_area():
    img = patch(floor(), "yellow", 200, 10, 440, 100)
    assert SlotDetector().detect(img).detected
    assert not SlotDetector(roi_top=0.3).detect(img).detected


def test_custom_slot_colors_and_body():
    obs = SlotDetector(slot_colors={"7": "blue"}).detect(patch(floor(), "blue", 240, 300, 400, 420))
    body = obs.body()
    assert body["slot"] == 7 and body["color"] == "blue" and body["detected"] is True
