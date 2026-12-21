"""SLOT_STATUS·PI_HEARTBEAT 100ms 송신과 음성 처리의 병렬 실행 시험 (#122)

실제 스레드로 SayParkNode를 띄우고, 메인 스레드에서 STT·LLM을 일부러 느리게(대기 또는 CPU 사용) 돌리는 동안
Jetson 쪽에서 받은 SLOT_STATUS·하트비트 간격을 잽니다.
- 기준: 음성 처리 구간 동안 주기 100ms에 맞는 개수(80% 이상)가 오고, 가장 긴 간격이 250ms 이하
  (Jetson 쪽 판단 기준인 하트비트 끊김 500ms보다 충분히 짧음)
- PC·CI의 스케줄링 흔들림을 고려해 여유를 둡니다. Pi 5 실기 측정은 따로 합니다.
"""
import threading
import time

import pytest

from saypark_pi import protocol
from saypark_pi.app import SayParkNode
from saypark_pi.command import CommandParser
from saypark_pi.mqtt_link import LocalBus, LocalLink
from saypark_pi.vision import SlotObservation
from saypark_pi.voice import AsyncSpeaker, PrintTts

LLM_TEXT = "셋째 자리에 넣어 줘"       # 규칙에 안 맞아 LLM까지 가는 문장


def busy(seconds):
    """GIL을 잡고 CPU를 쓰는 작업 (whisper·LLM을 파이썬 안에서 돌리는 최악의 경우)"""
    end = time.perf_counter() + seconds
    n = 0
    while time.perf_counter() < end:
        n += 1
    return n


class SlowStt(object):
    def __init__(self, seconds, cpu=False):
        self.seconds = seconds
        self.cpu = cpu

    def transcribe(self, wav):
        busy(self.seconds) if self.cpu else time.sleep(self.seconds)
        return LLM_TEXT

    def health(self):
        return "ok"


class SlowLlm(object):
    def __init__(self, seconds, cpu=False):
        self.seconds = seconds
        self.cpu = cpu

    def generate(self, prompt):
        busy(self.seconds) if self.cpu else time.sleep(self.seconds)
        return '{"action": "park", "slot": 3, "avoid": []}'


class FakeCamera(object):
    def read(self):
        return object()

    def close(self):
        pass


class FakeDetector(object):
    def detect(self, frame, prefer=None):
        return SlotObservation(True, 2, "blue", 0.0, 0.5, 0.9)


def run_voice_while_measuring(stt_s, llm_s, cpu):
    bus = LocalBus()
    pi, jet = LocalLink("pi5", bus), LocalLink("jetson", bus)
    rx = {protocol.TOPIC_SLOT_STATUS: [], protocol.TOPIC_PI_HEARTBEAT: [], protocol.TOPIC_PI_VOICE: []}
    lock = threading.Lock()

    def on(topic):
        def cb(msg, recv_time):
            with lock:
                rx[topic].append((time.monotonic(), msg))
        return cb
    for topic in rx:
        jet.subscribe(topic, on(topic))

    node = SayParkNode(pi, CommandParser(SlowLlm(llm_s, cpu)), AsyncSpeaker(PrintTts(), repeat_guard_s=0),
                       FakeDetector(), FakeCamera(), SlowStt(stt_s, cpu))
    node.start()
    try:
        time.sleep(0.3)                              # 주기 스레드가 자리 잡을 때까지
        t0 = time.monotonic()
        cmd = node.listen_once(lambda: None)         # 메인 스레드에서 느린 STT → 느린 LLM
        t1 = time.monotonic()
        time.sleep(0.15)
    finally:
        node.stop()
    with lock:
        return cmd, t0, t1, {k: list(v) for k, v in rx.items()}


def gaps_in(times, t0, t1):
    """t0~t1 구간을 덮는 수신 간격 목록 (구간 앞뒤 한 개씩 포함)"""
    inside = [t for t in times if t0 <= t <= t1]
    before = [t for t in times if t < t0][-1:]
    after = [t for t in times if t > t1][:1]
    seq = before + inside + after
    return inside, [b - a for a, b in zip(seq, seq[1:])]


@pytest.mark.parametrize("cpu", [False, True], ids=["sleep", "cpu_busy"])
def test_slot_and_heartbeat_keep_100ms_during_voice(cpu):
    cmd, t0, t1, rx = run_voice_while_measuring(stt_s=0.5, llm_s=1.0, cpu=cpu)
    window = t1 - t0
    assert window >= 1.4, "음성 처리가 실제로 느려야 함: {:.2f}s".format(window)
    assert cmd.kind == "goal" and cmd.used_llm                      # 음성 처리 결과도 정상
    assert rx[protocol.TOPIC_PI_VOICE][0][1]["result"] == protocol.VOICE_OK

    expected = window / protocol.SLOT_PERIOD_S
    for topic in (protocol.TOPIC_SLOT_STATUS, protocol.TOPIC_PI_HEARTBEAT):
        inside, gaps = gaps_in([t for t, _ in rx[topic]], t0, t1)
        assert len(inside) >= 0.8 * expected, "{}: {}개 (기대 {:.0f}개)".format(topic, len(inside), expected)
        assert max(gaps) <= 0.25, "{}: 최대 간격 {:.0f}ms".format(topic, max(gaps) * 1000)

    # SLOT_STATUS 내용(신뢰도)과 롤링 카운터(seq)가 빠짐없이 1씩 늘어나는지
    slots = [m for _, m in rx[protocol.TOPIC_SLOT_STATUS]]
    assert all(m["confidence"] == 0.9 and m["slot"] == 2 for m in slots)
    seqs = [m["seq"] for m in slots]
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))
