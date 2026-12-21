"""원격 LLM → 로컬 Ollama 자동 전환 시험 (#128)

가짜 Ollama 서버 두 개(원격·로컬)를 실제 HTTP로 띄워 원격 정상·끊김·느림·HTTP 오류를 흉내 냅니다.
"""
import os
import time

import pytest

from fake_ollama import FakeOllama, dead_url
from saypark_pi import config as config_mod
from saypark_pi import protocol
from saypark_pi.app import SayParkNode
from saypark_pi.command import CommandParser
from saypark_pi.llm_client import FallbackLlm, LlmError, OllamaClient, make_llm
from saypark_pi.mqtt_link import LocalBus, LocalLink
from saypark_pi.voice import AsyncSpeaker, PrintTts

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT = "셋째 자리에 넣어 줘"        # 규칙에 안 맞아 LLM으로 가는 문장
REMOTE_REPLY = '{"action": "park", "slot": 3, "avoid": []}'
LOCAL_REPLY = '{"action": "park", "slot": 3, "avoid": ["red"]}'


class Clock(object):
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def local():
    with FakeOllama(reply=LOCAL_REPLY) as srv:
        yield srv


def parser_for(remote_url, local_url, timeout=0.5, clock=time.monotonic, **kw):
    llm = make_llm(local_url, "agv-qwen3", 5, 64, remote_host=remote_url, remote_timeout_s=timeout,
                   clock=clock, **kw)
    return CommandParser(llm), llm


def test_remote_ok_uses_remote_only(local):
    with FakeOllama(reply=REMOTE_REPLY) as remote:
        parser, llm = parser_for(remote.url, local.url)
        cmd = parser.parse(TEXT)
    assert (cmd.kind, cmd.action, cmd.slot, cmd.avoid) == ("goal", "park", 3, [])
    assert cmd.used_llm and cmd.llm_source == "remote" and not cmd.llm_fallback
    assert len(remote.requests) == 1 and local.requests == []
    assert remote.requests[0]["options"] == {"temperature": 0.1, "num_predict": 64}


def test_remote_down_falls_back_to_local(local):
    parser, llm = parser_for(dead_url(), local.url)
    cmd = parser.parse(TEXT)
    assert (cmd.kind, cmd.avoid) == ("goal", ["red"])
    assert cmd.llm_source == "local" and cmd.llm_fallback
    assert len(local.requests) == 1


def test_remote_slow_times_out_and_falls_back(local):
    with FakeOllama("slow", REMOTE_REPLY, delay_s=2.0) as remote:
        parser, llm = parser_for(remote.url, local.url, timeout=0.3)
        start = time.monotonic()
        cmd = parser.parse(TEXT)
        elapsed = time.monotonic() - start
    assert cmd.llm_source == "local" and cmd.llm_fallback
    assert len(remote.requests) == 1
    assert elapsed < 1.5, "원격 시간 초과(0.3초) 뒤 바로 로컬로 가야 함: {:.2f}s".format(elapsed)


@pytest.mark.parametrize("mode", ["error", "bad"])
def test_remote_http_error_or_bad_body_falls_back(local, mode):
    with FakeOllama(mode) as remote:
        parser, llm = parser_for(remote.url, local.url)
        cmd = parser.parse(TEXT)
    assert cmd.llm_source == "local" and cmd.llm_fallback


def test_circuit_breaker_skips_remote_then_recovers(local):
    clock = Clock()
    with FakeOllama("error", REMOTE_REPLY) as remote:
        parser, llm = parser_for(remote.url, local.url, clock=clock, fail_threshold=2, cooldown_s=30)
        parser.parse(TEXT)
        parser.parse(TEXT)
        assert len(remote.requests) == 2 and llm.state() == "skip_remote"

        cmd = parser.parse(TEXT)                       # 회로 차단 중: 원격을 부르지 않음
        assert len(remote.requests) == 2
        assert cmd.llm_source == "local" and not cmd.llm_fallback

        clock.t += 31                                   # 대기 시간이 지나면 원격 재시도
        remote.mode = "ok"
        cmd = parser.parse(TEXT)
        assert len(remote.requests) == 3 and cmd.llm_source == "remote"
        assert llm.state() == "remote" and llm.remote_failures == 0


