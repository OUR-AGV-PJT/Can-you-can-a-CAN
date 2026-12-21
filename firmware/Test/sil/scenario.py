#!/usr/bin/env python3
"""SIL 시나리오 시험 (#54, #68, #69): vcan0에서 Jetson 역할 + 센서·고장 주입 + 판정

시나리오
  S1 정상 주행          : DRIVE_CMD 50% LANE_KEEP → NORMAL, 모터 50/50
  S2 장애물 비상정지    : 거리 100mm 주입 → Jetson 처리 없이 ESTOP(장애물), 모터 0, 원인 해소 후에도
                         주행 명령만으로는 재출발 안 함 → STOP 명령으로 해제 → 다시 주행
  S3 하트비트 단절      : Jetson 송신 중단 → 200ms 뒤 ESTOP(하트비트), 모터 0, 진단 도구로 U0100 조회
                         → 송신 재개 + STOP 명령으로 복귀
  S4 기울기 이상        : 롤 40도 주입 → FAULT(기울기), 모터 0 → 수평 복귀 + 진단 도구로 삭제 → READY
  S5 센서 응답 없음     : IMU 응답 없음 주입 → FAULT, 진단 도구로 C1002 조회 → 복구 + 삭제 → READY
  S6 고장 기록 txt      : 진단 도구 log(0xBA)로 S3~S5 고장 기록을 txt에 저장, 위치·원인·측정값 확인, ecu_sim 직접 기록과 비교
  S7 진단 부하 (#12)    : 주행 중 진단 요청 300회를 2ms 간격으로 몰아 보냄 → 응답 300/300, 한 주기 64바이트 상한으로
                         나눠 처리, ESTOP_STATUS(10ms)·ECU_STATUS(100ms) 주기 유지, Os overrun 증가 없음(무부하 구간과 비교)
  S8 후진 출력 상한     : DRIVE_CMD -100% → MOTOR_STATUS -30/-30 (뒤쪽 센서가 없어 후진 상한으로 자름),
                         후진 + 조향 +40% → 뒤로 가는 바퀴만 상한, STOP 명령 → 모터 0·READY

준비: firmware/Test/sil/setup_vcan.sh (vcan0), cmake --build --preset sil (ecu_sim)
실행: python3 firmware/Test/sil/scenario.py [--out docs/results/sil] [--repeat N]
결과: <out>/<날짜>_scenarios.md (결과표), <out>/<날짜>_scenarios.log (candump -L 형식 CAN 로그)
"""
import argparse
import datetime
import math
import os
import select
import socket
import struct
import re
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "diag"))
import agv_diag  # noqa: E402

CAN_FMT = "=IB3x8s"
ECU_STATE = {0: "INIT", 1: "NORMAL", 2: "SAFE_STOP", 3: "FAULT"}
ESTOP_CAUSE = {0: "NONE", 1: "OBSTACLE", 2: "HEARTBEAT_TIMEOUT", 3: "STOP_REQUEST", 4: "TILT", 5: "COLLISION"}
MODE_STOP, MODE_LANE_KEEP = 0, 2
REVERSE_MAX_PCT = 30            # 후진 출력 상한 (firmware/Config/DriveCtrl_Cfg.h DRIVECTRL_REVERSE_MAX_PCT와 같음)

