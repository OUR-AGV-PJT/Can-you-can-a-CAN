"""Jetson SayPark 브리지 단독 실행

    # 1) CAN 없이 확인: 정지 요청을 화면에 출력만 함
    python3 -m saypark_bridge --dry-run

    # 2) 주행 코드 없이 벤치 시험: 이 프로세스가 CanGateway를 직접 띄움 (PR #90의 agv_can 필요)
    PYTHONPATH=jetson/gateway_py:jetson/saypark python3 -m saypark_bridge --can can0

실차 주행에서는 단독 실행 대신, 주행 코드 안에서 같은 CanGateway로 SayParkBridge를 만듭니다(README 참고).
"""
import argparse
import logging
import sys
import time

from .bridge import SayParkBridge
from .mqtt_link import MqttLink


class PrintGateway(object):
    """CAN 없이 확인용: 정지 요청을 출력만 합니다."""

    class _State(object):
        @staticmethod
        def estop():
            return (False, 0)

    def __init__(self):
        self.state = self._State()
        self.stop_requested = False

    def request_stop(self, reason):
        self.stop_requested = True
        print("[CAN] STOP_REQUEST 1 (reason={})".format(reason))

    def release_stop(self):
        self.stop_requested = False
        print("[CAN] STOP_REQUEST 0")

    def stop(self):
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saypark_bridge", description="SayPark Pi 5 ↔ Jetson CAN 브리지")
    ap.add_argument("--broker", default="127.0.0.1", help="MQTT 브로커 주소 (Jetson의 mosquitto)")
    ap.add_argument("--port", type=int, default=1883)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="CAN 없이 정지 요청을 출력만")
    mode.add_argument("--can", metavar="CHANNEL", help="CanGateway를 직접 띄움 (벤치 시험, 예: can0 / vcan0)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.dry_run:
        gateway = PrintGateway()
    else:
        try:
            from agv_can import CanGateway
        except ImportError:
            print("agv_can을 찾을 수 없습니다. PYTHONPATH에 jetson/gateway_py를 넣으세요 (PR #90).")
            return 2
        gateway = CanGateway(channel=args.can).start()

    bridge = SayParkBridge(gateway, MqttLink("jetson", args.broker, args.port)).start()
    print("SayPark 브리지 시작 (브로커 {}:{}, Ctrl+C 종료)".format(args.broker, args.port))
    try:
        while True:
            time.sleep(1.0)
            body = bridge.status_body()
            print("상태 {} 목표 색 {} 칸 {} Pi연결 {} 비상정지 {} {} 덮어쓰기 {} {}".format(
                body["state"], body["goal_color"], body["goal_slot"], body["pi_link"], body["estop"],
                body["estop_cause"], bridge.drive_override, body["detail"]))
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()
        gateway.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
