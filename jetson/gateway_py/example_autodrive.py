#!/usr/bin/env python3
"""기존 JETANK 인식 코드와 게이트웨이를 잇는 예시 (#60, #61, #62)

`detect_line()`, `detect_stop_sign()` 두 곳만 기존 인식 코드로 바꾸면 됩니다.
녹화 영상으로 시험할 때(#62)는 --video 에 파일 경로를 주고 vcan0에서 DRIVE_CMD 변화를 확인합니다.

    python3 jetson/gateway_py/example_autodrive.py --video run.mp4            # 녹화 영상 + vcan0
    python3 jetson/gateway_py/example_autodrive.py --camera 0 -c can0         # 실제 카메라 + 실물 버스
    (다른 창에서) python3 -m agv_can.status   또는   candump vcan0 | python3 -m cantools decode can/control.dbc
"""
import argparse
import logging
import sys
import time

from agv_can import AutoDriver, CanGateway, LineFollowPolicy, Perception, StopSignHandler, offset_from_pixel


def detect_line(frame):
    """선 중심 x 픽셀을 돌려줌, 못 찾으면 None  ← 기존 선 인식 코드로 교체"""
    import cv2
    h, w = frame.shape[:2]
    roi = frame[int(h * 0.6):, :]                                   # 화면 아래쪽만
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 60, 255, cv2.THRESH_BINARY_INV)  # 어두운 선
    m = cv2.moments(mask)
    if m["m00"] < 500 * 255:
        return None
    return m["m10"] / m["m00"]


def detect_stop_sign(frame):
    """정지 표지판이 보이면 True  ← 기존 물체 인식 코드로 교체"""
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--channel", default="vcan0")
    ap.add_argument("--video", default=None, help="녹화 영상 파일")
    ap.add_argument("--camera", type=int, default=None, help="카메라 번호")
    ap.add_argument("--speed", type=int, default=35, help="기본 출력 %%")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")

    import cv2
    cap = cv2.VideoCapture(args.video if args.video else (args.camera or 0))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    gw = CanGateway(channel=args.channel)
    driver = AutoDriver(gw, LineFollowPolicy(base_speed=args.speed), StopSignHandler(gw))
    gw.start()
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            cx = detect_line(frame)
            p = Perception(line_found=cx is not None,
                           line_offset=offset_from_pixel(cx, frame.shape[1]) if cx is not None else 0.0,
                           stop_sign=detect_stop_sign(frame))
            speed, steer, mode = driver.step(p)
            print("선 {:>6}  → 출력 {:4d}% 조향 {:4d}% 모드 {}  | 모터 {}  비상정지 {}".format(
                "없음" if cx is None else "{:+.2f}".format(p.line_offset), speed, steer, mode,
                gw.state.motor(), gw.state.estop()))
            if args.video:
                time.sleep(1.0 / fps)                                # 녹화 영상은 원래 속도로
    except KeyboardInterrupt:
        pass
    finally:
        gw.stop()
        cap.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
