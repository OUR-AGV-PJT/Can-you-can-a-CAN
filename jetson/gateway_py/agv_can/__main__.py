"""게이트웨이 명령줄 실행 (수동 시험용)

    python3 -m agv_can drive --speed 30 --steer 0 --mode LANE_KEEP     # Ctrl+C까지 주행 명령 유지
    python3 -m agv_can drive --speed 0 --mode STOP --duration 1         # 해제 명령(STOP) 1초
    python3 -m agv_can drive --speed 30 --stop-after 2 --release-after 5  # 2초 뒤 정지 요청, 5초 뒤 해제
    python3 -m agv_can status                                            # 수신 상태 표시 (= agv_can.status)

공통 옵션: -c/--channel (기본 vcan0, 실물은 can0), -i/--interface (기본 socketcan)
"""
import argparse
import logging
import sys
import time

from . import dbc, status
from .dbc import DriveMode, StopReason
from .gateway import CanGateway
from .textio import utf8_stdio


def cmd_drive(args):
    gw = CanGateway(channel=args.channel, interface=args.interface, cmd_timeout=None)
    mode = dbc.parse_value(DriveMode, args.mode)
    gw.set_drive(args.speed, args.steer, mode)
    gw.start()
    t0 = time.monotonic()
    stop_sent = released = False
    next_print = t0
    try:
        while args.duration is None or time.monotonic() - t0 < args.duration:
            el = time.monotonic() - t0
            if args.stop_after is not None and not stop_sent and el >= args.stop_after:
                gw.request_stop(dbc.parse_value(StopReason, args.reason))
                stop_sent = True
            if args.release_after is not None and stop_sent and not released and el >= args.release_after:
                gw.release_stop()
                gw.stop_drive()             # 원인 해소 후 STOP = 비상정지 해제
                time.sleep(0.1)
                gw.set_drive(args.speed, args.steer, mode)
                released = True
            if time.monotonic() >= next_print:
                print("[{:5.1f}s] {}".format(el, " | ".join(status.render(gw.state).splitlines()[:3])))
                next_print += 1.0
            time.sleep(0.02)
    except KeyboardInterrupt:
        pass
    finally:
        gw.stop()
    print(status.render(gw.state))
    print("송신 통계:", gw.tx_stats.as_dict())
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="agv_can", description="Jetson CAN 게이트웨이 수동 시험")
    sub = ap.add_subparsers(dest="cmd")

    d = sub.add_parser("drive", help="하트비트와 고정 주행 명령 송신")
    d.add_argument("-c", "--channel", default="vcan0")
    d.add_argument("-i", "--interface", default="socketcan")
    d.add_argument("--speed", type=int, default=0, help="목표 출력 %% (-100~100, +전진)")
    d.add_argument("--steer", type=int, default=0, help="조향량 %% (-100~100, +오른쪽)")
    d.add_argument("--mode", default="LANE_KEEP", help="STOP/MANUAL/LANE_KEEP/FOLLOW 또는 숫자")
    d.add_argument("--duration", type=float, default=None, help="초 (없으면 Ctrl+C까지)")
    d.add_argument("--stop-after", type=float, default=None, help="이 시각(초)에 STOP_REQUEST 송신")
    d.add_argument("--release-after", type=float, default=None, help="이 시각(초)에 요청 해제 + STOP으로 비상정지 해제")
    d.add_argument("--reason", default="OPERATOR", help="정지 요청 사유")

    sub.add_parser("status", help="수신 상태 표시 (python3 -m agv_can.status 와 같음)", add_help=False)

    utf8_stdio()
    args, rest = ap.parse_known_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.cmd == "drive":
        return cmd_drive(args)
    if args.cmd == "status":
        return status.main(rest)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
