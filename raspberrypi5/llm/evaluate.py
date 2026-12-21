"""명령 해석 평가 (#103)

eval_commands.jsonl의 문장을 해석해 정답과 비교하고, 결과를 마크다운 표로 냅니다.

    python3 llm/evaluate.py --rules-only                     # 키워드 정지 + 규칙만 (기준선, LLM 필요 없음)
    python3 llm/evaluate.py                                  # 실제 파이프라인: 키워드 → 규칙 → LLM
    python3 llm/evaluate.py --llm-only                       # 모든 문장을 LLM에만 보냄 (Modelfile 자체 평가)
    python3 llm/evaluate.py --llm-only --host http://192.168.0.50:11434 --repeat 3 --out llm/results/pc.md

지표
  - 형식 성공률: LLM 답에서 JSON을 꺼내 protocol.check_goal을 통과한 비율(--llm-only).
                 규칙·파이프라인은 "해석 결과를 낸 비율"(unknown이 아닌 답 + 정답이 unknown인데 unknown이라 한 경우)
  - 필드 정확도: action·color(목표 색)·slot·avoid(색 순서 무시) 4개 필드 중 맞은 비율
  - 완전 일치율: 4개 필드가 모두 맞은 비율
  - 응답 시간: 문장 하나 해석 시간(ms). 규칙은 1ms 미만, LLM은 Ollama 왕복 시간 포함
"""
import argparse
import json
import os
import platform
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # raspberrypi5/ → saypark_pi

from saypark_pi.command import LLM_PROMPT, Command, CommandParser, extract_json, from_json   # noqa: E402
from saypark_pi.llm_client import OllamaClient                                               # noqa: E402

FIELDS = ("action", "color", "slot", "avoid")


def load_cases(path):
    cases = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                cases.append(json.loads(line))
    return cases


def predicted(cmd):
    """Command → 비교용 dict (stop·unknown도 action으로 표시)"""
    if cmd.kind == "stop":
        return {"action": "stop", "color": None, "slot": None, "avoid": []}
    if cmd.kind == "unknown":
        return {"action": "unknown", "color": None, "slot": None, "avoid": []}
    return {"action": cmd.action, "color": cmd.color, "slot": cmd.slot, "avoid": list(cmd.avoid)}


def field_hits(pred, expect):
    return {
        "action": pred["action"] == expect["action"],
        "color": pred.get("color") == expect.get("color"),
        "slot": pred["slot"] == expect.get("slot"),
        "avoid": sorted(pred["avoid"]) == sorted(expect.get("avoid") or []),
    }


def run_llm_only(llm, text, prompt_mode):
    """LLM 하나만으로 해석. (Command, JSON 형식 성공 여부)"""
    prompt = LLM_PROMPT.format(text=text) if prompt_mode == "app" else text
    start = time.monotonic()
    try:
        reply = llm.generate(prompt)
    except Exception as error:
        cmd = Command("unknown", text=text, used_llm=True, error="LLM 실패: {}".format(error))
        cmd.parse_ms = round((time.monotonic() - start) * 1000, 1)
        return cmd, False, ""
    ms = round((time.monotonic() - start) * 1000, 1)
    try:
        obj = extract_json(reply)
    except ValueError:
        cmd = Command("unknown", text=text, used_llm=True, error="JSON 아님")
        cmd.parse_ms = ms
        return cmd, False, reply
    cmd = from_json(obj, text, "llm")
    cmd.parse_ms = ms
    valid = isinstance(obj, dict) and (cmd.kind != "unknown" or obj.get("action") == "unknown") and not cmd.error
    return cmd, valid, reply


def evaluate(cases, mode, llm=None, repeat=1, prompt_mode="app"):
    parser = CommandParser(llm if mode == "pipeline" else None)
    rows = []
    for case in cases:
        for r in range(repeat):
            reply = ""
            if mode == "llm-only":
                cmd, valid, reply = run_llm_only(llm, case["text"], prompt_mode)
            else:
                start = time.perf_counter()
                cmd = parser.parse(case["text"])
                cmd.parse_ms = (time.perf_counter() - start) * 1000      # 규칙은 0.1ms 미만이라 반올림하지 않음
                valid = cmd.kind != "unknown" or case["expect"]["action"] == "unknown"
            pred = predicted(cmd)
            hits = field_hits(pred, case["expect"])
            rows.append({"case": case, "round": r, "pred": pred, "hits": hits, "valid": valid,
                         "exact": all(hits.values()), "ms": cmd.parse_ms, "used_llm": cmd.used_llm,
                         "source": cmd.source, "reply": reply, "error": cmd.error})
    return rows


