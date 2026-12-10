"""jetbot.Robot 대신 쓰는 CAN 로봇 (기존 PJT08·게임패드 코드 연결용)

기존 코드는 `robot = Robot()` 뒤에 `robot.set_motors(left, right)`, `robot.stop()`만 부릅니다.
그 줄만 아래처럼 바꾸면 모터 명령이 I2C(PCA9685) 대신 CAN DRIVE_CMD로 STM32에 갑니다.

    from agv_can.robot import CanRobot
    robot = CanRobot(channel="can0")          # 하트비트 송신도 여기서 시작
    robot.set_motors(0.30, 0.20)              # jetbot 단위 (-1 ~ 1)
    robot.stop()
    robot.close()                             # 끝낼 때 (STOP 송신 후 하트비트 중단)

변환 (펌웨어 DriveCtrl: 왼쪽 = 출력 + 조향/2, 오른쪽 = 출력 - 조향/2)
    TargetSpeed = (left + right) / 2 × 100,  Steering = (left - right) × 100
    - jetbot 1.0 = PWM 최대, DBC 100% = PWM 최대로 같게 봅니다.
    - Steering은 ±100에서 잘리므로 제자리 회전은 바퀴당 ±50%까지입니다(PJT08 복귀 회전 0.25는 문제 없음).
    - 펌웨어가 바퀴 출력을 80%로 제한합니다(DRIVECTRL_OUTPUT_MAX_PCT).

주의
    - jetbot.Robot()을 같이 만들면 안 됩니다. Adafruit_MotorHAT 초기화가 PCA9685를 리셋해 STM32 출력과 부딪힙니다.
      CanRobot은 만들 때 같은 프로세스의 jetbot.Robot·Adafruit_MotorHAT을 막고(block_motor_hat),
      /dev/i2c-1을 열어 둔 다른 프로세스가 있으면 경고합니다(find_i2c_users).
    - stop()은 출력 0만 보내고 STOP 모드는 보내지 않습니다. STOP은 STM32 비상정지 해제 명령이라,
      장애물로 멈춘 뒤 기존 코드가 stop()을 부를 때 저절로 풀리지 않게 하려는 것입니다.
      비상정지를 풀 때는 release_estop()을 부릅니다.
"""
import logging
import os
import sys

from .dbc import DriveMode
from .gateway import CanGateway

log = logging.getLogger("agv_can.robot")

BLOCK_MESSAGE = ("STM32가 CAN으로 모터를 제어하는 중에는 jetbot.Robot()·Adafruit_MotorHAT을 만들 수 없습니다. "
                 "PCA9685가 리셋되어 STM32 출력과 부딪힙니다. agv_can.robot.CanRobot을 쓰세요.")


class MotorHatBlocked(RuntimeError):
    pass


def _blocked(*args, **kwargs):
    raise MotorHatBlocked(BLOCK_MESSAGE)


def block_motor_hat():
    """이 프로세스에 이미 불러온 jetbot.Robot·Adafruit_MotorHAT을 막음. 막은 이름 목록을 돌려줌

    기존 코드(노트북, 예전 스크립트)가 같은 프로세스에서 Robot()을 만들면 PCA9685 리셋 대신 바로 오류가 납니다.
    CanRobot을 만들 때 자동으로 부릅니다. 다른 프로세스는 find_i2c_users()로 확인합니다.
    """
    patched = []
    for mod_name, attr in (("jetbot", "Robot"), ("jetbot.robot", "Robot"),
                           ("jetbot.robot", "Adafruit_MotorHAT"), ("Adafruit_MotorHAT", "Adafruit_MotorHAT")):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, attr) and getattr(mod, attr) is not _blocked:
            setattr(mod, attr, _blocked)
            patched.append("{}.{}".format(mod_name, attr))
    return patched