def test_circuit_reopens_when_retry_fails(local):
    clock = Clock()
    with FakeOllama("error") as remote:
        parser, llm = parser_for(remote.url, local.url, clock=clock, fail_threshold=2, cooldown_s=10)
        parser.parse(TEXT)
        parser.parse(TEXT)
        clock.t += 11
        parser.parse(TEXT)                              # 재시도 1번 실패 → 다시 10초 건너뜀
        assert len(remote.requests) == 3 and llm.state() == "skip_remote"
        parser.parse(TEXT)
        assert len(remote.requests) == 3


def test_both_down_is_llm_fail_and_reask():
    parser, llm = parser_for(dead_url(), dead_url(), timeout=0.3)
    cmd = parser.parse(TEXT)
    assert cmd.kind == "unknown" and cmd.error.startswith("LLM")
    assert cmd.source == "llm_fail" and cmd.llm_source == "" and cmd.llm_fallback


def test_keyword_stop_and_rules_never_call_llm(local):
    with FakeOllama(reply=REMOTE_REPLY) as remote:
        parser, llm = parser_for(remote.url, local.url)
        assert parser.parse("멈춰").source == "keyword"
        assert parser.parse("3번 칸에 주차해").source == "rules"
    assert remote.requests == [] and local.requests == []


def test_local_only_when_no_remote_host(local):
    parser, llm = parser_for(None, local.url)
    assert llm.remote is None and llm.state() == "local_only"
    assert parser.parse(TEXT).llm_source == "local"


def test_remote_model_name(local):
    with FakeOllama(reply=REMOTE_REPLY) as remote:
        parser, llm = parser_for(remote.url, local.url, remote_model="qwen3:8b-agv")
        parser.parse(TEXT)
    assert remote.requests[0]["model"] == "qwen3:8b-agv"


def test_voice_log_records_llm_source(local):
    bus = LocalBus()
    pi, jet = LocalLink("pi5", bus), LocalLink("jetson", bus)
    voice = []
    jet.subscribe(protocol.TOPIC_PI_VOICE, lambda m, t: voice.append(m))
    parser, llm = parser_for(dead_url(), local.url)
    node = SayParkNode(pi, parser, AsyncSpeaker(PrintTts(), repeat_guard_s=0))
    node.handle_text(TEXT, stt_ms=800)
    assert voice[0]["used_llm"] is True and voice[0]["result"] == protocol.VOICE_OK
    assert voice[0]["command"]["llm_source"] == "local"
    assert voice[0]["command"]["llm_fallback"] is True


def test_fallback_without_local_raises():
    llm = FallbackLlm(OllamaClient(dead_url(), timeout=0.3), None)
    with pytest.raises(LlmError):
        llm.generate("x")


def test_payload_omits_options_when_none():
    body = OllamaClient("http://x", "m", num_predict=None, temperature=None).payload("p")
    assert "options" not in body and body["think"] is False


def test_config_remote_defaults_and_env(tmp_path):
    cfg = config_mod.load(None, env={})
    assert cfg["llm"]["remote_host"] is None and cfg["llm"]["remote_timeout_s"] == 3
    cfg = config_mod.load(None, env={"LLM_REMOTE_HOST": "http://192.168.0.50:11434"})
    assert cfg["llm"]["remote_host"] == "http://192.168.0.50:11434"
    example = os.path.join(REPO, "raspberrypi5", "config.example.json")
    cfg = config_mod.load(example, env={})
    assert cfg["llm"]["remote_fail_threshold"] == 2

