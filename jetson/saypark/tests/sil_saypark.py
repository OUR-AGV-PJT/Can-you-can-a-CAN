#!/usr/bin/env python3
"""SayPark SIL 시험: Pi 5 노드 → Jetson 브리지 → 실제 CAN 게이트웨이 → STM32 펌웨어(ecu_sim) (#123)

jetson/tests/sil_gateway.py가 게이트웨이와 펌웨어만 붙였다면, 여기서는 그 위에 SayPark를 얹습니다.

    Pi 5 SayParkNode ──LocalBus(MQTT 대신)──▶ SayParkBridge ──▶ CanGateway(agv_can) ──vcan0──▶ ecu_sim
       (음성 문장·칸 인식·하트비트)              (Navigator)        request_stop/release_stop     (SafetyMgr)

  - 게이트웨이(jetson/gateway_py/agv_can)는 고치지 않고 브리지는 request_stop(reason)·release_stop()·state.estop()만 씁니다.
  - 주행은 sil_gateway.py와 같이 AutoDriver(20Hz, 선 가운데)를 돌립니다. 펌웨어는 주행 중(DRIVE)일 때만
    STOP_REQUEST로 비상정지(ESTOP)에 들어가므로 주행 루프가 있어야 합니다.
  - 후진 주차 연결 (이 하네스의 DecisionLoop = 실차 주행 루프에 넣을 연결의 시험용 예시):
      매 주기 bridge.poll_drive_override()를 읽어
        None            → 평소대로 AutoDriver.step() (speed_scale을 base_speed에 곱함)
        (speed, steer)  → 비상정지가 아니고 ECU가 주행 가능하면 CanGateway.set_drive(speed, steer, LANE_KEEP)로
                          그대로 송신(후진 -20%). 비상정지 중이면 AutoDriver.step()에 맡겨 STOP_REQUEST 해제 처리
    실제 주행 루프(AutoDriver, jiminw00 코드)에는 이 연결이 없습니다. 담당자 협의 필요(README 2장).
  - Wi-Fi(MQTT) 지연은 들어가지 않습니다. 같은 프로세스 안의 LocalBus로 바로 전달합니다.

시나리오 (Pi 카메라는 차량 뒤에 달려 뒤쪽 바닥을 봄)
  P1 주황 칸 후진 주차 : "주황색 칸에 주차해" → SEARCH(다른 색 무시) → 뒤 카메라 주황 칸 → FOUND
                        → STOP_REQUEST 1 → ESTOP → 1초 대기 → STOP_REQUEST 0 → DRIVE_CMD -20%(음수) → 모터 후진
                        → 잠깐 놓침(완료 아님) → 칸이 안 보이고 0.3초 → PARKED → STOP_REQUEST 1 → "다시 출발" → 재출발
  P2 Pi 하트비트 단절 : 전진 탐색 중 PI_HEARTBEAT만 끊음 → 약 500ms 뒤 PI_LOST, 정지 요청 없음, 주행 유지
  P3 Pi 음성 정지     : "멈춰" → PI_STOP true → STM32 ESTOP까지 지연 측정 → PI_STOP false → 해제 (반복)
  P4 후진 중 보호 장치 : 후진 중 SLOT_STATUS만 끊김 → 즉시 정지(PARK_FAILED), 후진 중 PI_HEARTBEAT 끊김 → 즉시 정지

준비 (실제 펌웨어, Linux)
  vcan0     : sudo modprobe vcan && sudo ip link add dev vcan0 type vcan && sudo ip link set up vcan0
  ecu_sim   : cd firmware && cmake --preset sil && cmake --build --preset sil
  실행      : python3 jetson/saypark/tests/sil_saypark.py [--out docs/results/sil]

--virtual : vcan·ecu_sim 없이 python-can virtual 버스와 작은 가짜 ECU(FakeEcu)로 로직만 확인합니다(Windows 가능).
            가짜 ECU는 SafetyMgr의 상태 전이(INIT→READY→DRIVE→ESTOP→READY)만 흉내 내므로 지연 값은 참고용입니다.
"""
import argparse
import datetime
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SAYPARK = os.path.dirname(HERE)                         # jetson/saypark
JETSON = os.path.dirname(SAYPARK)
ROOT = os.path.dirname(JETSON)
sys.path.insert(0, os.path.join(JETSON, "gateway_py"))
sys.path.insert(0, SAYPARK)
sys.path.insert(0, os.path.join(ROOT, "raspberrypi5"))

import can  # noqa: E402

from agv_can import (AutoDriver, CanGateway, DriveMode, EcuState, EstopCause, LineFollowPolicy,  # noqa: E402
                     Perception, StopReason, StopSignHandler, value_name)
from agv_can import dbc  # noqa: E402
from agv_can.bus import open_bus  # noqa: E402
from agv_can.textio import utf8_stdio  # noqa: E402
from saypark_bridge import protocol as jprotocol  # noqa: E402
from saypark_bridge.bridge import STOP_REASON_OPERATOR, SayParkBridge  # noqa: E402
from saypark_bridge.mqtt_link import LocalBus, LocalLink  # noqa: E402
from saypark_pi import protocol as pprotocol  # noqa: E402
from saypark_pi.app import SayParkNode  # noqa: E402
from saypark_pi.command import CommandParser  # noqa: E402
from saypark_pi.mqtt_link import LocalLink as PiLocalLink  # noqa: E402
from saypark_pi.voice import AsyncSpeaker, PrintTts  # noqa: E402

BASE_SPEED = 40
REVERSE_SPEED = -20             # Navigator 기본 후진 출력
P3_REPEAT = 5


