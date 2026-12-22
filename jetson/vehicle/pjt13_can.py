# -*- coding: utf-8 -*-
"""PJT13 제어기의 모터 출력을 CAN(STM32)으로 보내는 연결 코드. PJT13 원본은 수정하지 않음."""
import fcntl, os, socket, struct, threading, time
from agv13.controller import AgvController
from agv13.hardware import JetankHardware


def pca_kill():
    """STM32가 모터 드라이버와 끊겼을 때 Jetson이 직접 모든 PWM을 끔."""
    for _ in range(20):
        try:
            fd = os.open('/dev/i2c-1', os.O_RDWR)
            try:
                fcntl.ioctl(fd, 0x0703, 0x60)
                os.write(fd, bytes([0xFD, 0x10]))
            finally:
                os.close(fd)
            return True
        except OSError:
            time.sleep(0.005)
    return False


class CanHardware(object):
    name = 'JETANK+CAN'

    def __init__(self, cfg):
        from jetbot import Camera
        self.cfg = cfg
        JetankHardware._set_tilt(cfg['camera_angle'])
        self.camera = Camera.instance(width=cfg['camera_width'], height=cfg['camera_height'])
        self._callback = None
        self.target = (0, 0)
        self.enabled = False
        self.fault = None
        self.dist = None
        self.angle = None
        self.estop = (0, 0)
        self.applied = (0, 0)
        self.trace = []
        self._bad = None
        self._quit = threading.Event()
        self.sock = socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        self.sock.bind(('can0',))
        self.sock.settimeout(0.005)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def start_camera(self, callback):
        self._callback = lambda change: callback(change['new'])
        self.camera.observe(self._callback, names='value')

    def stop_camera(self):
        if self._callback is not None:
            self.camera.unobserve(self._callback, names='value')
            self._callback = None
        self.camera.stop()

    def set_motors(self, left, right):
        self.target = (int(round(left * 100)), int(round(right * 100)))

    def stop(self):
        self.target = (0, 0)

    def trip(self, why):
        if self.fault is None:
            self.fault = why
        self.enabled = False

    def _loop(self):
        n, nxt = 0, 0.0
        while not self._quit.is_set():
            now = time.monotonic()
            l, r = self.target if self.enabled else (0, 0)
            if now >= nxt:
                nxt = now + 0.04
                mode = 2 if (l or r) else 0
                try:
                    self.sock.send(struct.pack('=IB3x8s', 0x080, 1, bytes([n | 0x10]) + bytes(7)))
                    self.sock.send(struct.pack('=IB3x8s', 0x100, 4, struct.pack('bbBB', (l + r) // 2, l - r, mode | n << 4, 0) + bytes(4)))
                except OSError as e:
                    self.trip('CAN 송신 오류 %s' % e)
                n = (n + 1) & 15
            try:
                f = self.sock.recv(16)
            except socket.timeout:
                continue
            i = struct.unpack('=I', f[:4])[0]
            if i == 0x220:
                self.dist, a, b = struct.unpack('<Hhh', f[8:14])
                self.angle = (a / 10.0, b / 10.0)
            elif i == 0x010:
                self.estop = (f[8] & 1, f[8] >> 1 & 7)
                if self.enabled and self.estop[0]:
                    self.trip('STM32 비상정지 원인 %d' % self.estop[1])
            elif i == 0x200:
                self.applied = struct.unpack('bb', f[8:10])
                self.trace.append((round(now, 2), l, r) + self.applied + (self.dist,))
                if self.enabled and (l or r) and self.applied == (0, 0):
                    self._bad = self._bad or now
                    if now - self._bad > 0.3:
                        self.trip('STM32가 명령을 적용하지 않음')
                        pca_kill()
                else:
                    self._bad = None

    def shutdown(self):
        self.enabled = False
        time.sleep(0.4)
        self._quit.set()
        self.thread.join(1.0)
        self.sock.close()


class CanAgv(AgvController):
    def _make_hardware(self, hardware):
        return CanHardware(self.cfg)
