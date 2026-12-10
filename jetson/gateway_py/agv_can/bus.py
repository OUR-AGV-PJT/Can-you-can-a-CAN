"""python-can 버스 열기 (Jetson의 python-can 3.3과 PC의 4.x 모두 지원)"""
import can

DEFAULT_CHANNEL = "vcan0"
DEFAULT_INTERFACE = "socketcan"


def open_bus(channel=DEFAULT_CHANNEL, interface=DEFAULT_INTERFACE, rx_ids=None, **kwargs):
    """CAN 버스를 열고, rx_ids가 있으면 그 ID만 받도록 커널 필터를 겁니다.

    - SIL: channel='vcan0', 실물: channel='can0' (README 3.2, #41)
    - 시험: interface='virtual' (같은 channel 이름끼리 서로 보임)
    """
    try:
        bus = can.Bus(channel=channel, interface=interface, **kwargs)
    except TypeError:
        # 아주 오래된 python-can은 bustype 인자만 받음
        bus = can.Bus(channel=channel, bustype=interface, **kwargs)
    if rx_ids:
        bus.set_filters([{"can_id": fid, "can_mask": 0x7FF, "extended": False} for fid in rx_ids])
    return bus


def make_message(frame_id, data):
    """11비트 표준 ID 데이터 프레임"""
    return can.Message(arbitration_id=frame_id, data=bytes(data), is_extended_id=False)