# S7 진단 부하 시험 (#12)
DIAG_LOAD_REQUESTS = 300        # 몰아 보낼 진단 요청 수
DIAG_LOAD_GAP_S = 0.002         # 요청 사이 간격 (Dcm 처리 속도 640B/s보다 훨씬 빠르게 보내 수신 버퍼를 쌓음)
DIAG_IDLE_S = 3.0               # 비교용 무부하 구간 길이 (부하 구간과 비슷하게)
DCM_RX_READ_MAX = 64            # 100ms 태스크 한 번에 처리하는 최대 수신 바이트 (firmware/Config/Dcm_Cfg.h와 같음)
DCM_PERIOD_S = 0.1              # Dcm_MainFunction 주기 (Os 100ms 태스크)
ESTOP_PERIOD_MS = 10.0          # ESTOP_STATUS 0x010 송신 주기 = 10ms 태스크 주기 (Com_Cfg.h)
ECU_PERIOD_MS = 100.0           # ECU_STATUS 0x300 송신 주기 (Com_Cfg.h)
PERIOD_MEAN_TOL = 0.05          # 평균 주기 허용 오차 (5%, 10ms 태스크가 밀리면 평균이 늘어남)
PERIOD_MAX_MS = 50.0            # ESTOP_STATUS 최대 간격 (PC 수신 지터 포함, 하트비트 타임아웃 200ms의 1/4)
OVERRUN_RE = re.compile(r"overrun=(\d+)\n")   # ecu_sim 1초 상태 줄의 Os 주기 넘김 횟수


def s8(b):
    return b - 256 if b > 127 else b


class Bus:
    """vcan0 송수신, 최신 ECU 상태 보관, candump -L 형식 기록"""

    def __init__(self, ifname, log_path):
        self.sock = socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        self.sock.bind((ifname,))
        self.sock.settimeout(0.1)
        self.ifname = ifname
        self.log = open(log_path, "w", encoding="utf-8")
        self.lock = threading.Lock()
        self.state = {"estop": None, "motor": None, "sensor": None, "ecu": None}
        self.events = []        # (시각, id, 해석값)
        self.running = True
        self.rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self.rx_thread.start()

    def _write_log(self, can_id, data):
        self.log.write(f"({time.time():.6f}) {self.ifname} {can_id:03X}#{data.hex().upper()}\n")

    def send(self, can_id, data):
        self.sock.send(struct.pack(CAN_FMT, can_id, len(data), data.ljust(8, b"\0")))
        with self.lock:
            self._write_log(can_id, data)

    def _decode(self, can_id, d):
        if can_id == 0x010:
            return "estop", {"active": d[0] & 1, "cause": (d[0] >> 1) & 7}
        if can_id == 0x200:
            return "motor", {"left": s8(d[0]), "right": s8(d[1])}
        if can_id == 0x220:
            return "sensor", {"dist": d[0] | (d[1] << 8),
                              "roll": struct.unpack("<h", d[2:4])[0], "pitch": struct.unpack("<h", d[4:6])[0]}
        if can_id == 0x300:
            return "ecu", {"state": d[0] & 0x0F, "dtc": d[1]}
        return None, None

    def _rx_loop(self):
        while self.running:
            try:
                raw = self.sock.recv(16)
            except socket.timeout:
                continue
            except OSError:
                break
            can_id, dlc, data = struct.unpack(CAN_FMT, raw)
            data = data[:dlc]
            key, value = self._decode(can_id & 0x7FF, data)
            with self.lock:
                self._write_log(can_id & 0x7FF, data)
                if key is not None:
                    self.state[key] = value
                    self.events.append((time.monotonic(), key, value))

    def get(self, key):
        with self.lock:
            return self.state[key]

    def close(self):
        self.running = False
        self.rx_thread.join(1.0)
        self.sock.close()
        self.log.close()


class Jetson:
    """20ms마다 하트비트·DRIVE_CMD 송신 (멈추기·명령 바꾸기 가능)"""

    def __init__(self, bus):
        self.bus = bus
        self.alive = True
        self.speed, self.steer, self.mode = 0, 0, MODE_STOP
        self.counter = 0
        self.stop_counter = 0
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        next_t = time.monotonic()
        while self.running:
            if self.alive:
                c = self.counter
                self.bus.send(0x080, bytes([c | (1 << 4)]))
                self.bus.send(0x100, bytes([self.speed & 0xFF, self.steer & 0xFF, self.mode | (c << 4), 0]))
                self.counter = (c + 1) & 0x0F
            next_t += 0.02
            time.sleep(max(0.0, next_t - time.monotonic()))

    def command(self, speed, steer, mode):
        self.speed, self.steer, self.mode = speed, steer, mode

    def stop_request(self, active, reason=1):
        self.bus.send(0x110, bytes([int(active) | (reason << 1) | (self.stop_counter << 4)]))
        self.stop_counter = (self.stop_counter + 1) & 0x0F

    def close(self):
        self.running = False
        self.thread.join(1.0)


