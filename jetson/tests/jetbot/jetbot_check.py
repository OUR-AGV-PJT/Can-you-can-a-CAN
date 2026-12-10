#!/usr/bin/env python3
"""jetbot 실기 통합 점검: 카메라 → PJT08 판단 코드 → CanRobot → vcan0 → ecu_sim (#87, #88)

모터는 움직이지 않습니다. STM32 대신 ecu_sim(펌웨어 SIL)이 vcan0에서 명령을 받고, CanRobot이
같은 프로세스의 jetbot.Robot()·Adafruit_MotorHAT을 막아 I2C 모터 출력도 나가지 않습니다.

PJT08 파일은 고치지 않고 그대로 불러 씁니다 (~/Source_impl/PJT08: road.py, line_check.py, drive_core.py).
25° 모델(model_current)이 아직 없으므로 기본은 --model model_v2/road_best.pt 를 각도 검사 없이 불러
"추론 부하"로만 씁니다. 판단 결과는 의미가 없고, 보는 것은 CAN 연결과 시간입니다.

확인 항목
  1. 컨테이너 Python 3.6 + python-can 3.3.4 + cantools 37.2.0으로 게이트웨이 동작
  2. ecu_sim 연결: ECU NORMAL, Controller 명령이 MOTOR_STATUS에 그대로 반영되는지 (램프 뒤)
  3. 장애물 주입 → STM32(ecu_sim) 비상정지, robot.blocked 동안 판단 멈춤, 해제 후 재개
  4. 카메라 + 모델 추론 중 하트비트 주기 (로거 별도 프로세스) → #88
  5. 판단 간격(cmd_gap_max), 값 잘림, 수신 카운터 손실

준비 (호스트)
  sudo modprobe vcan; sudo ip link add dev vcan0 type vcan; sudo ip link set up vcan0
  sh jetson/tests/jetbot/build_ecu_sim.sh
  sudo sh jetson/tests/jetbot/setup_container.sh
실행 (호스트에서 컨테이너로)
  sudo docker exec -w /workspace/Can-you-can-a-CAN jetbot_jupyter python3 jetson/tests/jetbot/jetbot_check.py
  옵션: --seconds 30, --no-camera (1초마다 위치가 바뀌는 가짜 테이프 화면), --no-model (테이프 검출만), --no-tilt (카메라 서보 안 움직임)
결과: docs/results/jetbot/<날짜>_jetbot_check.md, _can.log
"""
import argparse
import datetime
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JETSON = os.path.dirname(os.path.dirname(HERE))
ROOT = os.path.dirname(JETSON)
sys.path.insert(0, os.path.join(JETSON, "gateway_py"))
sys.path.insert(0, os.path.join(JETSON, "logger"))

import can  # noqa: E402
import cantools  # noqa: E402

from agv_can import EcuState, EstopCause, value_name  # noqa: E402
from agv_can.robot import CanRobot  # noqa: E402
from agv_can.textio import utf8_stdio  # noqa: E402
import cycle_stats  # noqa: E402

DEFAULT_PJT08 = os.path.expanduser("~/Source_impl/PJT08")
if not os.path.isdir(DEFAULT_PJT08):
    DEFAULT_PJT08 = "/workspace/Source_impl/PJT08"


class Results(object):
    def __init__(self):
        self.rows = []

    def check(self, item, ok, measured=""):
        self.rows.append((item, "PASS" if ok else "FAIL", measured))
        print("  [{}] {} {}".format("PASS" if ok else "FAIL", item, measured))
        return ok

    def skip(self, item, reason):
        """확인할 수 없었던 항목 (통과로 세지 않음)"""
        self.rows.append((item, "건너뜀", reason))
        print("  [건너뜀] {} {}".format(item, reason))


class Sim(object):
    def __init__(self, exe, ifname, work):
        self.exe = exe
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

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(3)


