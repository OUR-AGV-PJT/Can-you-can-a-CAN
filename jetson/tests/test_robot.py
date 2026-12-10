"""jetbot.Robot 호환 CanRobot 시험"""
import pytest

from agv_can.dbc import DriveMode
from agv_can.robot import CanRobot


class FakeGw(object):
    def __init__(self):
        self.cmds = []
        self.state = None

    def set_drive(self, speed, steer, mode):
        self.cmds.append((round(speed, 3), round(steer, 3), mode))

    def stop_drive(self):
        self.cmds.append((0, 0, DriveMode.STOP))


@pytest.fixture
def robot():
    return CanRobot(gateway=FakeGw())


def test_set_motors_maps_to_speed_and_steer(robot):
    robot.set_motors(0.30, 0.20)                 # PJT08 오른쪽으로 약간
    robot.set_motors(0.25, -0.25)                # PJT08 복귀 회전
    robot.forward(0.5)
    assert robot.gw.cmds == [(25.0, 10.0, DriveMode.LANE_KEEP), (0.0, 50.0, DriveMode.LANE_KEEP),
                             (50.0, 0.0, DriveMode.LANE_KEEP)]


def test_firmware_mixing_reproduces_wheels(robot):
    # 펌웨어: 왼쪽 = 출력 + 조향/2, 오른쪽 = 출력 - 조향/2
    for left, right in ((0.3, 0.2), (0.25, -0.25), (0.0, 0.45), (-0.3, -0.3)):
        speed, steer = CanRobot.to_drive_cmd(left, right)
        assert speed + steer / 2 == pytest.approx(left * 100)
        assert speed - steer / 2 == pytest.approx(right * 100)


def test_stop_keeps_mode_and_release_sends_stop(robot):
    robot.stop()
    robot.release_estop()
    assert robot.gw.cmds == [(0, 0, DriveMode.LANE_KEEP), (0, 0, DriveMode.STOP)]


def test_motor_value_proxy(robot):
    robot.left_motor.value = 0.4
    robot.right_motor.value = 0.2
    assert robot.gw.cmds[-1] == (30.0, 20.0, DriveMode.LANE_KEEP)
    assert (robot.left_motor.value, robot.right_motor.value) == (0.4, 0.2)
    robot.left(0.3)
    assert robot.gw.cmds[-1] == (0.0, -60.0, DriveMode.LANE_KEEP)


# ------------------------------------------------------------------ PCA9685 직접 제어 막기
import os  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402

from agv_can import robot as robot_mod  # noqa: E402


def test_block_motor_hat_in_same_process(monkeypatch):
    jb = types.ModuleType("jetbot")
    jb_robot = types.ModuleType("jetbot.robot")
    hat = types.ModuleType("Adafruit_MotorHAT")
    jb.Robot = jb_robot.Robot = object
    jb_robot.Adafruit_MotorHAT = hat.Adafruit_MotorHAT = object
    for name, mod in (("jetbot", jb), ("jetbot.robot", jb_robot), ("Adafruit_MotorHAT", hat)):
        monkeypatch.setitem(sys.modules, name, mod)

    CanRobot(gateway=FakeGw())                       # 만들 때 자동으로 막음
    with pytest.raises(robot_mod.MotorHatBlocked):
        sys.modules["jetbot"].Robot()                # from jetbot import Robot; Robot() 와 같음
    with pytest.raises(robot_mod.MotorHatBlocked):
        sys.modules["Adafruit_MotorHAT"].Adafruit_MotorHAT(i2c_bus=1)
    assert robot_mod.block_motor_hat() == []         # 두 번째는 이미 막혀 있음


def test_find_i2c_users(tmp_path):
    for pid, target, cmd in (("100", "/dev/i2c-1", b"python3\0stats.py"), ("200", "/dev/null", b"bash")):
        fd = tmp_path / pid / "fd"
        fd.mkdir(parents=True)
        os.symlink(target, str(fd / "3"))
        (tmp_path / pid / "cmdline").write_bytes(cmd)
    assert robot_mod.find_i2c_users(1, proc_root=str(tmp_path)) == [(100, "python3 stats.py")]
