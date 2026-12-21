"""하드웨어 접근 계층.

- JetankHardware: 실제 AGV (jetbot.Robot, jetbot.Camera, SCSCtrl 카메라 서보)
- MockHardware: PC 검증용. 가상 테이프가 좌우로 움직이는 영상을 만들고 모터 명령을 기록합니다.
두 클래스는 같은 메서드를 가지므로 컨트롤러 코드는 하드웨어 종류를 몰라도 됩니다.
"""
import math
import threading
import time

import numpy as np


class JetankHardware(object):
    name = "JETANK"

    def __init__(self, cfg):
        from jetbot import Camera, Robot  # Jetson에서만 import 됩니다.

        self.cfg = cfg
        self.robot = Robot()
        self.robot.stop()
        self._set_tilt(cfg["camera_angle"])
        self.camera = Camera.instance(width=cfg["camera_width"], height=cfg["camera_height"])
        self._callback = None

    @staticmethod
    def _set_tilt(angle):
        try:
            from SCSCtrl import TTLServo
            TTLServo.servoAngleCtrl(5, angle, 1, 100)
        except Exception as error:  # 서보 라이브러리가 없어도 주행 기능은 동작해야 합니다.
            print("카메라 각도 설정 실패:", error)

    def start_camera(self, callback):
        self._callback = lambda change: callback(change["new"])
        self.camera.observe(self._callback, names="value")

    def stop_camera(self):
        if self._callback is not None:
            self.camera.unobserve(self._callback, names="value")
            self._callback = None
        self.camera.stop()

    def set_motors(self, left, right):
        self.robot.set_motors(left, right)

    def stop(self):
        self.robot.stop()


class MockHardware(object):
    """PC 검증용 가상 AGV. fps 주기로 224x224 BGR 영상을 콜백으로 보냅니다."""

    name = "MOCK"

    def __init__(self, cfg, fps=20, tape_speed=0.5):
        self.cfg = cfg
        self.fps = fps
        self.tape_speed = tape_speed
        self.motor_log = []
        self.paused = threading.Event()      # set 되면 영상이 멈춥니다 (프레임 끊김 시험용).
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self.current = (0.0, 0.0)

    def frame(self, t):
        w, h = self.cfg["camera_width"], self.cfg["camera_height"]
        img = np.full((h, w, 3), 190, dtype=np.uint8)          # 밝은 바닥
        center = int(w / 2 + math.sin(t * self.tape_speed) * w * 0.25)
        img[:, max(0, center - 10):center + 10] = 30            # 어두운 테이프 (폭 20px)
        return img

    def start_camera(self, callback):
        def run():
            start = time.monotonic()
            while not self._stop.wait(1.0 / self.fps):
                if not self.paused.is_set():
                    callback(self.frame(time.monotonic() - start))
        self._stop.clear()
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop_camera(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(1.0)

    def set_motors(self, left, right):
        with self._lock:
            self.current = (left, right)
            self.motor_log.append((time.monotonic(), left, right))

    def stop(self):
        self.set_motors(0.0, 0.0)