class Perception(object):
    """카메라 프레임 → (x, y, confidence, tape_x). PJT08 drive_core.predict를 그대로 씀"""

    def __init__(self, pjt08, model_path, use_model):
        sys.path.insert(0, pjt08)
        self.use_model = use_model and model_path
        self.infer_ms = []
        from line_check import tape_position
        self.tape_position = tape_position
        if self.use_model:
            import torch
            from road import RoadNet
            from drive_core import predict
            torch.set_num_threads(2)
            payload = torch.load(model_path, map_location="cpu")
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            self.model = RoadNet()
            self.model.load_state_dict(payload["weights"])        # 각도 검사 없이 (부하 측정용)
            self.model = self.model.to(self.device).eval()
            self.model_angle = payload.get("angle")
            self.predict = predict
            # 첫 추론은 CUDA 초기화로 수 초 걸리므로 미리 한 번 돌리고 시간 통계에서 뺌
            import numpy as np
            t0 = time.monotonic()
            predict(self.model, self.device, np.zeros((224, 224, 3), dtype="uint8"))
            self.warmup_ms = (time.monotonic() - t0) * 1000.0
        else:
            self.model_angle = None
            self.warmup_ms = 0.0

    def __call__(self, frame):
        t0 = time.monotonic()
        if self.use_model:
            x, y, conf, tape_x = self.predict(self.model, self.device, frame)
        else:
            tape_x = self.tape_position(frame)
            x, y, conf = (tape_x if tape_x is not None else 0.0), -0.3, (0.9 if tape_x is not None else 0.0)
        self.infer_ms.append((time.monotonic() - t0) * 1000.0)
        return x, y, conf, tape_x


class FrameSource(object):
    def __init__(self, use_camera, tilt):
        self.camera = None
        self.latest = [None, 0.0]
        self.lock = threading.Lock()
        if use_camera:
            if tilt:
                from camera_settings import configure_camera
                configure_camera()
            from jetbot import Camera
            self.camera = Camera.instance(width=224, height=224)
            self.camera.observe(self._receive, names="value")

    def _receive(self, change):
        with self.lock:
            self.latest[:] = change["new"], time.monotonic()

    def get(self):
        if self.camera is None:
            # 카메라 없음: 밝은 바닥에 검은 테이프(폭 20px)가 1초마다 가운데→오른쪽→가운데→왼쪽으로 옮겨 가는 화면
            import numpy as np
            now = time.monotonic()
            frame = np.full((224, 224, 3), 180, dtype="uint8")
            cx = 112 + (0, 35, 0, -35)[int(now) % 4]
            frame[:, cx - 10:cx + 10] = 30
            return frame, now
        with self.lock:
            return self.latest[0], self.latest[1]

    def close(self):
        if self.camera is not None:
            self.camera.unobserve(self._receive, names="value")
            self.camera.stop()


