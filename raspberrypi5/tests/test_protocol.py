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
    {"action": "avoid", "slot": None, "avoid": ["purple"]},
    {"action": "jump", "slot": None, "avoid": []},
])
def test_bad_goals(body):
    with pytest.raises(protocol.ProtocolError):
        protocol.check_goal(body)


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
