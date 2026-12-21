"""STM32 수신 상태 표시 (#63)

송신하지 않고 듣기만 하므로 게이트웨이·로거와 함께 실행해도 됩니다.

    python3 -m agv_can.status                 # vcan0, 0.2초마다 화면 갱신
    python3 -m agv_can.status -c can0 --once  # 1초 듣고 한 번 출력
"""
import argparse
import sys
import time

from . import dbc
from .bus import open_bus
from .dbc import EcuState, EstopCause
from .state import VehicleState
from .textio import utf8_stdio


def _fmt_age(age):
    return "   -   " if age is None else "{:5.0f}ms".format(age * 1000)


def render(state, now=None):
    """상태 표 문자열"""
    now = now if now is not None else time.monotonic()
    lines = []
    ecu = state.ecu_state(now)
    alive = ecu is not None
    lines.append("STM32 : {}".format(
        "응답 없음 (ECU_STATUS 끊김)" if not alive else dbc.value_name(EcuState, ecu)))

    active, cause = state.estop(now)
    lines.append("비상정지: {}".format(
        "활성 - 원인 {}".format(dbc.value_name(EstopCause, cause)) if active else "아님"))

    motor = state.motor(now)
    lines.append("모터  : {}".format("-" if motor is None else "왼쪽 {:4d}%  오른쪽 {:4d}%".format(*motor)))

    att = state.attitude(now)
    dist = state.front_distance_mm(now)
    sensor_seen = att is not None
    if not sensor_seen:
        lines.append("센서  : -")
    else:
        lines.append("센서  : 전방 {}  롤 {:6.1f}°  피치 {:6.1f}°".format(
            "측정 실패" if dist is None else "{:4d}mm".format(dist), att[0], att[1]))

    dtc = state.dtc_count(now)
    lines.append("고장코드: {}".format("-" if dtc is None else "{}개 활성".format(dtc)))

    lines.append("")
    lines.append("{:<14} {:>7} {:>8} {:>6} {:>6} {}".format("메시지", "수신", "나이", "손실", "반복", "상태"))
    for name, s in sorted(state.stats().items(), key=lambda kv: kv[0]):
        flag = "정상" if s["fresh"] else ("없음" if s["count"] == 0 else "끊김")
        lines.append("{:<14} {:>7} {:>8} {:>6} {:>6} {}".format(
            name, s["count"], _fmt_age(s["age"]), s["lost"], s["repeat"], flag))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="STM32 수신 상태 표시 (송신 안 함)")
    ap.add_argument("-c", "--channel", default="vcan0")
    ap.add_argument("-i", "--interface", default="socketcan")
    ap.add_argument("--refresh", type=float, default=0.2, help="화면 갱신 간격(초)")
    ap.add_argument("--once", action="store_true", help="1초 동안 듣고 한 번만 출력")
    args = ap.parse_args(argv)
    utf8_stdio()

    db = dbc.load_db()
    state = VehicleState(db)
    bus = open_bus(args.channel, args.interface, rx_ids=dbc.RX_IDS)
    next_draw = time.monotonic() + (1.0 if args.once else 0.0)
    try:
        while True:
            msg = bus.recv(0.02)
            if msg is not None and not msg.is_error_frame:
                state.feed(msg.arbitration_id, msg.data)
            now = time.monotonic()
            if now >= next_draw:
                if args.once:
                    print(render(state, now))
                    return 0
                sys.stdout.write("\x1b[H\x1b[2J")      # 화면 지우기
                sys.stdout.write("[{}] {}\n\n".format(args.channel, time.strftime("%H:%M:%S")))
                sys.stdout.write(render(state, now) + "\n")
                sys.stdout.flush()
                next_draw = now + args.refresh
    except KeyboardInterrupt:
        return 0
    finally:
        bus.shutdown()


if __name__ == "__main__":
    sys.exit(main())