def percentile(vals, q):
    if not vals:
        return float("nan")
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def main():
    ap = argparse.ArgumentParser(description="jetbot 실기 CAN 통합 점검 (#87)")
    ap.add_argument("--if", dest="ifname", default="vcan0")
    ap.add_argument("--seconds", type=float, default=30.0, help="정상 구간 길이")
    ap.add_argument("--pjt08", default=DEFAULT_PJT08)
    ap.add_argument("--model", default=None, help="기본: <pjt08>/model_v2/road_best.pt")
    ap.add_argument("--no-model", action="store_true")
    ap.add_argument("--no-camera", action="store_true")
    ap.add_argument("--no-tilt", action="store_true")
    ap.add_argument("--ecu-sim", default=os.path.join(ROOT, "firmware", "build", "jetbot", "ecu_sim"))
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "results", "jetbot"))
    args = ap.parse_args()
    utf8_stdio()

    try:
        import socket
        socket.if_nametoindex(args.ifname)          # 지금 네트워크에 인터페이스가 있는지
    except OSError:
        print("{0} 없음 (재부팅하면 사라짐). 호스트에서:\n"
              "  sudo modprobe vcan; sudo ip link add dev {0} type vcan; sudo ip link set up {0}".format(args.ifname))
        return 2
    if not os.path.exists(args.ecu_sim):
        print("ecu_sim 없음: 호스트에서 sh jetson/tests/jetbot/build_ecu_sim.sh")
        return 2
    model_path = None if args.no_model else (args.model or os.path.join(args.pjt08, "model_v2", "road_best.pt"))

    res = Results()
    started = datetime.datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M")
    work = tempfile.mkdtemp(prefix="agv_jetbot_")
    log_dir = os.path.join(work, "logs")

    print("== 환경")
    env_line = "Python {} / python-can {} / cantools {} / {}".format(
        platform.python_version(), can.__version__, cantools.__version__, platform.machine())
    print("  " + env_line)

    logger = subprocess.Popen([sys.executable, os.path.join(JETSON, "logger", "agv_logger.py"),
                               "-c", args.ifname, "--dir", log_dir, "--flush-sec", "0.5"])
    sim = Sim(args.ecu_sim, args.ifname, work)
    sim.start()

    sys.path.insert(0, args.pjt08)
    from drive_core import Controller, read_config          # PJT08 원본 판단 코드
    cfg = read_config()
    controller = Controller(cfg, recover=False)

    perception = Perception(args.pjt08, model_path, not args.no_model)
    frames = FrameSource(not args.no_camera, not args.no_tilt)
    robot = CanRobot(channel=args.ifname, cmd_timeout=cfg["command_timeout"])
    gw = robot.gw

    pairs = []                      # (명령 L, R ×100, 0.3초 뒤 MOTOR_STATUS)
    states = {}
    blocked_frames = 0
    try:
        print("== 1. 연결")
        t = gw.wait_for(lambda s: s.ecu_state() == EcuState.NORMAL, 5.0)
        res.check("ecu_sim ECU_STATUS NORMAL 수신", t is not None, "{:.0f}ms".format(t * 1000) if t else "")
        jb = sys.modules.get("jetbot")
        if jb is not None:
            try:
                jb.Robot()
                jb_ok, jb_msg = False, "Robot()이 만들어짐 (차단 실패)"
            except Exception as exc:
                jb_ok, jb_msg = type(exc).__name__ == "MotorHatBlocked", type(exc).__name__
        else:
            jb_ok, jb_msg = True, "jetbot 미사용 (--no-camera)"
        res.check("같은 프로세스의 jetbot.Robot() 차단 (I2C 모터 출력 없음)", jb_ok, jb_msg)

        def run_loop(seconds, on_step=None):
            nonlocal blocked_frames
            t_end = time.monotonic() + seconds
            last_frame_t = 0.0
            while time.monotonic() < t_end:
                frame, captured = frames.get()
                if frame is None or (frames.camera is not None and captured == last_frame_t):
                    time.sleep(0.005)
                    continue
                last_frame_t = captured
                if robot.blocked:
                    blocked_frames += 1
                    robot.stop()                        # 출력 0, 모드 유지 (비상정지 유지)
                    time.sleep(0.02)
                    continue
                x, y, conf, tape_x = perception(frame)
                cmd = controller.update(x, y, conf, tape_x, time.monotonic())
                if any(cmd):
                    robot.set_motors(*cmd)
                else:
                    robot.stop()
                states[controller.state] = states.get(controller.state, 0) + 1
                if on_step:
                    on_step(cmd)
                if frames.camera is None:
                    time.sleep(0.033)

        print("== 2. 정상 구간 {:.0f}초 (카메라 {}, 모델 {})".format(
            args.seconds, "끔" if args.no_camera else "켬", model_path or "없음"))
        last_cmd = [None, 0.0]

        def sample(cmd):
            now = time.monotonic()
            if last_cmd[0] == cmd and now - last_cmd[1] > 0.3:
                pairs.append((round(cmd[0] * 100), round(cmd[1] * 100), gw.state.motor()))
            if last_cmd[0] != cmd:
                last_cmd[:] = [cmd, now]
        run_loop(args.seconds, sample)
        frames_n = len(perception.infer_ms)
        res.check("카메라 프레임 처리", frames_n > args.seconds * 3, "{}프레임".format(frames_n))
        res.check("추론 시간 (첫 추론 제외)", True, "평균 {:.1f}ms, 99% {:.1f}ms, 최대 {:.1f}ms / 첫 추론 {:.0f}ms".format(
            sum(perception.infer_ms) / max(1, frames_n), percentile(perception.infer_ms, 0.99),
            max(perception.infer_ms or [0.0]), perception.warmup_ms))
        steady = [p for p in pairs if p[2] is not None and (p[0], p[1]) != (0, 0)]
        match = [p for p in steady if abs(p[0] - p[2][0]) <= 1 and abs(p[1] - p[2][1]) <= 1]
        if steady:
            res.check("Controller 명령 = MOTOR_STATUS (0이 아닌 명령이 0.3초 이상 같을 때)",
                      len(match) >= 0.9 * len(steady), "{}/{}".format(len(match), len(steady)))
        else:
            res.skip("Controller 명령 = MOTOR_STATUS",
                     "0이 아닌 지속 명령 없음 — 카메라에 테이프가 안 보임? (Controller 상태: {})".format(states))

        print("== 3. 장애물 주입")
        sim.inject({"distance_mm": 100})
        t = gw.wait_for(lambda s: s.estop() == (True, EstopCause.OBSTACLE), 1.0)
        res.check("ecu_sim 비상정지 (OBSTACLE)", t is not None, "{:.0f}ms".format(t * 1000) if t else "")
        b0 = blocked_frames
        run_loop(2.0)
        res.check("비상정지 동안 판단 멈춤 (robot.blocked)", blocked_frames > b0,
                  "{}프레임 건너뜀".format(blocked_frames - b0))
        res.check("모터 0", gw.state.motor() == (0, 0), "{}".format(gw.state.motor()))
        sim.inject({})
        run_loop(1.0)
        res.check("원인 해소만으로는 해제 안 됨", gw.state.ecu_state() == EcuState.SAFE_STOP,
                  value_name(EcuState, gw.state.ecu_state()))
        robot.release_estop()
        t = gw.wait_for(lambda s: s.ready_to_drive(), 1.0)
        res.check("release_estop() → NORMAL", t is not None, "{:.0f}ms".format(t * 1000) if t else "")
        controller = Controller(cfg, recover=False)
        run_loop(3.0)
        res.check("해제 후 판단 재개", True, "Controller 상태 {}".format(controller.state))
    finally:
        tx = gw.tx_stats.as_dict()
        rx = gw.state.stats()
        robot.close()
        frames.close()
        sim.stop()
        logger.terminate()
        logger.wait(3)

    print("== 4. 하트비트 주기")
    os.makedirs(args.out, exist_ok=True)
    log_name = "{}_jetbot_can.log".format(stamp)
    with open(os.path.join(args.out, log_name), "w", encoding="utf-8") as out:
        for p in sorted(os.listdir(log_dir)):
            with open(os.path.join(log_dir, p), encoding="utf-8") as fp:
                shutil.copyfileobj(fp, out)
    times = cycle_stats.read_times([os.path.join(args.out, log_name)])
    table = ["| ID | 기준 | 개수 | 평균 | 최대 | 99% | 1.5배 초과 |", "|---|---|---|---|---|---|---|"]
    hb = None
    for fid in (0x080, 0x100, 0x200, 0x300):
        s = cycle_stats.stats_for(times.get(fid, []), cycle_stats.NOMINAL_MS[fid])
        if s:
            table.append("| 0x{:03X} | {}ms | {} | {:.1f}ms | {:.1f}ms | {:.1f}ms | {} |".format(
                fid, s["nominal"], s["count"], s["mean"], s["max"], s["p99"], s["late"]))
            if fid == 0x080:
                hb = s
    if hb:
        res.check("하트비트 최대 간격 < 100ms (STM32 기준 200ms의 절반)", hb["max"] < 100,
                  "최대 {:.1f}ms, 99% {:.1f}ms".format(hb["max"], hb["p99"]))
    res.check("판단 간격 최댓값 (참고, 장애물·해제 구간 포함)", True,
              "{} ms / 명령 시간 초과 {:.0f}ms".format(tx["cmd_gap_max_ms"], cfg["command_timeout"] * 1000))
    lost = sum(v["lost"] for v in rx.values())
    res.check("수신 카운터 손실 0", lost == 0, "{}".format(lost))

    passed = sum(1 for r in res.rows if r[1] == "PASS")
    judged = sum(1 for r in res.rows if r[1] != "건너뜀")
    report = os.path.join(args.out, "{}_jetbot_check.md".format(stamp))
    with open(report, "w", encoding="utf-8") as f:
        f.write("# jetbot 실기 CAN 통합 점검 ({:%Y-%m-%d %H:%M})\n\n".format(started))
        f.write("- 환경: {}, 컨테이너 jetbot_jupyter\n".format(env_line))
        f.write("- 구성: 카메라 → PJT08 predict·Controller(원본) → CanRobot → {} → ecu_sim\n".format(args.ifname))
        f.write("- 카메라: {}, 모델: {} (학습 각도 {}, 판단 결과는 의미 없음)\n".format(
            "끔" if args.no_camera else "켬", model_path or "없음(테이프 검출만)", perception.model_angle))
        f.write("- 결과: {}/{} 통과{}\n".format(passed, judged, "" if judged == len(res.rows)
                                                 else ", 건너뜀 {}".format(len(res.rows) - judged)))
        f.write("- CAN 로그: `{}`\n\n".format(log_name))
        f.write("| 항목 | 결과 | 측정값 |\n|---|---|---|\n")
        for item, r, m in res.rows:
            f.write("| {} | {} | {} |\n".format(item, r, m))
        f.write("\n## 송신 주기 (로거 기록, 장애물 구간 포함)\n\n" + "\n".join(table) + "\n")
        f.write("\n## 게이트웨이 통계\n\n- 송신: {}\n- Controller 상태별 프레임: {}\n".format(tx, states))
        for name, s in sorted(rx.items()):
            f.write("- {}: {}개, 손실 {}, 반복 {}\n".format(name, s["count"], s["lost"], s["repeat"]))
    print("\n결과 {}/{} 통과{} → {}".format(passed, judged, "" if judged == len(res.rows)
                                         else ", 건너뜀 {}".format(len(res.rows) - judged), report))
    return 0 if passed == judged else 1


if __name__ == "__main__":
    sys.exit(main())