def find_i2c_users(bus=1, proc_root="/proc"):
    """/dev/i2c-<bus>를 열고 있는 다른 프로세스 [(pid, 명령줄)] (이 컨테이너·호스트 안에서 보이는 것만)"""
    target = "/dev/i2c-{}".format(bus)
    users = []
    try:
        pids = [p for p in os.listdir(proc_root) if p.isdigit()]
    except OSError:
        return users
    me = str(os.getpid())
    for pid in pids:
        if pid == me:
            continue
        fd_dir = os.path.join(proc_root, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(os.path.join(fd_dir, fd)) == target:
                    break
            except OSError:
                continue
        else:
            continue
        try:
            with open(os.path.join(proc_root, pid, "cmdline"), "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except OSError:
            cmd = "?"
        users.append((int(pid), cmd))
    return users


class _MotorProxy(object):
    """jetbot Motor의 .value 흉내 (값을 쓰면 반대쪽 바퀴 값과 함께 DRIVE_CMD로 보냄)"""

    def __init__(self, robot, side):
        self._robot = robot
        self._side = side

    @property
    def value(self):
        return self._robot._left if self._side == "left" else self._robot._right

    @value.setter
    def value(self, v):
        if self._side == "left":
            self._robot.set_motors(v, self._robot._right)
        else:
            self._robot.set_motors(self._robot._left, v)


class CanRobot(object):
    def __init__(self, channel="can0", interface="socketcan", mode=DriveMode.LANE_KEEP,
                 gateway=None, cmd_timeout=0.4, block_jetbot=True, check_i2c=True, **gateway_kwargs):
        """cmd_timeout: 판단 로직이 이 시간(초) 동안 set_motors/stop을 안 부르면 출력 0.
        모델이 느려져 판단 주기가 길어지면 늘립니다(gw.tx_stats.cmd_gap_max로 실제 간격 확인).
        """
        if block_jetbot:
            patched = block_motor_hat()
            if patched:
                log.info("PCA9685 직접 제어 막음: %s", ", ".join(patched))
        if check_i2c:
            for pid, cmd in find_i2c_users(1):
                log.warning("다른 프로세스가 /dev/i2c-1을 쓰는 중 (pid %d: %s). STM32 I2C와 부딪힐 수 있음", pid, cmd)
        self.mode = mode
        self._own = gateway is None
        self.gw = gateway or CanGateway(channel=channel, interface=interface,
                                        cmd_timeout=cmd_timeout, **gateway_kwargs)
        if self._own:
            self.gw.start()
        self._left = 0.0
        self._right = 0.0
        # gamepad_drive.py처럼 robot.left_motor.value = 0.5 로 쓰는 코드용
        self.left_motor = _MotorProxy(self, "left")
        self.right_motor = _MotorProxy(self, "right")

    # ------------------------------------------------------------ jetbot.Robot과 같은 함수
    def set_motors(self, left_speed, right_speed):
        self._left, self._right = float(left_speed), float(right_speed)
        speed, steer = self.to_drive_cmd(self._left, self._right)
        self.gw.set_drive(speed, steer, self.mode)

    def forward(self, speed=1.0, duration=None):
        self.set_motors(speed, speed)

    def backward(self, speed=1.0):
        self.set_motors(-speed, -speed)

    def left(self, speed=1.0):
        self.set_motors(-speed, speed)

    def right(self, speed=1.0):
        self.set_motors(speed, -speed)

    def stop(self):
        self._left = self._right = 0.0
        self.gw.set_drive(0, 0, self.mode)

    # ------------------------------------------------------------ CAN 전용
    @staticmethod
    def to_drive_cmd(left, right):
        """jetbot (left, right) → (TargetSpeed %, Steering %)"""
        return (left + right) * 50.0, (left - right) * 100.0

    @property
    def state(self):
        return self.gw.state

    @property
    def blocked(self):
        """STM32가 비상정지 중이거나 응답이 없어 명령이 먹지 않는 상태"""
        return not self.gw.state.ready_to_drive()

    def release_estop(self):
        """원인이 해소됐을 때 STOP을 보내 비상정지를 풂 (다음 set_motors/stop 호출 전까지 유지)"""
        self.gw.stop_drive()

    def close(self):
        if self._own:
            self.gw.stop()
