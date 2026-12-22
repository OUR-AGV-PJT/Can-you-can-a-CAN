import json
import threading
import time

import pytest

from saypark_pi import protocol
from saypark_pi.app import SayParkNode
from saypark_pi.command import CommandParser
from saypark_pi.mqtt_link import LocalBus, LocalLink
from saypark_pi.vision import SlotObservation
from saypark_pi.voice import AsyncSpeaker, PrintTts
from saypark_pi.web_bridge import ServerClock, WebBridge, WebCommand

SERVER = 5000.0         # 시험용 서버 시각. 노드 시계(100)와 일부러 다르게 둠


class Clock(object):
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class FakeTables(object):
    def __init__(self, clock):
        self.clock = clock
        self.results, self.rows, self.claims = {}, [], []
        self.claim_result = "ok"
        self.claim_delay = 0.0

    def server(self):
        return SERVER + self.clock.t - 100.0

    def claim(self, c):
        self.claims.append(c.id)
        self.clock.t += self.claim_delay
        if isinstance(self.claim_result, Exception):
            raise self.claim_result
        return self.server() if self.claim_result == "ok" else None

    def finish(self, doc_id, fields):
        self.results[doc_id] = dict(self.results.get(doc_id, {}), **fields)

    def add_sensing(self, doc_id, row):
        self.rows.append((doc_id, row))
        return self.server()

    def close(self):
        pass


class SlowLlm(object):
    """답하기 전에 정지가 들어오는 상황을 만듦"""

    def __init__(self):
        self.asked, self.release = threading.Event(), threading.Event()

    def generate(self, prompt):
        self.asked.set()
        self.release.wait(5)
        return '{"action": "park", "color": "green", "slot": null, "avoid": []}'


class Rig(object):
    def __init__(self, llm=None):
        bus = LocalBus()
        self.pi, self.jet = LocalLink("pi5", bus), LocalLink("jetson", bus)
        self.sent = []
        for topic in (protocol.TOPIC_PI_STOP, protocol.TOPIC_NAV_GOAL):
            self.jet.subscribe(topic, lambda m, t, topic=topic: self.sent.append((topic, m)))
        self.clock = Clock()
        self.node = SayParkNode(self.pi, CommandParser(llm), AsyncSpeaker(PrintTts(), repeat_guard_s=0),
                                clock=self.clock)
        self.pi.start()
        self.nav()
        self.tables = FakeTables(self.clock)
        self.web = WebBridge(self.node, self.tables, clock=self.clock)
        self.web.on_commands([], self.tables.server())      # 켜질 때 첫 목록

    def nav(self, state="SEARCH", **extra):
        body = protocol.nav_status_body(state, goal_color="green")
        body.update(extra)
        self.jet.publish(protocol.TOPIC_NAV_STATUS, body)

    def push(self, id, text, cmd="text", age=0.2):
        self.web.on_commands([WebCommand(id, cmd, text, self.tables.server() - age)], self.tables.server())

    def drain(self):
        while not self.web.jobs.empty():
            self.web.run_command(self.web.jobs.get())
        self.web.check_results()
        while not self.web.writes.empty():
            self.web.writes.get()()

    def stopped(self):
        """차가 정지 요청을 받아 멈춘 상태"""
        self.clock.t += 0.1
        self.nav("VOICE_STOP")
        self.drain()

    def car(self, phase="ready", ready=True, n=0, **extra):
        self.clock.t += 0.1
        self.nav("IDLE", car=dict(phase=phase, ready=ready, n=n, **extra))
        self.drain()

    def result(self, id):
        return self.tables.results[id]["status"]


@pytest.fixture
def rig():
    return Rig()


def test_command_goes_to_jetson_once_and_result_is_written(rig):
    rig.push("a", "초록색 칸에 주차해")
    rig.push("a", "초록색 칸에 주차해")          # 같은 문서가 다시 알려져도
    rig.drain()
    assert [(t, m["action"], m["color"]) for t, m in rig.sent] == [(protocol.TOPIC_NAV_GOAL, "park", "green")]
    assert rig.tables.results["a"] == {"is_finish": 0, "status": "done", "result": "초록색 칸을 찾아 주차합니다."}


