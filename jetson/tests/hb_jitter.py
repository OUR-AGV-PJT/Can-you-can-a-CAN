#!/usr/bin/env python3
"""하트비트 송신 주기 측정: 로거·부하가 게이트웨이 송신에 주는 영향 (#65)

게이트웨이(송신)와 로거(기록)를 각각 별도 프로세스로 띄우고, 로거가 남긴 candump 로그로
0x080·0x100 간격을 계산합니다. 조건별로 한 번씩 실행해 결과 표를 비교합니다.

    python3 jetson/tests/hb_jitter.py --seconds 10                          # 로거만 (1초마다 반영)
    python3 jetson/tests/hb_jitter.py --seconds 10 --fsync --flush-sec 0.05  # 로거가 자주 fsync
    python3 jetson/tests/hb_jitter.py --seconds 10 --fsync --flush-sec 0.05 --cpu 4 --disk
                                                                            # + CPU 바쁜 프로세스 4개 + 디스크 쓰기 부하
출력: 마크다운 표 한 줄 (조건, 개수, 평균, 최대, 99%, 1.5배 초과)
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JETSON = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(JETSON, "logger"))
import cycle_stats  # noqa: E402
sys.path.insert(0, os.path.join(JETSON, "gateway_py"))
from agv_can.textio import utf8_stdio  # noqa: E402

GATEWAY_CODE = """
import sys, time
sys.path.insert(0, {gw_path!r})
from agv_can import CanGateway, DriveMode
gw = CanGateway(channel={ch!r}, cmd_timeout=None)
gw.set_drive(30, 0, DriveMode.LANE_KEEP)
gw.start()
time.sleep({sec})
gw.stop()
print(gw.tx_stats.as_dict())
"""

CPU_CODE = "import time\nt=time.time()+{sec}\nwhile time.time()<t: pass\n"

DISK_CODE = """
import os, time
p = {path!r}
t = time.time() + {sec}
buf = os.urandom(1 << 20)
while time.time() < t:
    with open(p, 'wb') as f:
        for _ in range(32):
            f.write(buf)
        f.flush(); os.fsync(f.fileno())
os.remove(p)
"""


def main():
    ap = argparse.ArgumentParser(description="하트비트 송신 주기 측정")
    ap.add_argument("--if", dest="ifname", default="vcan0")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--flush-sec", type=float, default=1.0)
    ap.add_argument("--fsync", action="store_true")
    ap.add_argument("--cpu", type=int, default=0, help="CPU를 계속 쓰는 프로세스 수 (AI 추론 부하 흉내)")
    ap.add_argument("--disk", action="store_true", help="32MB씩 쓰고 fsync하는 부하")
    ap.add_argument("--label", default=None)
    args = ap.parse_args()
    utf8_stdio()

    work = tempfile.mkdtemp(prefix="agv_jitter_")
    log_dir = os.path.join(work, "logs")
    logger_cmd = [sys.executable, os.path.join(JETSON, "logger", "agv_logger.py"), "-c", args.ifname,
                  "--dir", log_dir, "--flush-sec", str(args.flush_sec)]
    if args.fsync:
        logger_cmd.append("--fsync")
    procs = [subprocess.Popen(logger_cmd)]
    load_sec = args.seconds + 1.0
    for _ in range(args.cpu):
        procs.append(subprocess.Popen([sys.executable, "-c", CPU_CODE.format(sec=load_sec)]))
    if args.disk:
        procs.append(subprocess.Popen([sys.executable, "-c",
                                       DISK_CODE.format(path=os.path.join(work, "stress.bin"), sec=load_sec)]))
    time.sleep(0.3)
    out = subprocess.run([sys.executable, "-c", GATEWAY_CODE.format(
        gw_path=os.path.join(JETSON, "gateway_py"), ch=args.ifname, sec=args.seconds)],
        stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
    for p in procs[1:]:
        p.wait()
    procs[0].terminate()
    procs[0].wait(3)

    logs = [os.path.join(log_dir, f) for f in sorted(os.listdir(log_dir))]
    times = cycle_stats.read_times(logs)
    label = args.label or "로거 flush {}s{}{}{}".format(
        args.flush_sec, " fsync" if args.fsync else "", " + CPU {}".format(args.cpu) if args.cpu else "",
        " + 디스크" if args.disk else "")
    for fid in (0x080, 0x100):
        s = cycle_stats.stats_for(times.get(fid, []), 20)
        print("| {} | 0x{:03X} | {} | {:.2f}ms | {:.2f}ms | {:.2f}ms | {} |".format(
            label, fid, s["count"], s["mean"], s["max"], s["p99"], s["late"]))
    sys.stderr.write("게이트웨이 송신 통계: {}\n".format(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