# ====================================================================== 주행 루프
class DecisionLoop(object):
    """20Hz 판단 루프: 브리지 덮어쓰기(후진·주차 정지)가 있으면 그 출력, 없으면 선 가운데 → AutoDriver.step()

    실차 주행 루프에 넣을 연결의 시험용 예시입니다(게이트웨이·AutoDriver 코드는 고치지 않음).
    """

    def __init__(self, driver, bridge, period=0.05):
        self.driver, self.bridge, self.period = driver, bridge, period
        self.gw = driver.gw
        self.override_sent = 0          # 덮어쓰기 출력을 set_drive로 보낸 횟수
        self.running = True
        self.th = threading.Thread(target=self._loop, name="sil-decision")
        self.th.daemon = True
        self.th.start()

    def _loop(self):
        while self.running:
            override = self.bridge.poll_drive_override()
            st = self.gw.state
            if override is not None and st.ready_to_drive():
                speed, steer = override
                self.gw.set_drive(speed, steer, DriveMode.LANE_KEEP)
                self.override_sent += 1
            else:
                # 비상정지 중(주차 정지 포함)이면 AutoDriver가 출력 0·STOP_REQUEST 원인 자동 해제를 맡음
                scale = self.bridge.speed_scale
                self.driver.policy.base_speed = int(round(BASE_SPEED * scale)) if scale > 0 else BASE_SPEED
                self.driver.step(Perception(True, 0.0, 0.0, False))
            time.sleep(self.period)

    def close(self):
        self.running = False
        self.th.join(1)


# ====================================================================== Pi 카메라 대신
class SlotFeeder(object):
    """Pi 노드 링크로 SLOT_STATUS를 100ms마다 보냄 (시나리오가 body를 바꿈)"""

    def __init__(self, link):
        self.link = link
        self.body = pprotocol.slot_body(False)
        self.running = True
        self.th = threading.Thread(target=self._loop, name="sil-slot")
        self.th.daemon = True
        self.th.start()

    def set(self, detected, slot=None, color=None, near=0.0, offset=0.0, confidence=0.9):
        self.body = pprotocol.slot_body(detected, slot, color, offset, near, confidence) if detected \
            else pprotocol.slot_body(False)

    def _loop(self):
        while self.running:
            self.link.publish(pprotocol.TOPIC_SLOT_STATUS, self.body)
            time.sleep(pprotocol.SLOT_PERIOD_S)

    def close(self):
        self.running = False
        self.th.join(1)


# ====================================================================== CAN 0x110 기록
class StopSniffer(object):
    """버스에 실제로 나간 STOP_REQUEST(0x110)·DRIVE_CMD(0x100)를 따로 받아 기록 (게이트웨이와 다른 소켓)"""

    def __init__(self, channel, interface, db):
        self.db = db
        self.bus = open_bus(channel, interface, rx_ids=(dbc.STOP_REQUEST, dbc.DRIVE_CMD))
        self.frames = []        # (monotonic, StopRequest, StopReason)
        self.drive = []         # (monotonic, TargetSpeed, Steering, DriveMode)
        self.running = True
        self.th = threading.Thread(target=self._loop, name="sil-sniffer")
        self.th.daemon = True
        self.th.start()

    def _loop(self):
        while self.running:
            msg = self.bus.recv(0.05)
            if msg is None:
                continue
            if msg.arbitration_id == dbc.DRIVE_CMD:
                v = self.db.decode_message(dbc.DRIVE_CMD, bytes(msg.data), decode_choices=False)
                self.drive.append((time.monotonic(), int(v["TargetSpeed"]), int(v["Steering"]), int(v["DriveMode"])))
                continue
            if msg.arbitration_id != dbc.STOP_REQUEST:
                continue
            v = self.db.decode_message(dbc.STOP_REQUEST, bytes(msg.data), decode_choices=False)
            self.frames.append((time.monotonic(), int(v["StopRequest"]), int(v["StopReason"])))

    def since(self, t0):
        return [f for f in self.frames if f[0] >= t0]

    def wait_drive(self, t0, speed, steer, timeout):
        """t0 이후 DRIVE_CMD (speed, steer, 주행 모드) 프레임이 올 때까지. (프레임 시각 - t0) 또는 None"""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for f in [d for d in self.drive if d[0] >= t0]:
                if f[1] == speed and f[2] == steer and f[3] != DriveMode.STOP:
                    return f[0] - t0
            time.sleep(0.002)
        return None

    def wait(self, t0, request, timeout):
        """t0 이후 StopRequest == request 프레임이 올 때까지. (프레임 시각 - t0) 또는 None"""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for f in self.since(t0):
                if f[1] == request:
                    return f[0] - t0, f
            time.sleep(0.002)
        return None, None

    def close(self):
        self.running = False
        self.th.join(1)
        self.bus.shutdown()