def test_documents_present_at_startup_never_run():
    rig = Rig()
    rig.web._started = False
    rig.push("old", "초록색 칸에 주차해", age=0.1)
    rig.push("stop", "정지", "stop")
    rig.drain()
    assert rig.result("old") == "expired"
    assert [t for t, _ in rig.sent] == [protocol.TOPIC_PI_STOP]


def test_old_command_is_dropped_regardless_of_device_clock(rig):
    rig.push("late", "초록색 칸에 주차해", age=5.5)
    rig.push("late-stop", "정지", "stop", age=30)
    rig.push("no-time", "출발")
    rig.web.jobs.queue[-1].created = None
    rig.drain()
    assert rig.sent == [] and rig.tables.claims == []
    assert {rig.result(k) for k in ("late", "late-stop", "no-time")} == {"expired"}


def test_command_waiting_in_queue_expires(rig):
    rig.push("q", "초록색 칸에 주차해")
    rig.clock.t += 6
    rig.nav()
    rig.drain()
    assert rig.sent == [] and rig.result("q") == "expired"


def test_slow_claim_expires_before_running(rig):
    rig.tables.claim_delay = 6
    rig.push("c", "초록색 칸에 주차해")
    rig.drain()
    assert rig.sent == [] and rig.result("c") == "expired"


def test_command_taken_by_another_node_or_failed_claim_does_not_run(rig):
    rig.tables.claim_result = None
    rig.push("other", "출발")
    rig.tables.claim_result = None
    rig.drain()
    assert rig.sent == [] and "other" not in rig.tables.results
    rig.tables.claim_result = RuntimeError("offline")
    rig.push("net", "출발")
    rig.drain()
    assert rig.sent == [] and rig.result("net") == "failed"


def test_stop_is_sent_without_claim_and_cancels_waiting_goal(rig):
    rig.push("go", "초록색 칸에 주차해")
    rig.push("s", "정지", "stop")
    assert [t for t, _ in rig.sent] == [protocol.TOPIC_PI_STOP] and rig.sent[0][1]["stop"] is True
    rig.drain()
    assert len(rig.sent) == 1                       # 정지 뒤에 주행 명령이 나가지 않음
    rig.stopped()
    assert rig.result("go") == "canceled" and rig.result("s") == "done"
    rig.push("again", "출발")                        # 정지 뒤에 새로 보낸 명령은 동작
    rig.drain()
    assert rig.sent[-1][1]["action"] == "resume"


def test_stop_words_typed_as_text_are_treated_as_stop(rig):
    rig.push("t", "지금 멈춰")
    assert [t for t, _ in rig.sent] == [protocol.TOPIC_PI_STOP]


def test_stop_during_llm_parsing_cancels_goal():
    llm = SlowLlm()
    rig = Rig(llm)
    rig.push("llm", "저기 풀색 네모에다가 좀 대 볼래")
    th = threading.Thread(target=rig.drain)
    th.start()
    assert llm.asked.wait(5)
    rig.push("s", "정지", "stop")
    llm.release.set()
    th.join(5)
    rig.drain()
    assert [t for t, _ in rig.sent] == [protocol.TOPIC_PI_STOP]
    assert rig.result("llm") == "canceled"


def test_vehicle_offline_and_unknown_sentence(rig):
    rig.push("huh", "오늘 점심 뭐야")
    rig.drain()
    assert rig.result("huh") == "failed"
    rig.clock.t += 2
    rig.node.check_jetson()
    rig.push("off", "출발")
    rig.drain()
    assert rig.sent == [] and rig.result("off") == "failed"
    rig.pi.stop()
    rig.push("s", "정지", "stop")
    rig.drain()
    assert rig.result("s") == "failed"


def test_bad_text_is_rejected(rig):
    for i, text in enumerate(("", None, "가" * 201)):
        rig.web.jobs.put(WebCommand(str(i), "text", text, rig.tables.server()))
        rig.drain()
        assert rig.result(str(i)) == "failed"