class Runner:
    """시나리오 실행과 판정 기록"""

    def __init__(self, bus, jetson, sim_input, uart, sim_fault_log="", pc_fault_log="", sim_stdout=""):
        self.bus, self.jetson, self.sim_input, self.uart = bus, jetson, sim_input, uart
        self.sim_fault_log, self.pc_fault_log = sim_fault_log, pc_fault_log   # 고장 기록 txt (ecu_sim 직접, PC 도구)
        self.sim_stdout = sim_stdout    # ecu_sim 표준 출력 파일 (1초마다 overrun 값 출력)
        self.rows = []      # (시나리오, 판정 항목, 결과, 측정값)
        self.scenario = ""
        self.inject({})

    def inject(self, values):
        """SIL 입력 파일 갱신 (기본값: 거리 2000mm, 수평)"""
        merged = {"distance_mm": 2000, "roll_deci": 0, "pitch_deci": 0, "accel_scale_pct": 100,
                  "ultrasonic_fail": 0, "imu_fail": 0, "motor_drv_fail": 0}
        merged.update(values)
        tmp = self.sim_input + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for k, v in merged.items():
                f.write(f"{k}={v}\n")
        os.replace(tmp, self.sim_input)

    def check(self, item, ok, measured=""):
        self.rows.append((self.scenario, item, "PASS" if ok else "FAIL", measured))
        print(f"  [{'PASS' if ok else 'FAIL'}] {item} {measured}")
        return ok

    def wait_for(self, pred, timeout):
        """조건이 참이 될 때까지 기다리고 걸린 시간(ms)을 돌려줌, 시간 초과면 None"""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if pred():
                return (time.monotonic() - t0) * 1000.0
            time.sleep(0.005)
        return None

    def ecu(self):
        return self.bus.get("ecu") or {"state": -1, "dtc": -1}

    def estop(self):
        return self.bus.get("estop") or {"active": -1, "cause": -1}

    def motor(self):
        return self.bus.get("motor") or {"left": 99, "right": 99}

    def diag(self, args):
        """진단 도구 실행 결과 (반환 코드, 출력)"""
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "diag", "agv_diag.py")] + args
                              + ["--port", self.uart], capture_output=True, text=True, timeout=5)
        return proc.returncode, proc.stdout + proc.stderr

    def drive_normal(self):
        self.jetson.alive = True
        self.jetson.command(50, 0, MODE_LANE_KEEP)
        return self.wait_for(lambda: self.motor()["left"] == 50 and self.motor()["right"] == 50, 2.0)

    def release(self):
        """해제 명령(STOP) 후 READY(NORMAL, 비상정지 해제) 확인"""
        self.jetson.command(0, 0, MODE_STOP)
        return self.wait_for(lambda: self.ecu()["state"] == 1 and self.estop()["active"] == 0, 2.0)

    # ---------- 시나리오 ----------

    def s1_normal(self):
        self.scenario = "S1 정상 주행"
        t = self.wait_for(lambda: self.ecu()["state"] == 1, 3.0)
        self.check("부팅 후 NORMAL(READY)", t is not None)
        t = self.drive_normal()
        self.check("DRIVE_CMD 50% → 모터 50/50 (램프)", t is not None, f"{t:.0f}ms" if t else "")
        self.check("비상정지 비활성", self.estop()["active"] == 0)
        s = self.bus.get("sensor") or {}
        self.check("SENSOR_STATUS 거리 2000mm", s.get("dist") == 2000, f"{s.get('dist')}mm")

    def s2_obstacle(self):
        self.scenario = "S2 장애물 비상정지"
        self.drive_normal()
        self.inject({"distance_mm": 100})
        t = self.wait_for(lambda: self.estop()["active"] == 1 and self.motor()["left"] == 0, 1.0)
        self.check("거리 100mm → ESTOP·모터 0 (Jetson 처리 없음)", t is not None, f"{t:.0f}ms" if t else "")
        self.check("원인 OBSTACLE", self.estop()["cause"] == 1, ESTOP_CAUSE.get(self.estop()["cause"], "?"))
        t = self.wait_for(lambda: self.ecu()["state"] == 2, 0.3)
        self.check("ECU_STATUS SAFE_STOP (100ms 주기)", t is not None)
        self.inject({"distance_mm": 2000})
        time.sleep(0.5)
        self.check("원인 해소 + 주행 명령만으로는 재출발 안 함",
                   self.estop()["active"] == 1 and self.motor()["left"] == 0)
        t = self.release()
        self.check("STOP 명령(해제) → READY", t is not None, f"{t:.0f}ms" if t else "")
        t = self.drive_normal()
        self.check("다시 주행", t is not None)

    def s3_heartbeat(self):
        self.scenario = "S3 하트비트 단절"
        self.drive_normal()
        self.jetson.alive = False
        t = self.wait_for(lambda: self.estop()["active"] == 1 and self.motor()["left"] == 0, 1.0)
        self.check("송신 중단 → ESTOP·모터 0", t is not None and t >= 180, f"{t:.0f}ms (기준 200ms)" if t else "")
        self.check("원인 HEARTBEAT_TIMEOUT", self.estop()["cause"] == 2,
                   ESTOP_CAUSE.get(self.estop()["cause"], "?"))
        rc, out = self.diag(["read"])
        self.check("진단 도구로 U0100 조회", rc == 0 and "0xC10000" in out, out.strip().splitlines()[-1] if out else "")
        self.jetson.alive = True
        t = self.release()
        self.check("송신 재개 + STOP 명령 → READY", t is not None, f"{t:.0f}ms" if t else "")

    def s4_tilt(self):
        self.scenario = "S4 기울기 이상"
        self.drive_normal()
        self.inject({"roll_deci": 400})
        t = self.wait_for(lambda: self.ecu()["state"] == 3 and self.motor()["left"] == 0, 2.0)
        self.check("롤 40도 → FAULT·모터 0 (0.5초 지속 판단)", t is not None, f"{t:.0f}ms" if t else "")
        self.check("비상정지 원인 TILT", self.estop()["cause"] == 4, ESTOP_CAUSE.get(self.estop()["cause"], "?"))
        rc, out = self.diag(["clear"])
        self.check("기울어진 상태에서 삭제 거부 (NRC 0x22)", rc != 0 and "0x22" in out)
        self.inject({"roll_deci": 0})
        self.jetson.command(0, 0, MODE_STOP)
        time.sleep(0.8)
        self.check("수평 복귀만으로는 FAULT 유지", self.ecu()["state"] == 3)
        rc, out = self.diag(["clear"])
        self.check("진단 도구로 고장코드 삭제", rc == 0, out.strip())
        t = self.wait_for(lambda: self.ecu()["state"] == 1 and self.estop()["active"] == 0, 1.0)
        self.check("삭제 후 READY", t is not None)

    @staticmethod
    def _lines(path):
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [l.rstrip("\n") for l in f if l.strip()]

    @staticmethod
    def _measured(line, name):
        """기록 줄에서 '이름=값단위'의 숫자 (없으면 None)"""
        m = re.search(name + r"=(-?[0-9.]+)", line)
        return float(m.group(1)) if m else None

    def s6_fault_log(self):
        self.scenario = "S6 고장 기록 txt (#82)"
        before = len(self._lines(self.pc_fault_log))
        rc, out = self.diag(["log", "--out", self.pc_fault_log])
        pc = self._lines(self.pc_fault_log)[before:]
        self.check("진단 도구 log(0xBA)로 새 고장 기록을 txt에 저장", rc == 0 and len(pc) > 0, f"{len(pc)}줄")
        hb = [l for l in pc if "| U0100 | 발생 |" in l]
        age = self._measured(hb[-1], "하트비트경과") if hb else None
        self.check("U0100 발생: 위치·원인·하트비트 경과 기록", bool(hb) and "Jetson 통신(CAN) | 하트비트 끊김" in hb[-1]
                   and age is not None and age >= 180, f"하트비트경과 {age:.0f}ms" if age is not None else "")
        tilt = [l for l in pc if "| C1004 | 발생 |" in l]
        roll = self._measured(tilt[-1], "롤") if tilt else None
        self.check("C1004 발생: 기울어짐 순간의 롤 값 기록", roll is not None and abs(roll) >= 30, f"롤 {roll}deg" if roll is not None else "")
        self.check("고장 해소도 기록 (U0100·C1004·C1002 해소)",
                   all(any(f"| {c} | 해소 |" in l for l in pc) for c in ("U0100", "C1004", "C1002")))
        body = lambda l: l.split(" | ", 1)[1]  # noqa: E731  (PC 시각을 뺀 부분)
        sim = {body(l) for l in self._lines(self.sim_fault_log)}
        self.check("PC 도구 기록 = ecu_sim 직접 기록 (#85)", all(body(l) in sim for l in pc), f"ecu_sim {len(sim)}줄")
        rc, out = self.diag(["log", "--out", self.pc_fault_log])
        self.check("다시 읽으면 중복 없음", rc == 0 and "새 고장 기록 없음" in out)

    def s5_sensor(self):
        self.scenario = "S5 센서 응답 없음"
        self.inject({"imu_fail": 1})
        t = self.wait_for(lambda: self.ecu()["state"] == 3, 1.0)
        self.check("IMU 응답 없음 → FAULT", t is not None, f"{t:.0f}ms" if t else "")
        rc, out = self.diag(["read", "--mask", "0x01"])
        self.check("진단 도구로 C1002(현재 고장) 조회", rc == 0 and "0x500200" in out)
        self.check("ECU_STATUS 활성 고장 1개 이상", self.ecu()["dtc"] >= 1, f"{self.ecu()['dtc']}개")
        self.inject({})
        time.sleep(0.3)
        rc, out = self.diag(["clear"])
        self.check("복구 후 삭제", rc == 0, out.strip())
        t = self.wait_for(lambda: self.ecu()["state"] == 1, 1.0)
        self.check("READY 복귀", t is not None)

    # ---------- S7 진단 부하 (#12) ----------

    def sim_overrun(self, timeout=2.5):
        """이 호출 뒤에 ecu_sim이 새로 출력한 overrun 값 (1초 주기 출력, 시간 초과면 None)"""
        def values():
            try:
                with open(self.sim_stdout, encoding="utf-8", errors="replace") as f:
                    return [int(m.group(1)) for m in OVERRUN_RE.finditer(f.read())]
            except OSError:
                return []
        n0 = len(values())
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            v = values()
            if len(v) > n0:
                return v[-1]
            time.sleep(0.05)
        return None

    def period_stats(self, key, t0, t1):
        """t0~t1 사이에 받은 key 프레임의 개수, 평균 간격(ms), 최대 간격(ms) (2개 미만이면 None)"""
        with self.bus.lock:
            ts = [t for t, k, _ in self.bus.events if k == key and t0 <= t <= t1]
        if len(ts) < 2:
            return None
        gaps = [(b - a) * 1000.0 for a, b in zip(ts, ts[1:])]
        return {"count": len(ts), "mean": (ts[-1] - ts[0]) * 1000.0 / (len(ts) - 1), "max": max(gaps)}

    def diag_flood(self, count, gap_s):
        """진단 요청을 응답을 기다리지 않고 gap_s 간격으로 count개 보내고 응답을 모음
        → (보낸 (순번, SID) 목록, 받은 (시각, 순번, 데이터) 목록, 보낸 바이트 수)"""
        # reqs[i] : 번갈아 보낼 요청 (TesterPresent 7바이트 프레임, 고장코드 목록 8바이트 프레임)
        reqs = (bytes([0x3E, 0x00]), bytes([0x19, 0x02, 0xFF]))
        sent, got, nbytes = [], [], 0
        client = agv_diag.DiagClient(self.uart, 1.0)

        def pump(wait):
            ready, _, _ = select.select([client.fd], [], [], wait)
            if ready:
                now = time.monotonic()
                for seq, payload in client.parser.feed(os.read(client.fd, 4096)):
                    got.append((now, seq, payload))
        try:
            for i in range(count):
                req = reqs[i % len(reqs)]
                frame = agv_diag.build_frame(i & 0xFF, req)   # 이웃한 요청은 순번이 달라 재전송으로 보지 않음
                os.write(client.fd, frame)
                sent.append((i & 0xFF, req[0]))
                nbytes += len(frame)
                pump(gap_s)
            # 상한대로 처리하면 걸릴 시간의 2배 + 2초까지 남은 응답을 기다림
            deadline = time.monotonic() + 2.0 * math.ceil(nbytes / DCM_RX_READ_MAX) * DCM_PERIOD_S + 2.0
            while len(got) < count and time.monotonic() < deadline:
                pump(0.05)
        finally:
            client.close()
        return sent, got, nbytes

    def s7_diag_load(self):
        self.scenario = "S7 진단 부하 중 10ms 주기 (#12)"
        self.check("주행 시작 (모터 50/50)", self.drive_normal() is not None)

        # 비교용: 진단 요청 없는 구간의 주기·overrun
        o0 = self.sim_overrun()
        t0 = time.monotonic()
        time.sleep(DIAG_IDLE_S)
        t1 = time.monotonic()
        o1 = self.sim_overrun()
        idle = self.period_stats("estop", t0, t1)

        # 진단 요청을 몰아 보내는 구간
        t2 = time.monotonic()
        sent, got, nbytes = self.diag_flood(DIAG_LOAD_REQUESTS, DIAG_LOAD_GAP_S)
        t3 = time.monotonic()
        o2 = self.sim_overrun()
        load = self.period_stats("estop", t2, t3)
        ecu = self.period_stats("ecu", t2, t3)

        ok = (len(got) == len(sent) and [s for s, _ in sent] == [g[1] for g in got]
              and all(g[2][:1] == bytes([(sid + 0x40) & 0xFF]) for (_, sid), g in zip(sent, got)))
        self.check(f"진단 요청 {len(sent)}회 연속 → 모두 응답 (순번·서비스 일치)", ok,
                   f"응답 {len(got)}/{len(sent)}, 요청 {nbytes}B")

        # 한 주기 64바이트만 처리하면 nbytes를 최소 (주기 수 - 1) x 100ms에 걸쳐 나눠 처리함
        drain = (got[-1][0] - t2) if got else 0.0
        min_drain = (math.ceil(nbytes / DCM_RX_READ_MAX) - 1) * DCM_PERIOD_S * 0.9
        self.check(f"한 주기 {DCM_RX_READ_MAX}바이트 상한으로 나눠 처리", bool(got) and drain >= min_drain,
                   f"{drain:.2f}s (상한 기준 최소 {min_drain:.2f}s)")

        txt = lambda st: f"{st['mean']:.2f}ms/최대 {st['max']:.1f}ms" if st else "없음"  # noqa: E731
        self.check(f"ESTOP_STATUS(10ms 태스크) 평균 주기 {ESTOP_PERIOD_MS:.0f}ms ±{PERIOD_MEAN_TOL:.0%}",
                   load is not None and abs(load["mean"] - ESTOP_PERIOD_MS) <= ESTOP_PERIOD_MS * PERIOD_MEAN_TOL,
                   f"부하 {txt(load)} ({load['count'] if load else 0}개), 무부하 {txt(idle)}")
        self.check(f"ESTOP_STATUS 최대 간격 {PERIOD_MAX_MS:.0f}ms 이하",
                   load is not None and load["max"] <= PERIOD_MAX_MS, f"{load['max']:.1f}ms" if load else "")
        self.check(f"ECU_STATUS 평균 주기 {ECU_PERIOD_MS:.0f}ms ±{PERIOD_MEAN_TOL:.0%}",
                   ecu is not None and abs(ecu["mean"] - ECU_PERIOD_MS) <= ECU_PERIOD_MS * PERIOD_MEAN_TOL,
                   f"{ecu['mean']:.1f}ms ({ecu['count']}개)" if ecu else "")

        # 호스트 VM 일정 때문에 생기는 넘김은 무부하 구간에도 같이 생기므로, 부하 구간이 더 많지 않은지 비교
        if None in (o0, o1, o2):
            self.check("Os overrun 증가 없음 (무부하 구간 이하)", False, "ecu_sim 출력에서 overrun 값을 못 읽음")
        else:
            self.check("Os overrun 증가 없음 (무부하 구간 이하)", (o2 - o1) <= (o1 - o0),
                       f"부하 +{o2 - o1}회, 무부하 +{o1 - o0}회 (누적 {o2})")

        with self.bus.lock:
            estops = [v for t, k, v in self.bus.events if k == "estop" and t2 <= t <= t3]
        self.check("부하 중 하트비트 처리 유지 (비상정지 없음·모터 50/50)",
                   bool(estops) and all(v["active"] == 0 for v in estops)
                   and self.motor()["left"] == 50 and self.motor()["right"] == 50)
        self.jetson.command(0, 0, MODE_STOP)

    # ---------- S8 후진 출력 상한 ----------

    def s8_reverse_limit(self):
        self.scenario = "S8 후진 출력 상한"
        self.jetson.alive = True
        self.jetson.command(-100, 0, MODE_LANE_KEEP)
        t = self.wait_for(lambda: self.motor()["left"] == -REVERSE_MAX_PCT
                          and self.motor()["right"] == -REVERSE_MAX_PCT, 2.0)
        m = self.motor()
        self.check(f"DRIVE_CMD -100% → MOTOR_STATUS -{REVERSE_MAX_PCT}/-{REVERSE_MAX_PCT} (후진 상한)", t is not None,
                   f"{m['left']}/{m['right']}")
        time.sleep(0.2)
        m = self.motor()
        self.check("상한 아래로 더 내려가지 않음", m["left"] == -REVERSE_MAX_PCT and m["right"] == -REVERSE_MAX_PCT,
                   f"{m['left']}/{m['right']}")
        # 좌 = -30 + 20, 우 = -30 - 20 → -30으로 잘림
        self.jetson.command(-REVERSE_MAX_PCT, 40, MODE_LANE_KEEP)
        t = self.wait_for(lambda: self.motor()["left"] == -REVERSE_MAX_PCT + 20
                          and self.motor()["right"] == -REVERSE_MAX_PCT, 2.0)
        m = self.motor()
        self.check("후진 + 조향 +40% → 뒤로 가는 바퀴만 상한", t is not None, f"{m['left']}/{m['right']}")
        self.check("후진 중 비상정지 없음 (전방 2000mm)", self.estop()["active"] == 0)
        self.jetson.command(0, 0, MODE_STOP)
        t = self.wait_for(lambda: self.motor()["left"] == 0 and self.motor()["right"] == 0
                          and self.ecu()["state"] == 1, 2.0)
        self.check("STOP 명령 → 모터 0·READY", t is not None, f"{t:.0f}ms" if t else "")


