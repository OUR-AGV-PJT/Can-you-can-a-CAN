#!/usr/bin/env python3
"""candump -L 로그의 메시지별 송신 주기 통계 (#65 하트비트 송신 지연 영향 시험)

    python3 jetson/logger/cycle_stats.py ~/agv_logs/agv_*.log
    python3 jetson/logger/cycle_stats.py run.log --ids 080,100 --markdown

출력: ID별 개수, 평균·최소·최대 간격, 99% 간격, 기준 주기의 1.5배를 넘은 횟수
"""
import argparse
import re
import sys

LINE_RE = re.compile(r"^\((\d+\.\d+)\)\s+(\S+)\s+([0-9A-Fa-f]+)#")

# DBC 주기 (ms)
NOMINAL_MS = {0x010: 10, 0x080: 20, 0x100: 20, 0x200: 20, 0x220: 50, 0x300: 100}


def read_times(paths):
    times = {}
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fp:
            for line in fp:
                m = LINE_RE.match(line)
                if m:
                    times.setdefault(int(m.group(3), 16), []).append(float(m.group(1)))
    for v in times.values():
        v.sort()
    return times


def percentile(sorted_vals, q):
    if not sorted_vals:
        return float("nan")
    idx = min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def stats_for(ts, nominal_ms=None):
    gaps = sorted((b - a) * 1000.0 for a, b in zip(ts, ts[1:]))
    if not gaps:
        return None
    late = sum(1 for g in gaps if nominal_ms and g > 1.5 * nominal_ms)
    return {"count": len(ts), "mean": sum(gaps) / len(gaps), "min": gaps[0], "max": gaps[-1],
            "p99": percentile(gaps, 0.99), "late": late, "nominal": nominal_ms}


def main(argv=None):
    ap = argparse.ArgumentParser(description="candump 로그 주기 통계")
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--ids", default=None, help="쉼표로 구분한 16진 ID (기본: 주기 메시지 전체)")
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args(argv)

    times = read_times(args.logs)
    # 0x010 ESTOP_STATUS는 비상정지 중에만 주기 송신이라 기본 목록에서 뺌
    ids = ([int(x, 16) for x in args.ids.split(",")] if args.ids
           else sorted(i for i in times if i in NOMINAL_MS and i != 0x010))
    rows = []
    for fid in ids:
        s = stats_for(times.get(fid, []), NOMINAL_MS.get(fid))
        if s:
            rows.append((fid, s))

    if args.markdown:
        print("| ID | 기준 | 개수 | 평균 | 최소 | 최대 | 99% | 1.5배 초과 |")
        print("|---|---|---|---|---|---|---|---|")
        fmt = "| 0x{:03X} | {} | {} | {:.1f}ms | {:.1f}ms | {:.1f}ms | {:.1f}ms | {} |"
    else:
        print("{:>6} {:>6} {:>7} {:>8} {:>8} {:>8} {:>8} {:>6}".format(
            "ID", "기준", "개수", "평균", "최소", "최대", "99%", "늦음"))
        fmt = "{:>#6x} {:>6} {:>7} {:>8.1f} {:>8.1f} {:>8.1f} {:>8.1f} {:>6}"
    for fid, s in rows:
        nominal = "{}ms".format(s["nominal"]) if s["nominal"] else "-"
        if args.markdown:
            print(fmt.format(fid, nominal, s["count"], s["mean"], s["min"], s["max"], s["p99"], s["late"]))
        else:
            print(fmt.format(fid, nominal, s["count"], s["mean"], s["min"], s["max"], s["p99"], s["late"]))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