# ====================================================================== 가짜 ECU (--virtual)
class FakeEcu(object):
    """--virtual 전용. firmware SafetyMgr의 상태 전이만 흉내 내는 작은 STM32 대역

      INIT(300ms) → READY ─(LANE_KEEP 명령·원인 없음)→ DRIVE ─(STOP_REQUEST 1 또는 하트비트 200ms 끊김)→ ESTOP
      ESTOP ─(원인 해소 + DriveMode STOP)→ READY
      송신: ESTOP_STATUS(활성 중 10ms, 해제 때 1번), MOTOR_STATUS 20ms, SENSOR_STATUS 50ms, ECU_STATUS 100ms
      DRIVE 중 모터 = 속도 ± 조향(±100 자름). 음수 속도(후진)도 그대로 받아 MOTOR_STATUS에 음수로 냅니다.
      펌웨어 DriveCtrl의 램프(10ms당 5%)·출력 상한(80%)·조향/2는 흉내 내지 않습니다.
    """
    INIT, READY, DRIVE, ESTOP = "INIT", "READY", "DRIVE", "ESTOP"

    def __init__(self, channel, db):
        self.db = db
        self.bus = can.Bus(channel=channel, interface="virtual")
        self.state = self.INIT
        self.cause = EstopCause.NONE
        self.t_start = time.monotonic()
        self.hb_time = None
        self.cmd = (0, 0, 0)
        self.cmd_time = None
        self.stop_req = False
        self.counters = {}
        self.running = True
        self.th = threading.Thread(target=self._loop, name="fake-ecu")
        self.th.daemon = True
        self.th.start()

    def _send(self, fid, values, counter):
        n = self.counters.get(fid, 0)
        values = dict(values)
        values[counter] = n
        self.counters[fid] = (n + 1) & 0x0F
        data = self.db.encode_message(fid, values)
        self.bus.send(can.Message(arbitration_id=fid, data=data, is_extended_id=False))

    def _rx(self, msg):
        now = time.monotonic()
        fid = msg.arbitration_id
        if fid == dbc.JETSON_HEARTBEAT:
            self.hb_time = now
        elif fid == dbc.DRIVE_CMD:
            v = self.db.decode_message(fid, bytes(msg.data), decode_choices=False)
            self.cmd = (int(v["TargetSpeed"]), int(v["Steering"]), int(v["DriveMode"]))
            self.cmd_time = now
        elif fid == dbc.STOP_REQUEST:
            v = self.db.decode_message(fid, bytes(msg.data), decode_choices=False)
            self.stop_req = bool(v["StopRequest"])

    def _step(self, now):
        hb_ok = self.hb_time is not None and now - self.hb_time < 0.2
        fresh = self.cmd_time is not None and now - self.cmd_time < 0.1
        cmd_stop = fresh and self.cmd[2] == 0
        cmd_drive = fresh and self.cmd[2] != 0
        cause = EstopCause.NONE
        if not hb_ok:
            cause = EstopCause.HEARTBEAT_TIMEOUT
        elif self.stop_req:
            cause = EstopCause.STOP_REQUEST
        prev = self.state
        if self.state == self.INIT:
            if now - self.t_start >= 0.3:
                self.state = self.READY
        elif self.state == self.READY:
            if cmd_drive and cause == EstopCause.NONE:
                self.state = self.DRIVE
        elif self.state == self.DRIVE:
            if cause != EstopCause.NONE:
                self.state, self.cause = self.ESTOP, cause
            elif not cmd_drive:
                self.state = self.READY
        elif self.state == self.ESTOP:
            if cause == EstopCause.NONE and cmd_stop:
                self.state, self.cause = self.READY, EstopCause.NONE
        return prev

    def _loop(self):
        tick = 0
        next_t = time.monotonic()
        while self.running:
            while True:
                msg = self.bus.recv(0)
                if msg is None:
                    break
                self._rx(msg)
            now = time.monotonic()
            prev = self._step(now)
            active = self.state == self.ESTOP
            if active or prev == self.ESTOP:
                self._send(dbc.ESTOP_STATUS, {"EstopActive": int(active), "EstopCause": self.cause if active else 0},
                           "EstopCounter")
            if tick % 2 == 0:
                if self.state == self.DRIVE:
                    left = max(-100, min(100, self.cmd[0] + self.cmd[1]))
                    right = max(-100, min(100, self.cmd[0] - self.cmd[1]))
                else:
                    left = right = 0
                self._send(dbc.MOTOR_STATUS, {"MotorLeft": left, "MotorRight": right}, "MotorCounter")
            if tick % 5 == 0:
                self._send(dbc.SENSOR_STATUS, {"FrontDistance": 2000, "Roll": 0, "Pitch": 0}, "SensorCounter")
            if tick % 10 == 0:
                ecu = {self.INIT: EcuState.INIT, self.ESTOP: EcuState.SAFE_STOP}.get(self.state, EcuState.NORMAL)
                self._send(dbc.ECU_STATUS, {"EcuState": ecu, "ActiveDtcCount": 0}, "EcuCounter")
            tick += 1
            next_t += 0.01
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()

    def close(self):
        self.running = False
        self.th.join(1)
        self.bus.shutdown()