def test_server_clock_ignores_late_notifications():
    clock = Clock()
    server = ServerClock(clock)
    assert server.age(1) is None
    server.observe(1000.0)
    clock.t += 10
    server.observe(1002.0)              # 8초 늦게 도착한 알림
    assert server.age(1002.0) == pytest.approx(8.0)


def test_sensing_rate_and_freshness(rig):
    sensors = {"front_mm": 500, "motor_left": 20, "motor_right": 18, "roll": 0.5, "pitch": -0.2}
    uploads = []
    for i in range(100):                # 10초, 0.1초 간격, 값은 그대로
        rig.nav(sensors=sensors)
        uploads.append(rig.web.sensing_step())
        rig.clock.t += 0.1
    assert sum(uploads) == 2
    row = rig.tables.rows[0][1]
    assert row["front_mm"] == 500 and row["state"] == "SEARCH" and row["slot_near"] is None
    for i in range(50):                 # 값이 바뀌면 1초에 한 번
        rig.nav(sensors=dict(sensors, front_mm=i))
        rig.web.sensing_step()
        rig.clock.t += 0.1
    assert 6 <= len(rig.tables.rows) <= 8
    count = len(rig.tables.rows)
    rig.clock.t += 3                    # Jetson이 끊기면 올리지 않음
    assert rig.web.sensing_step() is False and len(rig.tables.rows) == count
    assert len({i for i, _ in rig.tables.rows}) == count
    json.dumps(rig.tables.rows)


def test_slot_values_only_when_fresh(rig):
    rig.node.last_slot = SlotObservation(True, 3, "green", 0.1, 0.8, 0.9)
    rig.node.last_slot_time = rig.clock.t
    assert rig.web.sensing_row()["slot_near"] == 0.8
    rig.clock.t += 0.6
    assert rig.web.sensing_row()["slot_near"] is None


def test_firestore_failure_does_not_stop_threads(rig):
    class Broken(FakeTables):
        def watching(self):
            return False

        def watch(self, callback):
            raise RuntimeError("offline")

        def add_sensing(self, doc_id, row):
            raise RuntimeError("offline")
    web = WebBridge(rig.node, Broken(rig.clock), clock=rig.clock).start()
    time.sleep(0.5)
    assert all(th.is_alive() for th in web._threads)
    web.stop()
    assert rig.node.handle_text("정지").kind == "stop"


def test_watch_is_renewed_after_connection_returns(rig):
    calls, fail = [], [False]

    def add(doc_id, row, real=rig.tables.add_sensing):
        if fail[0]:
            raise RuntimeError("offline")
        return real(doc_id, row)
    rig.tables.add_sensing = add
    rig.tables.watching = lambda: True      # 끊겼는데도 살아 있다고 나오는 경우
    rig.tables.watch = calls.append
    rig.web.sensing_step()
    fail[0] = True
    rig.clock.t += 6
    rig.nav()
    with pytest.raises(RuntimeError):
        rig.web.sensing_step()
    assert not rig.web._rewatch
    fail[0] = False
    rig.clock.t += 6
    rig.nav()
    rig.web.sensing_step()
    rig.web._running = True
    th = threading.Thread(target=rig.web._watch_loop)
    th.start()
    time.sleep(0.2)
    rig.web._running = False
    th.join(3)
    assert len(calls) == 1


def test_stop_result_is_written_only_after_the_car_stopped(rig):
    rig.push("s", "정지", "stop")
    rig.clock.t += 0.1
    rig.nav("VOICE_STOP", sensors={"motor_left": 20, "motor_right": 20})
    rig.drain()
    assert "s" not in rig.tables.results
    rig.stopped()
    assert rig.tables.results["s"]["result"] == "차가 멈췄습니다."
    rig.push("s2", "정지", "stop")
    for _ in range(25):                             # 정지 요청이 전달되지 않은 경우
        rig.clock.t += 0.1
        rig.nav("SEARCH")
    rig.drain()
    assert rig.result("s2") == "failed"


