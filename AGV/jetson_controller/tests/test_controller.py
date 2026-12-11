"""PC 검증: 모의 하드웨어(MockHardware)로 F1301~F1305 동작을 확인합니다.

실행: python tests/test_controller.py [로그 폴더]
pytest 없이 표준 라이브러리와 numpy만으로 동작합니다.
"""
import csv
import json
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agv13.config import load_config            # noqa: E402
from agv13.controller import AUTO, MANUAL, AgvController   # noqa: E402
from agv13.perception import stripe_position     # noqa: E402
from agv13.telemetry import Dashboard            # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("[{}] {} {}".format("PASS" if ok else "FAIL", name, detail))


def wait_until(pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def main(log_dir):
    cfg = load_config()
    cfg["log_dir"] = log_dir

    # --- 단위: 계기판 계산
    dash = Dashboard(cfg)
    d1 = dash.update(0.4, 0.2, now=0.0)
    d2 = dash.update(0.4, 0.2, now=1.0)
    check("계기판 속도", abs(d1["speed_mps"] - 0.3 * cfg["max_speed_mps"]) < 1e-3, str(d1))
    check("계기판 조향(우회전 +)", d1["steer"] > 0 and abs(d1["steer_deg"] - d1["steer"] * 45) < 0.1)
    check("계기판 누적 거리", abs(d2["distance_m"] - 0.3 * cfg["max_speed_mps"]) < 0.01, str(d2))

    agv = AgvController(cfg, hardware="mock", load_model=False)
    hw = agv.hw
    try:
        # --- 단위: 테이프 검출
        x = stripe_position(hw.frame(0.0))
        check("OpenCV 테이프 검출(중앙)", x is not None and abs(x) < 0.1, "x={}".format(x))

        check("초기 모드 수동·정지", agv.mode == MANUAL and agv.motors == (0.0, 0.0))

        # --- F1301 수동 제어 + 지속시간 후 자동 정지
        agv.set_pulse(0.3)
        agv.manual("go")
        moving = agv.motors
        check("수동 전진 명령 적용", moving[0] > 0 and moving[1] > 0, str(moving))
        stopped = wait_until(lambda: agv.motors == (0.0, 0.0), 1.0)
        check("지속시간 후 자동 정지", stopped)
        agv.manual("left")
        check("제자리 좌회전 부호", agv.motors[0] < 0 < agv.motors[1], str(agv.motors))
        agv.stop_motion()
        check("정지 버튼", agv.motors == (0.0, 0.0))

        # --- F1303 자동 제어 (OpenCV 경로, 모델 미로드 환경)
        check("모델 없으면 opencv로 전환", agv.method == "opencv")
        t0 = time.monotonic()
        agv.set_mode(AUTO)
        drove = wait_until(lambda: any(agv.motors), 1.5)
        check("자동 모드 즉시 주행 시작", drove, "{:.2f}s".format(time.monotonic() - t0))
        ignored = agv.manual("go") is None
        check("자동 모드에서 수동 버튼 무시", ignored)

        # 테이프가 오른쪽에 있으면 오른쪽으로 돌아야 함 (좌 > 우)
        hw.frame = lambda t: _tape_frame(cfg, 0.5)
        right_turn = wait_until(lambda: agv.motors[0] > agv.motors[1] > 0, 1.0)
        check("테이프 오른쪽 → 우회전", right_turn, str(agv.motors))

        # --- F1302 비동기: 자동 추론 도중 모드 전환
        inference = [t for t in agv.threads if t.name == "inference"][0]
        t0 = time.monotonic()
        agv.set_mode(MANUAL)
        check("추론 중 수동 전환 즉시 정지", agv.motors == (0.0, 0.0),
              "{:.1f}ms".format((time.monotonic() - t0) * 1000))
        check("모드 전환 후에도 추론 스레드 유지", inference.is_alive())
        time.sleep(0.3)
        check("수동 모드에서도 테이프 예측 갱신", agv.tape_x is not None and agv.mode == MANUAL)

        # 여러 스레드에서 동시에 명령을 보내도 상태가 깨지지 않는지
        errors = []

        def spam():
            try:
                for i in range(50):
                    agv.set_mode(AUTO if i % 2 else MANUAL)
                    agv.manual("go")
            except Exception as error:
                errors.append(error)
        workers = [threading.Thread(target=spam) for _ in range(4)]
        for t in workers:
            t.start()
        for t in workers:
            t.join()
        check("동시 명령 200회 예외 없음", not errors, str(errors[:1]))

        # --- 워치독: 자동 주행 중 영상 끊김 → 정지
        agv.set_mode(MANUAL)
        agv.set_mode(AUTO)
        wait_until(lambda: any(agv.motors), 1.5)
        hw.paused.set()
        t0 = time.monotonic()
        halted = wait_until(lambda: agv.motors == (0.0, 0.0), 1.5)
        check("영상 끊김 워치독 정지", halted, "{:.2f}s".format(time.monotonic() - t0))
        hw.paused.clear()

        # --- 비상정지
        agv.set_mode(MANUAL)
        agv.emergency(True)
        agv.manual("go")
        check("비상정지 중 명령 차단", agv.motors == (0.0, 0.0))
        agv.set_mode(AUTO)
        time.sleep(0.4)
        check("비상정지 중 자동 주행 차단", agv.motors == (0.0, 0.0))
        agv.set_mode(MANUAL)
        agv.emergency(False)

        snap = agv.snapshot()
        check("명령 이력 최대 15개", 0 < len(snap["history"]) <= cfg["history_size"], str(len(snap["history"])))
    finally:
        folder = agv.close()

    # --- F1304 로그 파일
    with open(os.path.join(folder, "telemetry.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(os.path.join(folder, "events.jsonl"), encoding="utf-8") as f:
        events = [json.loads(line) for line in f]
    with open(os.path.join(folder, "summary.json"), encoding="utf-8") as f:
        summary = json.load(f)
    check("telemetry.csv 기록", len(rows) > 20, "{}행".format(len(rows)))
    check("events.jsonl 기록", any(e["event"] == "command" for e in events) and
          any(e["event"] == "watchdog" for e in events), "{}건".format(len(events)))
    check("summary.json 행 수 일치", summary["rows"] == len(rows), str(summary))
    check("자동 주행 행에 opencv 출처 기록", any(r["mode"] == AUTO and r["source"] == "opencv" for r in rows))
    alive = [t.name for t in threading.enumerate() if t.name in ("inference", "control", "logger")]
    check("종료 후 작업 스레드 정리", not alive, str(alive))

    failed = [r for r in RESULTS if not r[1]]
    print("\n결과: {}/{} 통과, 로그: {}".format(len(RESULTS) - len(failed), len(RESULTS), folder))
    return 1 if failed else 0


def _tape_frame(cfg, x):
    import numpy as np
    w, h = cfg["camera_width"], cfg["camera_height"]
    img = np.full((h, w, 3), 190, dtype=np.uint8)
    c = int((x + 1) * w / 2)
    img[:, c - 10:c + 10] = 30
    return img


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pjt13-")
    sys.exit(main(out))