# ====================================================================== 실제 펌웨어
class Sim(object):
    """ecu_sim 프로세스 (sil_gateway.py와 같은 방식: 환경 변수로 CAN 이름·입력 파일 지정)"""

    def __init__(self, ifname, work):
        self.exe = os.path.join(ROOT, "firmware", "build", "sil", "ecu_sim")
        self.input = os.path.join(work, "sim_input")
        self.env = dict(os.environ, ECU_CAN_IF=ifname, ECU_SIM_INPUT=self.input,
                        ECU_SIM_UART=os.path.join(work, "uart"))
        self.log = open(os.path.join(work, "ecu_sim.log"), "a")
        with open(self.input, "w", encoding="utf-8") as f:
            for k, v in (("distance_mm", 2000), ("roll_deci", 0), ("pitch_deci", 0), ("accel_scale_pct", 100),
                         ("ultrasonic_fail", 0), ("imu_fail", 0), ("motor_drv_fail", 0)):
                f.write("{}={}\n".format(k, v))
        self.proc = subprocess.Popen([self.exe], env=self.env, stdout=self.log, stderr=subprocess.STDOUT)

    def close(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(3)
            self.proc = None
        self.log.close()


# ====================================================================== 시나리오
class Runner(object):
    def __init__(self, gw, bridge, node, bus, feeder, sniffer, tts):
        self.gw, self.bridge, self.node, self.bus = gw, bridge, node, bus
        self.feeder, self.sniffer, self.tts = feeder, sniffer, tts
        self.rows = []
        self.scenario = ""
        self.latency = []           # P3: (STOP_REQUEST 프레임, ESTOP 활성, ESTOP 해제·재출발) 초
        self.park = []              # P1: (항목, 값 문자열)

    def check(self, item, ok, measured=""):
        self.rows.append((self.scenario, item, "PASS" if ok else "FAIL", measured))
        print("  [{}] {} {}".format("PASS" if ok else "FAIL", item, measured))
        return ok

    @staticmethod
    def ms(t):
        return "{:.0f}ms".format(t * 1000) if t is not None else "시간 초과"

    @staticmethod
    def until(pred, timeout):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if pred():
                return time.monotonic() - t0
            time.sleep(0.002)
        return None

    def motors(self, left, right=None):
        right = left if right is None else right
        return lambda s: s.motor() == (left, right)

    def nav(self):
        return self.bridge.nav.state

    # ------------------------------------------------------------ 준비
    def boot(self):
        self.scenario = "P0 준비"
        t = self.gw.wait_for(lambda s: s.ecu_state() == EcuState.NORMAL, 3.0)
        self.check("ECU_STATUS 수신·NORMAL", t is not None, self.ms(t))
        t = self.gw.wait_for(self.motors(BASE_SPEED), 3.0)
        self.check("선 가운데 주행 → 모터 {0}/{0}".format(BASE_SPEED), t is not None, self.ms(t))
        t = self.until(lambda: self.bridge.pi_link, 1.0)
        self.check("브리지가 Pi 하트비트 수신 (pi_link)", t is not None, self.ms(t))
        t = self.until(lambda: self.node.jetson_alive, 1.0)
        self.check("Pi 노드가 NAV_STATUS 수신", t is not None, self.ms(t))

    # ------------------------------------------------------------ P1
    def wait_nav(self, state, timeout):
        return self.until(lambda: self.nav() == state, timeout)

    def pi_status(self, state, timeout=1.0):
        return self.until(lambda: self.node.nav_status is not None and self.node.nav_status["state"] == state, timeout)

    def p1_reverse_park(self):
        self.scenario = "P1 주황 칸 후진 주차"
        self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
        self.node.handle_text("주황색 칸에 주차해")
        t = self.until(lambda: self.nav() == jprotocol.NAV_SEARCH and self.bridge.nav.goal_color == "orange", 0.5)
        self.check("음성 '주황색 칸에 주차해' → NAV_GOAL park color=orange → SEARCH", t is not None, self.ms(t))
        t = self.until(lambda: "주황색 칸을 찾아 주차합니다." in self.tts.spoken, 1.0)
        self.check("Pi 안내 '주황색 칸을 찾아 주차합니다.'", t is not None)

        self.feeder.set(True, 2, "blue", near=0.95)
        time.sleep(0.5)
        self.check("다른 색(파랑) 칸 → 무시, SEARCH·전진 유지",
                   self.nav() == jprotocol.NAV_SEARCH and self.gw.state.motor() == (BASE_SPEED, BASE_SPEED)
                   and not self.sniffer.frames, "{} {}".format(self.nav(), self.gw.state.motor()))

        t0 = time.monotonic()
        self.feeder.set(True, 5, "orange", near=0.95)
        t = self.wait_nav(jprotocol.NAV_FOUND, 1.0)
        t_found = time.monotonic()
        self.check("뒤 카메라에 주황 칸 → FOUND (2번 연속 확인)", t is not None, self.ms(t))
        dt, frame = self.sniffer.wait(t0, 1, 0.5)
        self.check("발견 정지: CAN STOP_REQUEST 1 (OPERATOR)", frame is not None and frame[2] == StopReason.OPERATOR,
                   "칸 인식부터 {}".format(self.ms(dt)))
        t = self.gw.wait_for(lambda s: s.estop() == (True, EstopCause.STOP_REQUEST), 1.0)
        self.check("STM32 ESTOP 활성 (원인 STOP_REQUEST)", t is not None, self.ms(t))
        t = self.gw.wait_for(self.motors(0), 1.0)
        self.check("모터 0", t is not None, self.ms(t))
        t = self.until(lambda: "주황색 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다." in self.tts.spoken, 1.0)
        self.check("Pi 안내 '주황색 칸을 찾았습니다...'", t is not None)
        self.park.append(("칸 인식 → STOP_REQUEST 1", self.ms(dt)))

        self.feeder.set(True, 5, "orange", near=0.6)
        t = self.wait_nav(jprotocol.NAV_REVERSING, 2.5)
        pause = time.monotonic() - t_found if t is not None else None
        self.check("정지 대기 뒤 REVERSING (설정 1.0초)", pause is not None and 0.9 <= pause <= 1.5, self.ms(pause))
        self.park.append(("발견 정지 대기 (FOUND → REVERSING)", self.ms(pause)))
        t1 = time.monotonic()
        dt, frame = self.sniffer.wait(t1 - 0.05, 0, 0.5)
        self.check("후진 시작: CAN STOP_REQUEST 0", frame is not None, self.ms(dt))
        t = self.gw.wait_for(lambda s: not s.estop_active(), 1.0)
        self.check("ESTOP 해제 (AutoDriver STOP 명령 → READY)", t is not None, self.ms(t))
        dt = self.sniffer.wait_drive(t1 - 0.05, REVERSE_SPEED, 0, 1.0)
        self.check("CAN DRIVE_CMD TargetSpeed {}% · Steering 0 (음수 출력 송신)".format(REVERSE_SPEED),
                   dt is not None, "REVERSING부터 {}".format(self.ms(dt)))
        self.park.append(("REVERSING → DRIVE_CMD {}% 첫 송신".format(REVERSE_SPEED), self.ms(dt)))
        t = self.gw.wait_for(self.motors(REVERSE_SPEED), 1.5)
        self.check("ECU가 음수 출력을 받아 MOTOR_STATUS {0}/{0} (후진)".format(REVERSE_SPEED), t is not None,
                   "{} {}".format(self.ms(t), self.gw.state.motor()))
        t = self.until(lambda: "후진을 시작합니다." in self.tts.spoken, 1.0)
        self.check("Pi 안내 '후진을 시작합니다.'", t is not None)

        for near in (0.7, 0.8, 0.9):
            self.feeder.set(True, 5, "orange", near=near)
            time.sleep(0.2)
        self.feeder.set(False)                      # 잠깐 놓침 (0.15초)
        time.sleep(0.15)
        self.feeder.set(True, 5, "orange", near=0.95)
        time.sleep(0.3)
        self.check("잠깐 놓침(0.15초) → 완료 아님, REVERSING·후진 유지",
                   self.nav() == jprotocol.NAV_REVERSING and self.gw.state.motor() == (REVERSE_SPEED, REVERSE_SPEED),
                   "{} {}".format(self.nav(), self.gw.state.motor()))

        t2 = time.monotonic()
        self.feeder.set(False)                      # 칸이 차체 밑으로 들어가 안 보임
        t = self.wait_nav(jprotocol.NAV_PARKED, 1.5)
        self.check("칸이 안 보이고 0.3초 이상 → PARKED (허용 300~600ms)", t is not None and 0.3 <= t <= 0.6, self.ms(t))
        self.park.append(("안 보임 시작 → PARKED", self.ms(t)))
        dt, frame = self.sniffer.wait(t2, 1, 1.0)
        self.check("주차 완료 정지: CAN STOP_REQUEST 1 (OPERATOR)", frame is not None and frame[2] == StopReason.OPERATOR,
                   "안 보임부터 {}".format(self.ms(dt)))
        t = self.gw.wait_for(lambda s: s.estop() == (True, EstopCause.STOP_REQUEST), 1.0)
        self.check("STM32 ESTOP 활성 (원인 STOP_REQUEST)", t is not None, self.ms(t))
        t = self.gw.wait_for(self.motors(0), 1.0)
        total = time.monotonic() - t2 if t is not None else None
        self.check("모터 0 (후진 멈춤)", t is not None, "안 보임부터 {}".format(self.ms(total)))
        self.park.append(("안 보임 시작 → MOTOR_STATUS 0/0", self.ms(total)))
        t = self.until(lambda: self.node.nav_status and self.node.nav_status["state"] == "PARKED"
                       and self.node.nav_status["goal_color"] == "orange" and self.node.nav_status["estop"], 1.0)
        self.check("Pi NAV_STATUS: PARKED, goal_color orange, estop", t is not None, self.ms(t))
        t = self.until(lambda: "주황색 칸에 주차했습니다." in self.tts.spoken, 1.0)
        self.check("Pi 안내 '주황색 칸에 주차했습니다.'", t is not None)
        time.sleep(0.5)
        self.check("주차 뒤 정지 유지 (0.5초)", self.gw.state.estop_active() and self.gw.state.motor() == (0, 0))

        t0 = time.monotonic()
        self.node.handle_text("다시 출발")
        dt, frame = self.sniffer.wait(t0, 0, 0.5)
        self.check("음성 '다시 출발' → CAN STOP_REQUEST 0", frame is not None, self.ms(dt))
        t = self.gw.wait_for(lambda s: not s.estop_active(), 1.0)
        self.check("ESTOP 해제", t is not None, self.ms(t))
        t = self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
        self.check("재출발 → 모터 {0}/{0} (전진)".format(BASE_SPEED), t is not None, self.ms(t))
        self.check("Navigator 목표 비움 → IDLE, 덮어쓰기 없음",
                   self.nav() == jprotocol.NAV_IDLE and self.bridge.nav.goal_color is None
                   and self.bridge.drive_override is None, self.nav())

    # ------------------------------------------------------------ P2
    def p2_pi_lost(self):
        self.scenario = "P2 Pi 하트비트 단절"
        self.gw.wait_for(self.motors(BASE_SPEED), 1.0)
        self.node.handle_text("초록색 칸에 주차해")
        t = self.until(lambda: self.nav() == jprotocol.NAV_SEARCH and self.bridge.nav.goal_color == "green", 0.5)
        self.check("목표 park green → SEARCH (전진 탐색)", t is not None, self.ms(t))
        time.sleep(0.3)
        frames0 = len(self.sniffer.frames)

        t0 = time.monotonic()
        self.bus.drop.add(pprotocol.TOPIC_PI_HEARTBEAT)       # Pi → Jetson 하트비트만 끊음
        t = self.until(lambda: self.nav() == jprotocol.NAV_PI_LOST, 1.5)
        ok = t is not None and 0.4 <= t <= 0.8
        self.check("하트비트 중단 → PI_LOST (기준 500ms, 허용 400~800ms)", ok,
                   "{} (기준 {:.0f}ms + 하트비트·판단 주기 100ms씩)".format(self.ms(t), jprotocol.PI_HEARTBEAT_TIMEOUT_S * 1000))
        self.check("pi_link False·목표 취소 (goal_color 없음)",
                   not self.bridge.pi_link and self.bridge.nav.goal_color is None)
        time.sleep(1.0)
        st = self.gw.state
        self.check("정지 요청 없음 (CAN STOP_REQUEST 송신 0건, stop_requested False)",
                   len(self.sniffer.frames) == frames0 and not self.gw.stop_requested,
                   "{}건".format(len(self.sniffer.frames) - frames0))
        self.check("ESTOP 비활성 유지 (단절 뒤 1초)", not st.estop_active() and st.ecu_state() == EcuState.NORMAL,
                   value_name(EcuState, st.ecu_state()))
        self.check("선 따라가기 주행 계속 (모터 {0}/{0})".format(BASE_SPEED), st.motor() == (BASE_SPEED, BASE_SPEED),
                   "{}".format(st.motor()))
        t = self.until(lambda: self.node.nav_status and self.node.nav_status["state"] == "PI_LOST"
                       and not self.node.nav_status["pi_link"], 1.0)
        self.check("Pi NAV_STATUS: PI_LOST, pi_link false", t is not None, self.ms(t))

        self.bus.drop.discard(pprotocol.TOPIC_PI_HEARTBEAT)
        t = self.until(lambda: self.bridge.pi_link, 1.0)
        self.check("하트비트 재개 → pi_link 복구", t is not None, self.ms(t))
        self.node.handle_text("선 따라서 그냥 가")
        t = self.until(lambda: self.nav() == jprotocol.NAV_IDLE, 0.5)
        self.check("'선 따라서 그냥 가' → IDLE", t is not None, self.ms(t))

    # ------------------------------------------------------------ P3
    def p3_voice_stop(self):
        self.scenario = "P3 Pi 음성 정지"
        for i in range(P3_REPEAT):
            self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
            time.sleep(0.3)
            t0 = time.monotonic()
            cmd = self.node.handle_text("멈춰")
            dt_frame, frame = self.sniffer.wait(t0, 1, 0.5)
            t_estop = self.gw.wait_for(lambda s: s.estop() == (True, EstopCause.STOP_REQUEST), 1.0)
            t_estop = time.monotonic() - t0 if t_estop is not None else None
            t_motor = self.gw.wait_for(self.motors(0), 1.0)
            t_motor = time.monotonic() - t0 if t_motor is not None else None
            state = self.nav()
            time.sleep(0.3)
            t1 = time.monotonic()
            self.node.link.publish(pprotocol.TOPIC_PI_STOP, pprotocol.stop_body(False, "voice_resume"))
            dt_rel, rel = self.sniffer.wait(t1, 0, 0.5)
            t_clear = self.gw.wait_for(lambda s: not s.estop_active(), 1.0)
            t_clear = time.monotonic() - t1 if t_clear is not None else None
            t_run = self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
            t_run = time.monotonic() - t1 if t_run is not None else None
            self.latency.append((dt_frame, t_estop, t_motor, t_clear, t_run))
            if i == 0:
                self.check("'멈춰' → 키워드 정지 (LLM 안 거침)", cmd.kind == "stop" and cmd.source == "keyword",
                           "해석 {}ms".format(cmd.parse_ms))
                self.check("PI_STOP true → VOICE_STOP", state == jprotocol.NAV_VOICE_STOP, state)
            ok = (frame is not None and frame[2] == StopReason.OPERATOR and t_estop is not None
                  and t_motor is not None and rel is not None and t_clear is not None and t_run is not None)
            self.check("{}회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제".format(i + 1),
                       ok, "ESTOP {} / 모터 0 {} / 해제 {}".format(self.ms(t_estop), self.ms(t_motor), self.ms(t_clear)))
        self.check("반복 뒤 정지 요청 남지 않음", not self.gw.stop_requested and not self.gw.state.estop_active())


    # ------------------------------------------------------------ P4
    def _start_reversing(self, label):
        self.feeder.set(False)
        self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
        self.node.handle_text("주황색 칸에 주차해")
        self.feeder.set(True, 5, "orange", near=0.9)
        t = self.wait_nav(jprotocol.NAV_REVERSING, 3.0)
        ok = t is not None and self.gw.wait_for(self.motors(REVERSE_SPEED), 1.5) is not None
        self.check("{}: 후진 시작 (모터 {}/{})".format(label, REVERSE_SPEED, REVERSE_SPEED), ok,
                   "{}".format(self.gw.state.motor()))
        time.sleep(0.3)
        return ok

    def _expect_park_failed(self, label, t0, detail, low, high):
        t = self.wait_nav(jprotocol.NAV_PARK_FAILED, 1.5)
        self.check("{} → 즉시 PARK_FAILED (허용 {:.0f}~{:.0f}ms)".format(label, low * 1000, high * 1000),
                   t is not None and low <= t <= high and self.bridge.nav.fail_reason == detail,
                   "{} 이유={}".format(self.ms(t), self.bridge.nav.fail_reason))
        dt, frame = self.sniffer.wait(t0, 1, 1.5)
        self.check("{} → CAN STOP_REQUEST 1 (OPERATOR)".format(label),
                   frame is not None and frame[2] == StopReason.OPERATOR, self.ms(dt))
        t = self.gw.wait_for(self.motors(0), 1.0)
        total = time.monotonic() - t0 if t is not None else None
        self.check("{} → 모터 0 (후진 멈춤)".format(label), t is not None, "끊김부터 {}".format(self.ms(total)))
        self.park.append(("{} → MOTOR_STATUS 0/0".format(label), self.ms(total)))

    def _cancel_goal(self):
        self.feeder.set(False)
        self.node.handle_text("선 따라서 그냥 가")
        t = self.wait_nav(jprotocol.NAV_IDLE, 0.5)
        t2 = self.gw.wait_for(self.motors(BASE_SPEED), 2.0)
        self.check("'선 따라서 그냥 가' → IDLE·정지 해제·전진 복귀", t is not None and t2 is not None,
                   "{}".format(self.gw.state.motor()))

    def p4_reverse_guards(self):
        self.scenario = "P4 후진 중 보호 장치"
        if self._start_reversing("칸 정보 끊김"):
            t0 = time.monotonic()
            self.bus.drop.add(pprotocol.TOPIC_SLOT_STATUS)   # 하트비트는 그대로, 칸 정보만 끊김
            self._expect_park_failed("SLOT_STATUS 끊김", t0, "칸 정보 끊김", 0.2, 0.6)
            self.check("하트비트는 살아 있음 (안 보임이 아니라 정보 끊김으로 판단)", self.bridge.pi_link)
            self.bus.drop.discard(pprotocol.TOPIC_SLOT_STATUS)
            t = self.pi_status("PARK_FAILED")
            self.check("Pi NAV_STATUS: PARK_FAILED", t is not None, self.ms(t))
            self._cancel_goal()
        if self._start_reversing("Pi 끊김"):
            t0 = time.monotonic()
            self.bus.drop.add(pprotocol.TOPIC_PI_HEARTBEAT)  # 칸 정보는 오지만 하트비트가 끊김
            self._expect_park_failed("PI_HEARTBEAT 끊김", t0, "Pi 연결 끊김", 0.4, 0.8)
            self.bus.drop.discard(pprotocol.TOPIC_PI_HEARTBEAT)
            t = self.until(lambda: self.bridge.pi_link, 1.0)
            self.check("하트비트 재개 → pi_link 복구, 정지 유지", t is not None and self.gw.state.estop_active())
            self._cancel_goal()


# ====================================================================== 결과 문서
def stats(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return "-", "-", "-"
    return ("{:.1f}".format(1000 * sum(vals) / len(vals)), "{:.1f}".format(1000 * min(vals)),
            "{:.1f}".format(1000 * max(vals)))


def write_report(path, runner, virtual, started, sniffer, env_line):
    rows = runner.rows
    passed = sum(1 for r in rows if r[2] == "PASS")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# SayPark SIL 시험 결과 ({:%Y-%m-%d %H:%M}){}\n\n".format(started, " - 가짜 ECU" if virtual else ""))
        if virtual:
            f.write("- 구성: `raspberrypi5/saypark_pi` SayParkNode → LocalBus → `jetson/saypark` SayParkBridge → "
                    "`jetson/gateway_py` CanGateway + AutoDriver(20Hz) ↔ python-can virtual 버스 ↔ 가짜 ECU(`FakeEcu`)\n")
            f.write("- 주의: 가짜 ECU는 펌웨어 SafetyMgr 상태 전이만 흉내 냅니다. 로직 확인용이며 지연 값은 실제 펌웨어 값이 아닙니다. "
                    "실제 펌웨어(`ecu_sim`, vcan0) 결과는 SayPark CI의 `sil-saypark` 아티팩트로 확인합니다.\n")
            f.write("- 실행: `python jetson/saypark/tests/sil_saypark.py --virtual`\n")
        else:
            f.write("- 구성: `raspberrypi5/saypark_pi` SayParkNode → LocalBus → `jetson/saypark` SayParkBridge → "
                    "`jetson/gateway_py` CanGateway + AutoDriver(20Hz) ↔ vcan0 ↔ `ecu_sim` (firmware SIL)\n")
            f.write("- 실행: `python3 jetson/saypark/tests/sil_saypark.py`\n")
        f.write("- 실행 환경: {}\n".format(env_line))
        f.write("- Pi ↔ Jetson 구간은 MQTT 대신 같은 프로세스의 LocalBus라 Wi-Fi 지연이 들어가지 않습니다.\n")
        f.write("- 결과: {}/{} 통과\n\n".format(passed, len(rows)))
        f.write("| 시나리오 | 판정 항목 | 결과 | 측정값 |\n|---|---|---|---|\n")
        for scen, item, res, meas in rows:
            f.write("| {} | {} | {} | {} |\n".format(scen, item, res, meas))

        f.write("\n## 후진 주차 측정 (P1·P4)\n\n| 구간 | 측정값 |\n|---|---|\n")
        for name, value in runner.park:
            f.write("| {} | {} |\n".format(name, value))
        neg = [d for d in sniffer.drive if d[1] < 0]
        f.write("\n- 버스에 나간 음수 DRIVE_CMD: {}개, TargetSpeed {} / Steering {} / DriveMode {}\n".format(
            len(neg), sorted({d[1] for d in neg}), sorted({d[2] for d in neg}),
            sorted({value_name(DriveMode, d[3]) for d in neg})))
        f.write("- 후진 판단 기준(Navigator 기본값): 발견 2번 연속, 정지 대기 1.0초, 후진 -20%·조향 0, "
                "안 보임 0.3초 이상이면 완료, 후진 1.5초 안에 한 번은 보여야 함, 후진 상한 8초, 칸 정보 300ms\n")

        f.write("\n## P3 음성 정지 지연 ({}회)\n\n".format(len(runner.latency)))
        f.write("기준 시각: Pi 노드가 \"멈춰\"를 받은 때(해석 포함). 해제는 PI_STOP false를 보낸 때부터 잽니다.\n\n")
        f.write("| 구간 | 평균(ms) | 최소(ms) | 최대(ms) |\n|---|---|---|---|\n")
        names = ("CAN STOP_REQUEST 1 송신", "ESTOP_STATUS 활성 수신", "MOTOR_STATUS 0/0 수신",
                 "해제: ESTOP 비활성 수신", "해제: 모터 {0}/{0} 복귀".format(BASE_SPEED))
        for k, name in enumerate(names):
            f.write("| {} | {} | {} | {} |\n".format(name, *stats([r[k] for r in runner.latency])))

        f.write("\n## CAN STOP_REQUEST(0x110) 기록\n\n")
        f.write("| 시각(s) | StopRequest | StopReason |\n|---|---|---|\n")
        t_base = sniffer.frames[0][0] if sniffer.frames else 0.0
        for t, req, reason in sniffer.frames:
            f.write("| {:.3f} | {} | {} |\n".format(t - t_base, req, value_name(StopReason, reason)))

        f.write("\n## 미해결\n\n")
        f.write("- 주행 루프 연결: 이 시험의 DecisionLoop(하네스)가 `bridge.poll_drive_override()`를 읽어 "
                "`CanGateway.set_drive()`로 후진 출력을 보냅니다. 실제 주행 루프(AutoDriver, `jetson/gateway_py`)에는 이 연결이 "
                "없으므로 담당자 협의가 필요합니다. 연결이 없으면 브리지는 후진하지 않고 정지 요청을 유지한 채 PARK_FAILED로 끝납니다.\n")
        if virtual:
            f.write("- 가짜 ECU는 펌웨어 DriveCtrl의 램프(10ms당 5%)·출력 상한·조향/2를 흉내 내지 않습니다. "
                    "음수 출력 처리는 실제 펌웨어(ecu_sim) 결과로 다시 확인해야 합니다.\n")
        f.write("- 표지판 정지와 음성 정지 공존: 게이트웨이의 정지 요청은 하나(`request_stop`/`release_stop`)라, "
                "표지판 처리(StopSignHandler)가 hold 뒤 `release_stop()`을 부르면 음성 정지·목표 칸 정지 요청도 같이 풀립니다. "
                "요청자별로 정지를 따로 들고 있으려면 게이트웨이 수정이 필요해 이번 시험 범위 밖입니다. "
                "미해결, 게이트웨이 담당자 협의 필요(#110).\n")
    return passed, len(rows)


def main():
    ap = argparse.ArgumentParser(description="SayPark SIL 시험 (Pi 노드 → 브리지 → 게이트웨이 → ecu_sim)")
    ap.add_argument("--if", dest="ifname", default="vcan0")
    ap.add_argument("--virtual", action="store_true", help="vcan·ecu_sim 없이 virtual 버스 + 가짜 ECU")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "results", "sil"))
    args = ap.parse_args()
    utf8_stdio()

    if args.virtual:
        channel, interface = "saypark_sil_{}".format(os.getpid()), "virtual"
    else:
        channel, interface = args.ifname, "socketcan"
        sim_exe = os.path.join(ROOT, "firmware", "build", "sil", "ecu_sim")
        if not os.path.exists(sim_exe):
            print("ecu_sim 없음: cd firmware && cmake --preset sil && cmake --build --preset sil")
            print("(펌웨어 없이 로직만 보려면 --virtual)")
            return 2

    started = datetime.datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M")
    db = dbc.load_db()
    work = tempfile.mkdtemp(prefix="saypark_sil_")
    ecu = FakeEcu(channel, db) if args.virtual else Sim(channel, work)

    sniffer = StopSniffer(channel, interface, db)
    gw = CanGateway(channel=channel, interface=interface)
    driver = AutoDriver(gw, LineFollowPolicy(base_speed=BASE_SPEED, kd=0.0),
                        StopSignHandler(gw, confirm_frames=3, hold_s=1.0, cooldown_s=3.0))
    bus = LocalBus()
    tts = PrintTts()
    node = SayParkNode(PiLocalLink("pi5", bus), CommandParser(None), AsyncSpeaker(tts, repeat_guard_s=0))
    bridge = SayParkBridge(gw, LocalLink("jetson", bus))

    gw.start()
    bridge.start()
    node.start()
    loop = DecisionLoop(driver, bridge)
    feeder = SlotFeeder(node.link)
    runner = Runner(gw, bridge, node, bus, feeder, sniffer, tts)
    try:
        for step in (runner.boot, runner.p1_reverse_park, runner.p2_pi_lost, runner.p3_voice_stop,
                     runner.p4_reverse_guards):
            print("==", step.__name__)
            step()
    finally:
        feeder.close()
        loop.close()
        node.stop()
        bridge.stop()
        gw.stop()
        sniffer.close()
        ecu.close()

    env_line = "{} / Python {} / python-can {}{}".format(
        platform.platform(), platform.python_version(), can.__version__,
        " / virtual 버스" if args.virtual else " / {} socketcan".format(channel))
    os.makedirs(args.out, exist_ok=True)
    report = os.path.join(args.out, "{}_saypark{}.md".format(stamp, "_virtual" if args.virtual else ""))
    passed, total = write_report(report, runner, args.virtual, started, sniffer, env_line)
    print("\n결과 {}/{} 통과 → {}".format(passed, total, report))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
