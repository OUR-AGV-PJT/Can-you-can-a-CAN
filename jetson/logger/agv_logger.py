#!/usr/bin/env python3
"""주행 로그 저장 (README F11, #64, #65)

게이트웨이와 **다른 프로세스**로 실행해, 디스크 쓰기 지연이 하트비트·명령 송신을 막지 않게 합니다.
SocketCAN은 같은 컴퓨터의 다른 소켓이 보낸 프레임도 돌려주므로(loopback), 게이트웨이가 보낸
0x080·0x100도 함께 기록됩니다.

파일 형식: candump -L 과 같음 → canplayer로 재생, cantools decode로 해석 가능
    (1733800000.123456) can0 100#32EC7200

용량 관리
    --max-file-mb 크기를 넘으면 새 파일로 나눕니다.
    --max-total-mb 전체 크기를 넘으면 오래된 파일부터 지웁니다(지금 쓰는 파일은 지우지 않음).
    --flush-sec 마다 디스크에 반영합니다. 전원이 갑자기 꺼지면 마지막 반영 뒤의 로그는 잃을 수 있습니다.

사용
    python3 jetson/logger/agv_logger.py -c can0 --dir ~/agv_logs
    python3 jetson/logger/agv_logger.py -c vcan0 --dir /tmp/agv_logs --max-file-mb 1 --max-total-mb 5
"""
import argparse
import glob
import io
import os
import signal
import sys
import time

import can

FILE_PREFIX = "agv_"
FILE_SUFFIX = ".log"


def format_line(msg, ifname):
    """candump -L 한 줄"""
    ts = msg.timestamp if msg.timestamp else time.time()
    if msg.is_extended_id:
        can_id = "{:08X}".format(msg.arbitration_id)
    else:
        can_id = "{:03X}".format(msg.arbitration_id)
    if msg.is_remote_frame:
        body = "R"
    else:
        body = bytes(msg.data).hex().upper()
    return "({:.6f}) {} {}#{}\n".format(ts, ifname, can_id, body)


class RotatingLog(object):
    """크기로 나누고 전체 용량을 지키는 로그 파일"""

    def __init__(self, directory, max_file_bytes, max_total_bytes, flush_sec=1.0, fsync=False):
        self.dir = directory
        self.max_file = max_file_bytes
        self.max_total = max_total_bytes
        self.flush_sec = flush_sec
        self.fsync = fsync
        self.fp = None
        self.path = None
        self.size = 0
        self.lines = 0
        self.deleted = []
        self._seq = 0
        self._last_flush = time.monotonic()
        if not os.path.isdir(directory):
            os.makedirs(directory)

    def _new_path(self):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        while True:
            self._seq += 1
            path = os.path.join(self.dir, "{}{}_{:03d}{}".format(FILE_PREFIX, stamp, self._seq, FILE_SUFFIX))
            if not os.path.exists(path):
                return path

    def _open_new(self):
        self.close()
        self.path = self._new_path()
        self.fp = open(self.path, "w", encoding="utf-8")
        self.size = 0
        self.enforce_total()

    def files(self):
        """이 로거가 만든 파일들 (오래된 순)"""
        paths = glob.glob(os.path.join(self.dir, FILE_PREFIX + "*" + FILE_SUFFIX))
        return sorted(paths, key=lambda p: (os.path.getmtime(p), p))

    def total_bytes(self):
        total = 0
        for p in self.files():
            try:
                total += os.path.getsize(p)
            except OSError:
                pass
        return total

    def enforce_total(self):
        """전체 용량 상한: 오래된 파일부터 삭제 (지금 쓰는 파일 제외)"""
        files = [p for p in self.files() if p != self.path]
        total = self.total_bytes()
        while total > self.max_total and files:
            victim = files.pop(0)
            try:
                size = os.path.getsize(victim)
                os.remove(victim)
                total -= size
                self.deleted.append(victim)
            except OSError:
                break

    def write(self, line):
        if self.fp is None or self.size >= self.max_file:
            self._open_new()
        self.fp.write(line)
        self.size += len(line)
        self.lines += 1
        now = time.monotonic()
        if now - self._last_flush >= self.flush_sec:
            self.flush()
            self._last_flush = now
            if self.total_bytes() > self.max_total:
                self.enforce_total()

    def flush(self):
        if self.fp is not None:
            self.fp.flush()
            if self.fsync:
                os.fsync(self.fp.fileno())

    def close(self):
        if self.fp is not None:
            self.flush()
            self.fp.close()
            self.fp = None


def open_bus(channel, interface):
    try:
        return can.Bus(channel=channel, interface=interface)
    except TypeError:
        return can.Bus(channel=channel, bustype=interface)


def run(args, stop_flag):
    bus = open_bus(args.channel, args.interface)
    out = RotatingLog(args.dir, int(args.max_file_mb * 1024 * 1024), int(args.max_total_mb * 1024 * 1024),
                      args.flush_sec, args.fsync)
    ifname = args.name or args.channel
    t_end = None if args.duration is None else time.monotonic() + args.duration
    try:
        while not stop_flag[0] and (t_end is None or time.monotonic() < t_end):
            msg = bus.recv(0.1)
            if msg is None or msg.is_error_frame:
                continue
            out.write(format_line(msg, ifname))
    finally:
        out.close()
        bus.shutdown()
    sys.stderr.write("기록 {}줄, 마지막 파일 {}, 삭제 {}개\n".format(out.lines, out.path, len(out.deleted)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="CAN 주행 로그 저장 (candump -L 형식)")
    ap.add_argument("-c", "--channel", default="vcan0")
    ap.add_argument("-i", "--interface", default="socketcan")
    ap.add_argument("--name", default=None, help="로그에 적을 인터페이스 이름 (기본: channel)")
    ap.add_argument("--dir", default=os.path.expanduser("~/agv_logs"))
    ap.add_argument("--max-file-mb", type=float, default=10.0)
    ap.add_argument("--max-total-mb", type=float, default=500.0)
    ap.add_argument("--flush-sec", type=float, default=1.0)
    ap.add_argument("--fsync", action="store_true", help="반영할 때 fsync까지 (SD카드 수명과 맞바꿈)")
    ap.add_argument("--duration", type=float, default=None, help="초 (시험용)")
    args = ap.parse_args(argv)
    if (getattr(sys.stderr, "encoding", "") or "").lower().replace("-", "") != "utf8":
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True)

    stop_flag = [False]

    def _stop(signum, frame):
        stop_flag[0] = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    return run(args, stop_flag)


if __name__ == "__main__":
    sys.exit(main())