def test_result_follows_the_car_until_it_ends(rig):
    rig.car()
    rig.push("a", "초록색 칸에 주차해")
    rig.drain()
    assert rig.tables.results["a"] == {"status": "running", "result": "차량에 보냈습니다."}
    rig.push("b", "파란색 칸에 주차해")              # 답을 기다리는 동안 온 다른 명령
    rig.drain()
    assert rig.result("b") == "failed" and len(rig.sent) == 1
    rig.car("driving", False, 1, ans={"n": 1, "ok": True}, reason="이미 주행 중입니다.")
    assert rig.tables.results["a"]["result"] == "초록색 칸을 찾아 주차합니다."
    rig.push("c", "출발")
    rig.push("q", "지금 상태 알려줘")
    rig.drain()
    assert rig.tables.results["c"]["result"] == "이미 주행 중입니다." and "주행하는 중" in rig.tables.results["q"]["result"]
    assert len([t for t, _ in rig.sent if t == protocol.TOPIC_PI_STOP]) == 0    # 거절한 출발이 정지를 풀지 않음
    rig.car("parked", True, 1, ans={"n": 1, "ok": True}, end={"n": 1, "phase": "parked", "text": "주차를 마쳤습니다."})
    assert rig.tables.results["a"] == {"is_finish": 0, "status": "done", "result": "주차를 마쳤습니다."}
    rig.push("d", "출발")
    rig.drain()
    assert rig.sent[-1][1]["action"] == "resume"


@pytest.mark.parametrize("car,status,text", [
    (dict(n=1, ans={"n": 1, "ok": False, "text": "거리 센서 값이 없습니다."}), "failed", "거리 센서 값이 없습니다."),
    (dict(n=1, ans={"n": 1, "ok": True}, end={"n": 1, "phase": "stopped", "text": "정지했습니다."}), "canceled", "정지했습니다."),
    (dict(n=1, ans={"n": 1, "ok": True}, end={"n": 1, "phase": "failed", "text": "시간 초과"}), "failed", "시간 초과"),
])
def test_refusal_stop_and_failure_reasons_reach_the_page(rig, car, status, text):
    rig.car()
    rig.push("a", "초록색 칸에 주차해")
    rig.drain()
    rig.car("failed", True, **car)
    assert (rig.result("a"), rig.tables.results["a"]["result"]) == (status, text)


def test_no_answer_and_lost_link(rig):
    rig.car()
    rig.push("a", "출발")
    rig.drain()
    for _ in range(22):
        rig.car()
    assert rig.result("a") == "failed"
    rig.push("b", "출발")
    rig.drain()
    rig.clock.t += 2
    rig.node.check_jetson()
    rig.drain()
    assert "끊겨" in rig.tables.results["b"]["result"]


def test_car_program_is_required_when_asked(rig):
    rig.web.need_car = True
    rig.push("a", "출발")
    rig.drain()
    assert rig.sent == [] and "켜져 있지 않습니다" in rig.tables.results["a"]["result"]


def test_standing_car_uploads_slowly_but_state_change_at_once(rig):
    count = 0
    for i in range(100):                # 10초 동안 서 있고 센서값만 흔들림
        rig.nav(car=dict(phase="ready", ready=True, n=0), sensors={"front_mm": 500 + i, "motor_left": 0})
        count += rig.web.sensing_step()
        rig.clock.t += 0.1
    assert count == 2
    rig.nav(car=dict(phase="driving", ready=False, n=1), sensors={"front_mm": 1, "motor_left": 20})
    assert rig.web.sensing_step()
    assert rig.tables.rows[-1][1]["phase"] == "driving" and "green" in rig.tables.rows[-1][1]["colors"]


def test_command_running_before_restart_is_reported_as_unknown_result():
    rig = Rig()
    rig.web._started = False
    rig.web.on_commands([WebCommand("r", "text", "초록색 칸에 주차해", rig.tables.server(), status="running")],
                        rig.tables.server())
    rig.drain()
    assert rig.sent == [] and rig.result("r") == "failed"
