#!/usr/bin/env python3
"""Jetson 게이트웨이 ↔ STM32 펌웨어(ecu_sim) vcan 양방향 SIL 시험 (#38, #63~#65)

firmware/Test/sil/scenario.py가 Jetson을 흉내 낸 것과 달리, 여기서는 **실제 Jetson 코드**
(agv_can 게이트웨이 + AutoDriver + 별도 프로세스 로거)를 펌웨어 SIL과 붙여 봅니다.

시나리오
  G1 부팅·정상 주행     : STM32 연결 감지, 선 가운데 → 모터 40/40, 선 오른쪽 → 왼쪽 모터가 더 빠름
  G2 정지 표지판        : 3프레임 인식 → STOP_REQUEST → ESTOP(STOP_REQUEST) → 1초 뒤 스스로 해제·재출발
  G3 장애물             : 거리 100mm → ESTOP(OBSTACLE) 콜백, 원인 해소만으로는 재출발 안 함 → 운용자 해제
  G4 판단 루프 멈춤     : 게이트웨이가 0.3초 뒤 출력 0·DEGRADED 송신 → 모터 0 (비상정지 아님) → 판단 재개 시 복귀
  G4b 판단 멈춤 중 장애물: 비상정지 → 원인 해소 → 판단이 멈춘 동안에는 저절로 풀리지 않음
  G5 하트비트 단절      : 게이트웨이 송신 중단 → ESTOP(HEARTBEAT_TIMEOUT) → 송신 재개 + 운용자 해제
  G6 STM32 응답 없음    : ecu_sim 종료 → 링크 끊김 콜백·STOP 명령 → ecu_sim 재시작 → 자동 복귀
  공통: 수신 카운터 손실·반복, 송신 주기(로거가 fsync로 기록하는 중)

준비: vcan0 (firmware/Test/sil/setup_vcan.sh), ecu_sim (cd firmware && cmake --preset sil && cmake --build --preset sil)
실행: python3 jetson/tests/sil_gateway.py [--out docs/results/sil]
"""
import argparse
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JETSON = os.path.dirname(HERE)
ROOT = os.path.dirname(JETSON)
sys.path.insert(0, os.path.join(JETSON, "gateway_py"))
sys.path.insert(0, os.path.join(JETSON, "logger"))

from agv_can import (AutoDriver, CanGateway, DriveMode, EcuState, EstopCause,  # noqa: E402
                     LineFollowPolicy, Perception, StopSignHandler, value_name)
import cycle_stats  # noqa: E402
from agv_can.textio import utf8_stdio  # noqa: E402


class Scene(object):
    """판단 루프가 읽는 가짜 인식 결과 (시나리오가 바꿈)"""

    def __init__(self):
        self.offset = 0.0
        self.found = True
        self.sign = False


class DecisionLoop(object):
    """20Hz 판단 루프: Scene → AutoDriver.step() (멈추기 가능)"""

    def __init__(self, driver, scene, period=0.05):
        self.driver, self.scene, self.period = driver, scene, period
        self.paused = False
        self.running = True
        self.th = threading.Thread(target=self._loop)
        self.th.daemon = True
        self.th.start()

    def _loop(self):
        while self.running:
            if not self.paused:
                s = self.scene
                self.driver.step(Perception(s.found, s.offset, 0.0, s.sign))
            time.sleep(self.period)

    def close(self):
        self.running = False
        self.th.join(1)


