"""평가 세트·평가 스크립트 시험 (#103)"""
import json
import os
import sys

import pytest

from fake_ollama import FakeOllama
from saypark_pi import protocol

LLM_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "llm")
sys.path.insert(0, LLM_DIR)
import evaluate  # noqa: E402

CASES = evaluate.load_cases(os.path.join(LLM_DIR, "eval_commands.jsonl"))


def test_eval_set_size_and_answers_are_valid():
    assert len(CASES) >= 30
    assert sum(c["set"] == "unseen" for c in CASES) >= 10
    assert len({c["id"] for c in CASES}) == len(CASES)
    for c in CASES:
        e = c["expect"]
        assert set(e) == {"action", "color", "slot", "avoid"}
        if e["action"] in ("stop", "unknown"):
            assert e["color"] is None and e["slot"] is None and e["avoid"] == []
        else:
            protocol.check_goal(e)          # 정답 자체가 프로토콜에 맞아야 함


def test_rules_only_baseline_basic_set_all_correct():
    rows = evaluate.evaluate(CASES, "rules-only")
    basic = evaluate.summarize(rows, "basic")
    assert basic["exact"] == 1.0 and basic["llm_calls"] == 0
    assert evaluate.summarize(rows)["n"] == len(CASES)


def test_llm_only_with_fake_server_counts_json_and_fields():
    cases = [{"id": 1, "text": "셋째 자리에 넣어 줘", "expect": {"action": "park", "color": None, "slot": 3, "avoid": []},
              "set": "unseen"},
             {"id": 2, "text": "브레이크!", "expect": {"action": "stop", "color": None, "slot": None, "avoid": []},
              "set": "unseen"}]
    with FakeOllama(reply='답: {"action": "park", "slot": 3, "avoid": []}') as srv:
        llm = evaluate.OllamaClient(srv.url, "agv-qwen3", 5)
        rows = evaluate.evaluate(cases, "llm-only", llm)
    s = evaluate.summarize(rows)
    assert s["valid"] == 1.0 and s["exact"] == 0.5 and s["llm_calls"] == 2
    assert s["field"] == pytest.approx(6 / 8.0)     # 두 번째 문장은 action·slot 틀림, color·avoid만 맞음


def test_llm_only_bad_json_is_format_failure():
    with FakeOllama(reply="모르겠습니다") as srv:
        rows = evaluate.evaluate(CASES[:1], "llm-only", evaluate.OllamaClient(srv.url, "m", 5))
    assert rows[0]["valid"] is False and rows[0]["pred"]["action"] == "unknown"


def test_report_markdown(tmp_path):
    out = tmp_path / "r.md"
    assert evaluate.main(["--rules-only", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "| 전체 | {} |".format(len(CASES)) in text and "처음 보는 표현" in text


def test_modelfile_settings():
    with open(os.path.join(LLM_DIR, "Modelfile"), encoding="utf-8") as f:
        text = f.read()
    assert "FROM qwen3:1.7b" in text
    assert "PARAMETER temperature 0.1" in text and "PARAMETER num_predict 64" in text
    for word in ("park", "go", "avoid", "stop", "resume", "status", "color",
                 "red", "orange", "yellow", "green", "blue", "purple"):
        assert word in text
    shots = [json.loads(line.split(" ", 2)[2].strip('"')) for line in text.splitlines()
             if line.startswith("MESSAGE assistant")]
    assert len(shots) >= 7
    texts = {c["text"] for c in CASES}
    users = [line.split(" ", 2)[2].strip('"') for line in text.splitlines() if line.startswith("MESSAGE user")]
    assert not texts & set(users), "few-shot 문장이 평가 세트와 겹치면 안 됨"


def test_color_goal_cases_in_eval_set():
    colors = {c["expect"]["color"] for c in CASES if c["expect"]["action"] == "park"}
    assert "orange" in colors and len(colors - {None}) >= 4
    for c in CASES:
        if c["expect"]["action"] == "park" and c["expect"]["color"] is not None:
            assert c["expect"]["slot"] is None      # 색 목표와 칸 번호는 둘 중 하나만
