import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from saypark_pi.vision import SlotDetector  # noqa: E402

BGR = {"red": (40, 40, 220), "orange": (0, 140, 255), "yellow": (40, 220, 230), "green": (60, 180, 60),
       "blue": (220, 80, 30)}


def floor(w=640, h=480):
    img = np.full((h, w, 3), 120, np.uint8)     # 회색 바닥
    cv2.line(img, (w // 2, 0), (w // 2, h), (20, 20, 20), 12)   # 검은 선
    return img


def patch(img, color, x0, y0, x1, y1):
    cv2.rectangle(img, (x0, y0), (x1, y1), BGR[color], -1)
    return img


@pytest.mark.parametrize("color, slot", [("red", 1), ("blue", 2), ("green", 3), ("yellow", 4), ("orange", 5)])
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


def hsv_h(bgr):
    return int(cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2HSV)[0, 0, 0])


@pytest.mark.parametrize("color, bgr", [
    ("red", (40, 40, 220)), ("red", (30, 20, 200)), ("red", (60, 30, 230)),            # 진한 빨강·자줏빛 빨강
    ("orange", (0, 140, 255)), ("orange", (30, 120, 255)), ("orange", (40, 160, 240)), ("orange", (0, 100, 230)),
    ("yellow", (40, 220, 230)), ("yellow", (0, 200, 255)), ("yellow", (60, 230, 220)),
    ("green", (60, 180, 60)), ("blue", (220, 80, 30)),
])
def test_five_colors_distinguished(color, bgr):
    """빨강·주황·노랑이 서로 섞이지 않음 (색상 H가 붙어 있는 세 색)"""
    img = floor()
    cv2.rectangle(img, (240, 300), (400, 420), bgr, -1)
    obs = SlotDetector().detect(img)
    assert obs.detected and obs.color == color, "BGR {} (H={}) → {}".format(bgr, hsv_h(bgr), obs.color)


def test_default_hue_ranges_do_not_overlap():
    from saypark_pi.vision import DEFAULT_HSV
    spans = sorted((low[0], high[0], color) for color, ranges in DEFAULT_HSV.items() for low, high in ranges)
    for (l1, h1, c1), (l2, h2, c2) in zip(spans, spans[1:]):
        assert h1 < l2, "{}({}~{})와 {}({}~{}) H 범위가 겹침".format(c1, l1, h1, c2, l2, h2)


def test_each_color_only_its_own_mask():
    det = SlotDetector()
    for color, bgr in BGR.items():
        hsv = cv2.cvtColor(np.uint8([[bgr] * 4] * 4), cv2.COLOR_BGR2HSV)
        hits = [c for c in det.hsv_ranges if det.mask(hsv, c).any()]
        assert hits == [color], (color, hits)


def test_prefer_goal_color_over_larger_other_color():
    img = patch(floor(), "blue", 0, 200, 300, 470)          # 큰 파랑
    img = patch(img, "orange", 400, 300, 500, 400)          # 작은 주황
    det = SlotDetector()
    assert det.detect(img).color == "blue"
    obs = det.detect(img, prefer="orange")
    assert obs.color == "orange" and obs.slot == 5
    assert det.detect(patch(floor(), "blue", 240, 300, 400, 420), prefer="orange").color == "blue"


# ---------------------------------------------------------------- AI 모델 칸 인식
def classes(*boxes):
    from saypark_pi import slotnet
    out = np.zeros((480, 640), np.uint8)
    for color, x0, y0, x1, y1 in boxes:
        out[y0:y1, x0:x1] = slotnet.CLASSES.index(color)
    return out


def model_detector(*boxes, **kw):
    from saypark_pi.vision import ModelSlotDetector
    return ModelSlotDetector(net=lambda frame: classes(*boxes), **kw)


@pytest.mark.parametrize("color, slot", [("red", 1), ("blue", 2), ("green", 3), ("yellow", 4), ("orange", 5),
                                         ("purple", 6)])
def test_model_each_color_maps_to_slot(color, slot):
    obs = model_detector((color, 240, 300, 400, 420)).detect(floor())
    assert obs.detected and obs.color == color and obs.slot == slot
    assert abs(obs.offset) < 0.01 and obs.near == pytest.approx(420 / 480) and obs.confidence > 0.7


def test_model_prefers_goal_color_and_drops_small_blobs():
    det = model_detector(("green", 0, 200, 300, 480), ("purple", 420, 300, 520, 400))
    assert det.detect(floor()).color == "green"
    assert det.detect(floor(), prefer="purple").color == "purple"
    assert not model_detector(("red", 10, 10, 30, 30)).detect(floor()).detected


def test_model_file_loads_and_matches_color_list():
    from saypark_pi import protocol, slotnet
    from saypark_pi.vision import DEFAULT_SLOT_COLORS
    assert slotnet.CLASSES == ("background",) + protocol.COLORS
    assert set(DEFAULT_SLOT_COLORS.values()) == set(protocol.COLORS)
    out = slotnet.SlotNet()(floor())
    assert out.shape == (480, 640) and out.max() < len(slotnet.CLASSES)
