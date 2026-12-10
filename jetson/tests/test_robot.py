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