class Sim(object):
    """ecu_sim 프로세스와 입력 파일"""

    def __init__(self, ifname, work):
        self.exe = os.path.join(ROOT, "firmware", "build", "sil", "ecu_sim")
        self.input = os.path.join(work, "sim_input")
        self.env = dict(os.environ, ECU_CAN_IF=ifname, ECU_SIM_INPUT=self.input,
                        ECU_SIM_UART=os.path.join(work, "uart"))
        self.log = open(os.path.join(work, "ecu_sim.log"), "a")
        self.proc = None
        self.inject({})

    def inject(self, values):
        merged = {"distance_mm": 2000, "roll_deci": 0, "pitch_deci": 0, "accel_scale_pct": 100,
                  "ultrasonic_fail": 0, "imu_fail": 0, "motor_drv_fail": 0}
        merged.update(values)
        tmp = self.input + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for k, v in merged.items():
                f.write("{}={}\n".format(k, v))
        os.replace(tmp, self.input)

    def start(self):
        self.proc = subprocess.Popen([self.exe], env=self.env, stdout=self.log, stderr=subprocess.STDOUT)

    def kill(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(3)
            self.proc = None


class Runner(object):
    def __init__(self, gw, driver, loop, scene, sim):
        self.gw, self.driver, self.loop, self.scene, self.sim = gw, driver, loop, scene, sim
        self.rows = []
        self.scenario = ""
        self.events = []

    def check(self, item, ok, measured=""):
        self.rows.append((self.scenario, item, "PASS" if ok else "FAIL", measured))
        print("  [{}] {} {}".format("PASS" if ok else "FAIL", item, measured))
        return ok

    def wait(self, pred, timeout):
        return self.gw.wait_for(pred, timeout)

    @staticmethod
    def ms(t):
        return "{:.0f}ms".format(t * 1000) if t is not None else "시간 초과"

    def motors(self, left, right=None):
        right = left if right is None else right
        return lambda s: s.motor() == (left, right)

    # ------------------------------------------------------------ G1
    def g1_normal(self):
        self.scenario = "G1 부팅·정상 주행"
        t = self.wait(lambda s: s.ecu_state() == EcuState.NORMAL, 3.0)
        self.check("ECU_STATUS 수신·NORMAL", t is not None, self.ms(t))
        self.check("STM32 연결 콜백", ("link", True) in self.events)
        t = self.wait(self.motors(40), 2.0)
        self.check("선 가운데 → 모터 40/40 (램프 포함)", t is not None, self.ms(t))
        self.scene.offset = 0.3
        t = self.wait(lambda s: s.motor() is not None and s.motor()[0] > s.motor()[1], 1.0)
        m = self.gw.state.motor()
        self.check("선 오른쪽 → 왼쪽 모터가 더 빠름 (오른쪽으로 회전)", t is not None, "{}".format(m))
        self.scene.offset = 0.0
        self.wait(self.motors(40), 1.0)
        d = self.gw.state.front_distance_mm()
        self.check("SENSOR_STATUS 전방 2000mm", d == 2000, "{}mm".format(d))

    # ------------------------------------------------------------ G2
    def g2_stop_sign(self):
        self.scenario = "G2 정지 표지판"
        self.scene.sign = True
        t = self.wait(lambda s: s.estop() == (True, EstopCause.STOP_REQUEST), 1.0)
        self.check("표지판 3프레임 → ESTOP(STOP_REQUEST)", t is not None, self.ms(t))
        t = self.wait(self.motors(0), 0.5)
        self.check("모터 0", t is not None)
        self.scene.sign = True                       # 지나가는 동안 계속 보여도
        t = self.wait(self.motors(40), 3.0)
        self.check("hold 1초 뒤 요청 해제 → STOP 해제 → 재출발", t is not None, self.ms(t))
        self.check("재출발 뒤 같은 표지판 무시 (COOLDOWN)", self.driver.stop_sign.phase == StopSignHandler.COOLDOWN)
        self.scene.sign = False

    # ------------------------------------------------------------ G3
    def g3_obstacle(self):
        self.scenario = "G3 장애물"
        self.wait(self.motors(40), 1.0)
        n0 = len(self.events)
        self.sim.inject({"distance_mm": 100})
        t = self.wait(lambda s: s.estop() == (True, EstopCause.OBSTACLE) and s.motor() == (0, 0), 1.0)
        self.check("거리 100mm → ESTOP(OBSTACLE)·모터 0 (STM32 단독)", t is not None, self.ms(t))
        time.sleep(0.05)
        self.check("on_estop 콜백", ("estop", True, EstopCause.OBSTACLE) in self.events[n0:])
        self.sim.inject({"distance_mm": 2000})
        time.sleep(0.6)
        st = self.gw.state
        self.check("원인 해소만으로는 재출발 안 함 (해제 명령 안 보냄)",
                   st.motor() == (0, 0) and st.ecu_state() == EcuState.SAFE_STOP,
                   value_name(EcuState, st.ecu_state()))
        self.driver.release()
        t = self.wait(self.motors(40), 2.0)
        self.check("운용자 release() → 재출발", t is not None, self.ms(t))

    # ------------------------------------------------------------ G4
    def g4_decision_hang(self):
        self.scenario = "G4 판단 루프 멈춤"
        self.wait(self.motors(40), 1.0)
        timeouts0 = self.gw.tx_stats.cmd_timeouts
        self.loop.paused = True
        t = self.wait(self.motors(0), 1.5)
        self.check("명령 0.3초 없음 → 출력 0 송신 → 모터 0", t is not None, self.ms(t))
        cmd = self.gw.current_command()
        self.check("DRIVE_CMD 출력 0·모드 유지·JetsonState DEGRADED",
                   cmd is not None and cmd[:3] == (0, 0, DriveMode.LANE_KEEP) and cmd[3] == 2, "{}".format(cmd))
        self.check("비상정지 아님 (READY)", not self.gw.state.estop_active()
                   and self.gw.state.ecu_state() == EcuState.NORMAL)
        self.check("명령 시간 초과 1회 기록", self.gw.tx_stats.cmd_timeouts == timeouts0 + 1)
        # 판단이 멈춘 동안 장애물 비상정지 → 원인 해소: 게이트웨이가 STOP을 보내지 않으므로 그대로 유지돼야 함
        self.sim.inject({"distance_mm": 100})
        self.wait(lambda s: s.estop() == (True, EstopCause.OBSTACLE), 1.0)
        self.sim.inject({"distance_mm": 2000})
        time.sleep(0.6)
        self.check("판단 멈춤 중 장애물 비상정지는 원인 해소 뒤에도 유지 (저절로 해제 안 됨)",
                   self.gw.state.ecu_state() == EcuState.SAFE_STOP,
                   value_name(EcuState, self.gw.state.ecu_state()))
        self.loop.paused = False
        self.driver.release()
        t = self.wait(self.motors(40), 2.0)
        self.check("판단 재개 → 재출발", t is not None, self.ms(t))

    # ------------------------------------------------------------ G5
    def g5_heartbeat(self):
        self.scenario = "G5 하트비트 단절"
        self.wait(self.motors(40), 1.0)
        self.gw.pause_tx(True)
        t0 = time.monotonic()
        t = self.wait(lambda s: s.estop() == (True, EstopCause.HEARTBEAT_TIMEOUT), 1.0)
        self.check("게이트웨이 송신 중단 → ESTOP(HEARTBEAT_TIMEOUT)", t is not None and t >= 0.18,
                   "{} (기준 200ms)".format(self.ms(t)))
        self.check("모터 0", self.wait(self.motors(0), 0.5) is not None)
        self.gw.pause_tx(False)
        time.sleep(0.5)
        self.check("송신 재개만으로는 재출발 안 함", self.gw.state.motor() == (0, 0))
        self.driver.release()
        t = self.wait(self.motors(40), 2.0)
        self.check("운용자 release() → 재출발", t is not None, "{} (중단부터 {:.1f}s)".format(
            self.ms(t), time.monotonic() - t0))

    # ------------------------------------------------------------ G6
    def g6_stm32_lost(self):
        self.scenario = "G6 STM32 응답 없음"
        self.wait(self.motors(40), 1.0)
        n0 = len(self.events)
        self.sim.kill()
        t = self.wait(lambda s: not s.stm32_alive(), 1.0)
        self.check("ecu_sim 종료 → ECU_STATUS 끊김 감지", t is not None, "{} (기준 300ms)".format(self.ms(t)))
        time.sleep(0.1)
        self.check("on_stm32_link(False) 콜백", ("link", False) in self.events[n0:])
        cmd = self.driver.last_command
        self.check("AutoDriver STOP 명령", cmd[2] == DriveMode.STOP, "{}".format(cmd))
        self.sim.start()
        t = self.wait(lambda s: s.stm32_alive(), 3.0)
        self.check("ecu_sim 재시작 → 링크 복구", t is not None, self.ms(t))
        t = self.wait(self.motors(40), 3.0)
        self.check("INIT → READY 뒤 재출발", t is not None, self.ms(t))


def write_report(path, rows, stats_md, gw_stats, rx_stats, log_name, started):
    passed = sum(1 for r in rows if r[2] == "PASS")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Jetson 게이트웨이 SIL 시험 결과 ({:%Y-%m-%d %H:%M})\n\n".format(started))
        f.write("- 구성: `jetson/gateway_py` 게이트웨이 + AutoDriver(20Hz) + `jetson/logger` 로거(별도 프로세스, fsync) "
                "↔ vcan0 ↔ `ecu_sim` (firmware SIL)\n")
        f.write("- 실행: `python3 jetson/tests/sil_gateway.py`\n")
        f.write("- 결과: {}/{} 통과\n".format(passed, len(rows)))
        f.write("- CAN 로그: `{}` (로거가 저장한 candump -L 형식)\n\n".format(log_name))
        f.write("| 시나리오 | 판정 항목 | 결과 | 측정값 |\n|---|---|---|---|\n")
        for scen, item, res, meas in rows:
            f.write("| {} | {} | {} | {} |\n".format(scen, item, res, meas))
        f.write("\n## 송신 주기 (로거 기록 기준, #65)\n\n")
        f.write("로거가 fsync로 디스크에 쓰는 동안 측정한 값입니다. 0x080·0x100은 Jetson 게이트웨이, 나머지는 ecu_sim이 보낸 것입니다. "
                "G4(판단 멈춤)·G5(송신 중단)·G6(ecu_sim 종료) 구간의 의도된 공백이 최대값에 포함됩니다.\n\n")
        f.write(stats_md + "\n")
        f.write("\n## 게이트웨이 통계\n\n")
        f.write("- 송신: {}\n".format(gw_stats))
        f.write("  - overruns·max_interval은 G5에서 일부러 송신을 멈춘 구간입니다.\n")
        f.write("- 수신 (메시지별 개수·카운터 손실·반복). G6에서 ecu_sim을 다시 켜면 카운터가 0부터 다시 시작하므로 손실 또는 반복 1이 정상입니다:\n")
        for name, s in sorted(rx_stats.items()):
            f.write("  - {}: {}개, 손실 {}, 반복 {}\n".format(name, s["count"], s["lost"], s["repeat"]))
    return passed, len(rows)


def main():
    ap = argparse.ArgumentParser(description="Jetson 게이트웨이 SIL 시험")
    ap.add_argument("--if", dest="ifname", default="vcan0")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "results", "sil"))
    args = ap.parse_args()
    utf8_stdio()

    sim_exe = os.path.join(ROOT, "firmware", "build", "sil", "ecu_sim")
    if not os.path.exists(sim_exe):
        print("ecu_sim 없음: cd firmware && cmake --preset sil && cmake --build --preset sil")
        return 2

    started = datetime.datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M")
    work = tempfile.mkdtemp(prefix="agv_gw_sil_")
    log_dir = os.path.join(work, "logs")

    logger = subprocess.Popen([sys.executable, os.path.join(JETSON, "logger", "agv_logger.py"),
                               "-c", args.ifname, "--dir", log_dir, "--flush-sec", "0.2", "--fsync"])
    sim = Sim(args.ifname, work)
    sim.start()

    scene = Scene()
    runner = None
    gw = CanGateway(channel=args.ifname)
    events = []
    gw.on_estop = lambda a, c: events.append(("estop", a, c))
    gw.on_stm32_link = lambda alive: events.append(("link", alive))
    driver = AutoDriver(gw, LineFollowPolicy(base_speed=40, kd=0.0),
                        StopSignHandler(gw, confirm_frames=3, hold_s=1.0, cooldown_s=3.0))
    gw.start()
    loop = DecisionLoop(driver, scene)
    runner = Runner(gw, driver, loop, scene, sim)
    runner.events = events
    try:
        for step in (runner.g1_normal, runner.g2_stop_sign, runner.g3_obstacle,
                     runner.g4_decision_hang, runner.g5_heartbeat, runner.g6_stm32_lost):
            print("==", step.__name__)
            step()
    finally:
        loop.close()
        gw.stop()
        sim.kill()
        logger.terminate()
        logger.wait(3)

    os.makedirs(args.out, exist_ok=True)
    log_name = "{}_gateway.log".format(stamp)
    with open(os.path.join(args.out, log_name), "w", encoding="utf-8") as out:
        for p in sorted(os.listdir(log_dir)):
            with open(os.path.join(log_dir, p), encoding="utf-8") as fp:
                shutil.copyfileobj(fp, out)

    times = cycle_stats.read_times([os.path.join(args.out, log_name)])
    lines = ["| ID | 기준 | 개수 | 평균 | 최소 | 최대 | 99% | 1.5배 초과 |", "|---|---|---|---|---|---|---|---|"]
    for fid in (0x080, 0x100, 0x200, 0x220, 0x300):
        s = cycle_stats.stats_for(times.get(fid, []), cycle_stats.NOMINAL_MS[fid])
        if s:
            lines.append("| 0x{:03X} | {}ms | {} | {:.1f}ms | {:.1f}ms | {:.1f}ms | {:.1f}ms | {} |".format(
                fid, s["nominal"], s["count"], s["mean"], s["min"], s["max"], s["p99"], s["late"]))

    report = os.path.join(args.out, "{}_gateway.md".format(stamp))
    passed, total = write_report(report, runner.rows, "\n".join(lines), gw.tx_stats.as_dict(),
                                 gw.state.stats(), log_name, started)
    print("\n결과 {}/{} 통과 → {}".format(passed, total, report))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
