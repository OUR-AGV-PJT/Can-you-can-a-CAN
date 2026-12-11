"""계기판 계산(F1305)과 로그 저장(F1304).

- Dashboard: 좌우 모터 출력으로 속도·조향값·조향각·누적 거리를 계산합니다.
- CommandLog: 강의의 commandData 형식 {time, cmd_string, arg_string, is_finish}으로 조작 이력을 남깁니다.
- SessionLogger: 별도 스레드가 큐를 비우며 CSV(telemetry.csv)와 JSON Lines(events.jsonl)에 씁니다.
  네트워크(MQTT)가 끊겨도 AGV 자체 로그가 남도록 하기 위한 것입니다.
"""
import csv
import datetime
import json
import math
import os
import queue
import threading
import time

try:
    import pytz
    KST = pytz.timezone("Asia/Seoul")
except ImportError:
    KST = datetime.timezone(datetime.timedelta(hours=9))


def now_text():
    return datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


class Dashboard(object):
    """모터 출력(-1~1)을 사람이 읽기 쉬운 값으로 바꿉니다.

    - 속도(m/s) = (좌+우)/2 × max_speed_mps  (max_speed_mps는 출력 1.0일 때 실측 속도로 보정)
    - 조향값(-1~1) = (좌-우)/(|좌|+|우|), 오른쪽 회전이 +
    - 조향각(°) = 조향값 × max_steer_deg (궤도형 차량이라 조향 바퀴가 없어 등가 각도로 표시)
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.distance = 0.0
        self.last = None

    def update(self, left, right, now=None):
        now = time.monotonic() if now is None else now
        speed = (left + right) / 2.0 * self.cfg["max_speed_mps"]
        total = abs(left) + abs(right)
        steer = (left - right) / total if total > 1e-6 else 0.0
        if self.last is not None:
            self.distance += abs(speed) * max(0.0, now - self.last)
        self.last = now
        return {
            "speed_mps": round(speed, 3),
            "steer": round(steer, 3),
            "steer_deg": round(steer * self.cfg["max_steer_deg"], 1),
            "distance_m": round(self.distance, 2),
        }


class CommandLog(object):
    def __init__(self, size):
        self.size = size
        self.items = []
        self.lock = threading.Lock()

    def add(self, cmd, arg, finish=1):
        data = {"time": now_text(), "cmd_string": cmd, "arg_string": arg, "is_finish": finish}
        with self.lock:
            self.items.append(data)
            self.items = self.items[-self.size:]
        return data

    def finish(self, data):
        with self.lock:
            data["is_finish"] = 0

    def lines(self):
        with self.lock:
            return ["{:2d} | {} | {:>8} | {:>4} | {}".format(
                i, d["time"], d["cmd_string"], d["arg_string"], d["is_finish"])
                for i, d in enumerate(self.items)]


TELEMETRY_FIELDS = ("time", "mode", "method", "source", "state", "left", "right",
                    "speed_mps", "steer", "steer_deg", "distance_m",
                    "pred_x", "pred_y", "pred_conf", "tape_x", "infer_ms", "fps")


class SessionLogger(object):
    def __init__(self, log_dir):
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
        self.folder = os.path.join(log_dir, "session-" + stamp)
        os.makedirs(self.folder)
        self.queue = queue.Queue()
        self.counts = {"telemetry": 0, "event": 0}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="logger", daemon=True)
        self._thread.start()

    def telemetry(self, row):
        self.queue.put(("telemetry", row))

    def event(self, kind, **data):
        data.update({"time": now_text(), "event": kind})
        self.queue.put(("event", data))

    def _run(self):
        csv_path = os.path.join(self.folder, "telemetry.csv")
        json_path = os.path.join(self.folder, "events.jsonl")
        with open(csv_path, "w", newline="", encoding="utf-8") as tf, \
                open(json_path, "w", encoding="utf-8") as ef:
            writer = csv.DictWriter(tf, fieldnames=TELEMETRY_FIELDS, extrasaction="ignore")
            writer.writeheader()
            last_flush = time.monotonic()
            while not (self._stop.is_set() and self.queue.empty()):
                try:
                    kind, data = self.queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                if kind == "telemetry":
                    writer.writerow(data)
                else:
                    ef.write(json.dumps(data, ensure_ascii=False) + "\n")
                self.counts[kind] += 1
                if time.monotonic() - last_flush > 0.5:   # 전원 차단에 대비해 0.5초마다 디스크에 반영
                    tf.flush()
                    ef.flush()
                    last_flush = time.monotonic()

    def close(self, summary):
        self._stop.set()
        self._thread.join(2.0)
        summary = dict(summary, rows=self.counts["telemetry"], events=self.counts["event"])
        with open(os.path.join(self.folder, "summary.json"), "w", encoding="utf-8") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=2)
        return self.folder


def finite_or_blank(value, digits=3):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return ""
    return round(value, digits)
