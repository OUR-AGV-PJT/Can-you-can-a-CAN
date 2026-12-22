import json

import pytest

from saypark_pi import protocol
from saypark_pi.mqtt_link import LocalBus, LocalLink


def test_encode_decode_roundtrip():
    payload = protocol.encode(protocol.TOPIC_NAV_GOAL, protocol.goal_body("park", 3, ["red"], "3번"), "pi5", 7, now=1.0)
    msg = protocol.decode(protocol.TOPIC_NAV_GOAL, payload)
    assert msg["seq"] == 7 and msg["src"] == "pi5" and msg["slot"] == 3 and msg["text"] == "3번"


@pytest.mark.parametrize("body", [
    {"action": "park", "slot": None, "avoid": []},
    {"action": "park", "slot": 10, "avoid": []},
    {"action": "park", "slot": True, "avoid": []},
    {"action": "go", "slot": 2, "avoid": []},
    {"action": "avoid", "slot": None, "avoid": []},
    {"action": "avoid", "slot": None, "avoid": ["pink"]},
    {"action": "jump", "slot": None, "avoid": []},
    {"action": "park", "color": "pink", "slot": None, "avoid": []},
    {"action": "park", "color": "orange", "slot": 2, "avoid": []},       # 색과 번호 중 하나만
    {"action": "park", "color": "orange", "slot": None, "avoid": ["orange"]},
    {"action": "go", "color": "red", "slot": None, "avoid": []},
])
def test_bad_goals(body):
    with pytest.raises(protocol.ProtocolError):
        protocol.check_goal(body)


def test_color_goal_and_old_slot_goal():
    body = protocol.goal_body("park", color="orange", avoid=["red"], text="주황색 칸에 주차해")
    msg = protocol.decode(protocol.TOPIC_NAV_GOAL, protocol.encode(protocol.TOPIC_NAV_GOAL, body, "pi5", 1))
    assert msg["color"] == "orange" and msg["slot"] is None and msg["avoid"] == ["red"]
    # color 키가 없던 옛 메시지(칸 번호 목표)도 그대로 받음
    old = json.dumps({"v": 1, "seq": 1, "action": "park", "slot": 3, "avoid": []})
    assert protocol.decode(protocol.TOPIC_NAV_GOAL, old)["slot"] == 3


def test_five_colors_and_new_states():
    assert protocol.COLORS == ("red", "orange", "yellow", "green", "blue", "purple")
    for state in ("SEARCH", "FOUND", "REVERSING", "PARKED", "PARK_FAILED"):
        assert state in protocol.NAV_STATES
        protocol.decode(protocol.TOPIC_NAV_STATUS, json.dumps({"v": 1, "seq": 1, "state": state}))
    slot = protocol.slot_body(True, 5, "orange", -0.2, 0.9, 0.8)
    protocol.decode(protocol.TOPIC_SLOT_STATUS, protocol.encode(protocol.TOPIC_SLOT_STATUS, slot, "pi5", 1))
    st = protocol.nav_status_body("PARKED", goal_color="orange", detail="주차 완료")
    assert st["goal_color"] == "orange" and st["goal_slot"] is None


def test_decode_rejects_bad_payloads():
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(protocol.TOPIC_PI_STOP, b"not json")
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(protocol.TOPIC_PI_STOP, json.dumps({"v": 2, "seq": 1, "stop": True}))
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(protocol.TOPIC_PI_STOP, json.dumps({"v": 1, "seq": 1, "stop": "yes"}))
    with pytest.raises(protocol.ProtocolError):
        protocol.decode(protocol.TOPIC_SLOT_STATUS, json.dumps(
            {"v": 1, "seq": 1, "detected": True, "color": "red", "offset": 2.0, "near": 0.5, "confidence": 1}))


def test_seq_counter_per_topic_and_wraps():
    c = protocol.SeqCounter()
    assert [c.next("a"), c.next("a"), c.next("b")] == [0, 1, 0]
    c._seq["a"] = 0xFFFF
    assert c.next("a") == 0


def test_local_link_delivers_and_skips_bad_and_own():
    bus = LocalBus()
    pi, jet = LocalLink("pi5", bus).start(), LocalLink("jetson", bus).start()
    got = []
    jet.subscribe(protocol.TOPIC_PI_STOP, lambda m, t: got.append(m))
    pi.subscribe(protocol.TOPIC_PI_STOP, lambda m, t: got.append(("own", m)))
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True))
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(False))
    jet._deliver(protocol.TOPIC_PI_STOP, b"{}")
    assert [m["stop"] for m in got] == [True, False]
    assert [m["seq"] for m in got] == [0, 1]
    assert jet.rx_errors == 1


def test_handler_error_does_not_break_delivery():
    bus = LocalBus()
    pi, jet = LocalLink("pi5", bus), LocalLink("jetson", bus)
    got = []

    def bad(m, t):
        raise RuntimeError("boom")
    jet.subscribe(protocol.TOPIC_PI_STOP, bad)
    jet.subscribe(protocol.TOPIC_PI_STOP, lambda m, t: got.append(m))
    pi.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True))
    assert len(got) == 1
