import os
import sys
import time

import can
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
JETSON = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(JETSON, "gateway_py"))
sys.path.insert(0, os.path.join(JETSON, "logger"))

from agv_can import dbc  # noqa: E402


@pytest.fixture
def db():
    return dbc.load_db()


class FakeStm32(object):
    """virtual 버스에서 STM32 역할: 상태 프레임 송신, Jetson 프레임 수집"""

    def __init__(self, channel, db):
        self.db = db
        self.bus = can.Bus(channel=channel, interface="virtual")
        self.counters = {}

    def send(self, frame_id, **signals):
        sig = dbc.COUNTER_SIGNAL.get(frame_id)
        if sig and sig not in signals:
            signals[sig] = self.counters.get(frame_id, 0)
            self.counters[frame_id] = (signals[sig] + 1) & 0x0F
        data = self.db.encode_message(frame_id, signals)
        self.bus.send(can.Message(arbitration_id=frame_id, data=data, is_extended_id=False))

    def ecu(self, state=dbc.EcuState.NORMAL, dtc=0):
        self.send(dbc.ECU_STATUS, EcuState=state, ActiveDtcCount=dtc)

    def collect(self, seconds):
        """seconds 동안 받은 프레임 [(시각, id, 값)]"""
        out = []
        t_end = time.monotonic() + seconds
        while time.monotonic() < t_end:
            msg = self.bus.recv(0.01)
            if msg is not None:
                out.append((msg.timestamp, msg.arbitration_id,
                            self.db.decode_message(msg.arbitration_id, msg.data, decode_choices=False)))
        return out

    def drain(self):
        while self.bus.recv(0) is not None:
            pass

    def close(self):
        self.bus.shutdown()


@pytest.fixture
def channel(request):
    return "test_{}_{}".format(request.node.name, time.monotonic())


@pytest.fixture
def stm32(channel, db):
    fake = FakeStm32(channel, db)
    yield fake
    fake.close()