def summarize(rows, subset=None):
    sel = [r for r in rows if subset is None or r["case"].get("set") == subset]
    if not sel:
        return None
    n = len(sel)
    field_total = sum(sum(r["hits"].values()) for r in sel)
    ms = [r["ms"] for r in sel]
    return {"n": n, "valid": sum(r["valid"] for r in sel) / n, "field": field_total / (float(len(FIELDS)) * n),
            "exact": sum(r["exact"] for r in sel) / n, "avg_ms": sum(ms) / n, "max_ms": max(ms),
            "llm_calls": sum(r["used_llm"] for r in sel)}


def fmt_ms(ms):
    return "{:.1f}".format(ms) if ms >= 10 else "{:.3f}".format(ms)


def fmt_pred(p):
    out = p["action"]
    if p.get("color"):
        out += " " + p["color"]
    if p["slot"] is not None:
        out += " {}".format(p["slot"])
    if p["avoid"]:
        out += " -" + ",".join(p["avoid"])
    return out


def report(rows, mode, args, cases):
    lines = ["# 명령 해석 평가 결과 ({})".format(mode), ""]
    lines.append("- 일시: {}".format(datetime.now().strftime("%Y-%m-%d %H:%M")))
    lines.append("- 실행 환경: {} / Python {}".format(platform.platform(), platform.python_version()))
    lines.append("- 문장: {}개 (기본 {}개, 처음 보는 표현 {}개), 반복 {}회".format(
        len(cases), sum(c.get("set") == "basic" for c in cases), sum(c.get("set") == "unseen" for c in cases),
        args.repeat))
    if mode != "rules-only":
        lines.append("- LLM: {} @ {} (프롬프트 {})".format(args.model, args.host, args.prompt))
    lines += ["", "| 구분 | 문장 수 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(ms) | 최대 응답(ms) | LLM 호출 |",
              "|---|---|---|---|---|---|---|---|"]
    for name, subset in (("전체", None), ("기본", "basic"), ("처음 보는 표현", "unseen")):
        s = summarize(rows, subset)
        if s:
            lines.append("| {} | {} | {:.0%} | {:.0%} | {:.0%} | {} | {} | {} |".format(
                name, s["n"], s["valid"], s["field"], s["exact"], fmt_ms(s["avg_ms"]), fmt_ms(s["max_ms"]),
                s["llm_calls"]))
    lines += ["", "## 문장별", "", "| # | 구분 | 문장 | 정답 | 결과 | 일치 | 해석 | ms |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        c = r["case"]
        mark = "O" if r["exact"] else ("△" if any(r["hits"].values()) else "X")
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            c["id"], "기본" if c.get("set") == "basic" else "처음", c["text"], fmt_pred(c["expect"]),
            fmt_pred(r["pred"]), mark, r["source"] or "-", fmt_ms(r["ms"])))
    lines += ["", "- 일치: O 완전 일치, △ 일부 필드만 맞음, X 모두 틀림. 해석: keyword·rules·llm·remote·local"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="SayPark 명령 해석 평가")
    ap.add_argument("--cases", default=os.path.join(HERE, "eval_commands.jsonl"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--rules-only", action="store_true", help="키워드 정지 + 규칙만 (LLM 없이 기준선)")
    g.add_argument("--llm-only", action="store_true", help="모든 문장을 LLM에만 보냄")
    ap.add_argument("--host", default=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))
    ap.add_argument("--model", default=os.environ.get("LLM_MODEL", "agv-qwen3"))
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--num-predict", type=int, default=64)
    ap.add_argument("--prompt", choices=("app", "raw"), default="app",
                    help="app: command.py와 같은 프롬프트로 감쌈, raw: 문장만 보냄(Modelfile SYSTEM만 사용)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", help="결과 마크다운 저장 경로 (없으면 화면 출력만)")
    args = ap.parse_args(argv)

    cases = load_cases(args.cases)
    mode = "rules-only" if args.rules_only else ("llm-only" if args.llm_only else "pipeline")
    llm = None
    if mode != "rules-only":
        llm = OllamaClient(args.host, args.model, args.timeout, args.num_predict)
    rows = evaluate(cases, mode, llm, max(1, args.repeat), args.prompt)
    md = report(rows, mode, args, cases)
    sys.stdout.write(md)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