def write_report(path, rows, log_name, started, repeat):
    total = len(rows)
    passed = sum(1 for r in rows if r[2] == "PASS")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# SIL 시나리오 시험 결과 ({started:%Y-%m-%d %H:%M})\n\n")
        f.write(f"- 환경: WSL Ubuntu, vcan0, ecu_sim (firmware/Test/sil/scenario.py, 반복 {repeat}회)\n")
        f.write(f"- 결과: {passed}/{total} 통과\n")
        f.write(f"- CAN 로그: `{log_name}` (candump -L 형식, `canplayer`로 재생 가능)\n\n")
        f.write("| 시나리오 | 판정 항목 | 결과 | 측정값 |\n|---|---|---|---|\n")
        for scen, item, res, meas in rows:
            f.write(f"| {scen} | {item} | {res} | {meas} |\n")
        fails = [r for r in rows if r[2] == "FAIL"]
        f.write("\n## 3주차 수정 목록\n\n")
        if fails:
            for scen, item, _, meas in fails:
                f.write(f"- [ ] {scen}: {item} ({meas})\n")
        else:
            f.write("- SIL에서 실패 항목 없음. 실차 시험(#76)에서 같은 스크립트로 다시 확인\n")
    return passed, total


def main():
    ap = argparse.ArgumentParser(description="SIL 시나리오 시험")
    ap.add_argument("--if", dest="ifname", default="vcan0")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "results", "sil"))
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()

    ecu_sim = os.path.join(ROOT, "firmware", "build", "sil", "ecu_sim")
    if not os.path.exists(ecu_sim):
        print("ecu_sim 없음: cmake --build --preset sil")
        return 2

    os.makedirs(args.out, exist_ok=True)
    started = datetime.datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M")
    log_name = f"{stamp}_scenarios.log"
    work = tempfile.mkdtemp(prefix="agv_sil_")
    sim_input = os.path.join(work, "sim_input")
    uart = os.path.join(work, "uart")
    sim_fault_log = os.path.join(args.out, f"{stamp}_fault_log_ecu_sim.txt")
    pc_fault_log = os.path.join(args.out, f"{stamp}_fault_log_pc_tool.txt")

    bus = Bus(args.ifname, os.path.join(args.out, log_name))
    jetson = Jetson(bus)
    sim_stdout = os.path.join(work, "ecu_sim.log")
    runner = Runner(bus, jetson, sim_input, uart, sim_fault_log, pc_fault_log, sim_stdout)
    env = dict(os.environ, ECU_CAN_IF=args.ifname, ECU_SIM_INPUT=sim_input, ECU_SIM_UART=uart,
               ECU_FAULT_LOG=sim_fault_log)
    sim_log = open(sim_stdout, "w")
    proc = subprocess.Popen([ecu_sim], env=env, stdout=sim_log, stderr=subprocess.STDOUT)

    try:
        for n in range(args.repeat):
            print(f"== 반복 {n + 1}/{args.repeat}")
            for step in (runner.s1_normal, runner.s2_obstacle, runner.s3_heartbeat, runner.s4_tilt, runner.s5_sensor,
                         runner.s6_fault_log, runner.s7_diag_load, runner.s8_reverse_limit):
                step()
    finally:
        proc.terminate()
        proc.wait(3)
        jetson.close()
        bus.close()
        sim_log.close()

    report = os.path.join(args.out, f"{stamp}_scenarios.md")
    passed, total = write_report(report, runner.rows, log_name, started, args.repeat)
    print(f"\n결과 {passed}/{total} 통과 → {report}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
