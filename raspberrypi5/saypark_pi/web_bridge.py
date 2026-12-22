"""웹 화면 ↔ 차량 연결 (Firestore commandTable · sensingTable)

    명령: 웹(글자·마이크) → commandTable → WebBridge → SayParkNode.handle_text() → MQTT → Jetson
    상태: Jetson NAV_STATUS + 뒤 카메라 칸 인식 → WebBridge → sensingTable → 웹 차트

commandTable 문서 (Qt 제어기의 commandData와 같은 꼴에 웹 전용 항목을 더함)
    time "YYYY-MM-DD HH:MM:SS"(KST), cmd_string text|mic|stop, arg_string 문장, is_finish 1 → 처리 뒤 0
    source "web", ownerUid, createdAt(서버 시각), status pending → processing → done|failed|expired|canceled, result
    source가 "web"이 아닌 문서(Qt 버튼 기록)는 읽지 않습니다.

안전
  - 노드가 켜질 때 이미 있던 명령과 max_age_s(5초)를 넘긴 명령은 실행하지 않습니다. 오래된 정도는
    기기 시계가 아니라 Firestore 서버 시각으로 잽니다(ServerClock).
  - 주행 명령은 먼저 processing으로 바꾸는 데 성공해야 실행합니다. 노드를 두 개 띄우거나
    중간에 다시 켜도 같은 명령이 두 번 나가지 않습니다.
  - 정지는 기다리지 않고 바로 보냅니다. 앞서 들어와 해석 중이거나 기다리던 주행 명령은 취소됩니다.
  - 차량이 car 정보(주행 준비 여부)를 보내면, 준비된 때만 주행 명령을 보냅니다. 주행 중에는 정지만 됩니다.
    명령 문서는 차가 실제로 끝낼 때까지 running으로 두고, 끝나면 결과(주차 완료·정지·실패 이유)를 씁니다.
  - 인터넷이 끊기면 웹 명령만 안 됩니다. 하트비트·비전·STM32 비상정지는 이 모듈과 관계없이 돌아갑니다.
    웹 정지 버튼은 인터넷과 Wi-Fi를 거치므로 비상정지를 대신하지 않습니다.
"""
import logging
import os
import queue
import threading
import time
from datetime import datetime, timedelta, timezone

from . import protocol
from .command import is_color_stop, is_stop_keyword
from .voice import goal_message

log = logging.getLogger("saypark.web")

KST = timezone(timedelta(hours=9))
SOURCE = "web"
CMD_STOP = "stop"
MAX_TEXT = 200
STOP_CONFIRM_S = 2.0        # 정지 요청 뒤 이 안에 멈춤을 확인하지 못하면 실패로 알림
ACK_S = 2.0                 # 주행 명령을 차가 받았다고 답하는 시간
PHASES = {"ready": "명령을 기다리는 중", "driving": "길을 따라 주행하는 중", "found": "칸을 찾아 멈춘 상태",
          "parking": "칸에 맞춰 주차하는 중", "parked": "주차를 마친 상태", "failed": "멈춘 상태", "stopped": "정지한 상태"}
SENSOR_KEYS = ("front_mm", "motor_left", "motor_right", "roll", "pitch")


class WebCommand(object):
    """commandTable 문서 하나. created·version은 Firestore 서버가 붙인 값"""

    def __init__(self, id, cmd="text", text="", created=None, version=None, status=None):
        self.id = id
        self.cmd = cmd
        self.text = text
        self.created = created          # 서버 시각 (epoch 초)
        self.version = version          # 문서 update_time (한 번만 가져가기 위한 조건)
        self.status = status
        self.stop_seq = None

    @property
    def is_stop(self):
        return self.cmd == CMD_STOP or is_stop_keyword(self.text)


class ServerClock(object):
    """Firestore 서버 시각 추정. 늦게 도착한 알림일수록 (서버 시각 - 받은 시각)이 작으므로 가장 큰 값을 씁니다."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.offset = None

    def observe(self, server_time):
        if server_time is not None:
            offset = server_time - self.clock()
            self.offset = offset if self.offset is None else max(self.offset, offset)

    def age(self, created):
        """만들어진 뒤 지난 시간(초). 알 수 없으면 None"""
        if self.offset is None or created is None:
            return None
        return self.clock() + self.offset - created


class WebBridge(object):
    def __init__(self, node, tables, max_age_s=5.0, period_s=1.0, idle_period_s=5.0, clock=time.monotonic,
                 need_car=False):
        self.node = node
        self.tables = tables
        self.max_age_s = max_age_s
        self.period_s = period_s            # sensingTable에 올리는 가장 짧은 간격
        self.idle_period_s = idle_period_s  # 값이 그대로일 때 간격 (Firestore 쓰기 횟수 절약)
        self.clock = clock
        self.server = ServerClock(clock)
        self.jobs = queue.Queue()
        self.writes = queue.Queue()
        self._seen = set()
        self.need_car = need_car            # True면 차량 주행 프로그램이 car 정보를 보낼 때만 주행 명령을 받음
        self._active = None                 # 차가 실행 중인 웹 명령
        self._stops = []                    # 멈춤 확인을 기다리는 정지 명령 [(명령, 보낸 시각)]
        self._started = False               # 첫 목록(켜질 때 이미 있던 문서)을 넘겼는지
        self._last_row = None
        self._last_upload = None
        self._row_seq = 0
        self._offline = False               # 센서값 저장이 실패한 상태
        self._rewatch = False               # 다시 연결됐으니 알림을 새로 등록해야 함
        self._running = False
        self._threads = []

    # ================================================================ 시작·종료
    def start(self):
        self._running = True
        for target, name in ((self._work_loop, "web-cmd"), (self._write_loop, "web-write"),
                             (self._sensing_loop, "web-sensing"), (self._result_loop, "web-result"), (self._watch_loop, "web-watch")):
            th = threading.Thread(target=target, name=name)
            th.daemon = True
            th.start()
            self._threads.append(th)
        return self

    def stop(self):
        self._running = False
        self.jobs.put(None)
        self.writes.put(None)
        for th in self._threads:
            th.join(2.0)
        self.tables.close()

    # ================================================================ 명령 받기 (Firestore 알림 스레드)
    def on_commands(self, commands, server_time=None):
        """새 명령 목록. 켜진 뒤 첫 호출은 이미 있던 문서이므로 실행하지 않습니다."""
        self.server.observe(server_time)
        first, self._started = not self._started, True
        for c in commands:
            if c.id in self._seen:
                continue
            self._seen.add(c.id)
            if first and c.status in ("processing", "running"):
                self._finish(c, "failed", "연결 프로그램이 다시 시작되어 결과를 확인하지 못했습니다.")
            elif first:
                self._finish(c, "expired", "차량이 켜지기 전의 명령이라 실행하지 않았습니다.")
            elif c.is_stop or (self._active is not None and is_color_stop(c.text)):   # 움직이는 중의 "멈춰"는 언제나 정지
                self._run_stop(c)
            else:
                c.stop_seq = self.node.stop_seq
                self.jobs.put(c)

    def _check(self, c):
        """실행하면 안 되는 이유. 없으면 None"""
        if not isinstance(c.text, str) or not c.text.strip() or len(c.text) > MAX_TEXT:
            return "failed", "명령 문장이 비었거나 너무 깁니다."
        age = self.server.age(c.created)
        if age is None or age > self.max_age_s:
            return "expired", "{:g}초 안에 전달되지 않아 실행하지 않았습니다.".format(self.max_age_s)
        return None

    def _run_stop(self, c):
        bad = self._check(c)
        if bad:
            return self._finish(c, *bad)
        sent = self.clock()
        self.node.handle_text(c.text if is_stop_keyword(c.text) else "정지")
        if not (self.node.link.connected and self.node.jetson_alive):
            return self._finish(c, "failed", "차량과 연결되어 있지 않아 정지를 전달하지 못했습니다.")
        self._stops.append((c, sent))

    def run_command(self, c):
        """주행 명령 하나 (web-cmd 스레드). 문장 해석에 LLM을 쓰면 몇 초 걸릴 수 있음"""
        bad = self._check(c)
        if bad:
            return self._finish(c, *bad)
        if not (self.node.link.connected and self.node.jetson_alive):
            return self._finish(c, "failed", "차량과 연결되어 있지 않아 실행하지 않았습니다.")
        try:
            claimed = self.tables.claim(c)      # 서버 시각. 다른 노드가 먼저 가져갔으면 None
        except Exception as error:
            log.warning("명령 가져오기 실패: %s", error)
            return self._finish(c, "failed", "인터넷 연결이 불안정해 실행하지 않았습니다.")
        if claimed is None:
            return None
        self.server.observe(claimed)
        bad = self._check(c)                    # 가져오는 동안 오래됐을 수 있으므로 다시 확인
        if bad:
            return self._finish(c, *bad)
        before = []
        cmd = self.node.handle_text(c.text, stop_seq=c.stop_seq, check=lambda cmd: self._refuse(before))
        if cmd is None:
            return self._finish(c, "canceled", "정지 명령이 들어와 취소했습니다.")
        if cmd.refused:
            return self._finish(c, "failed", cmd.refused)
        if cmd.kind == "stop":              # LLM이 정지로 해석한 문장
            self._stops.append((c, self.clock()))
            return None
        if cmd.kind != "goal":
            return self._finish(c, "failed", "명령을 이해하지 못했습니다. 다르게 말해 주세요.")
        if cmd.action == "status":
            return self._finish(c, "done", self.status_sentence())
        text = goal_message(cmd.action, cmd.slot, cmd.avoid, cmd.color)
        if before[0] is None:
            return self._finish(c, "done", text)
        self._active = {"c": c, "n": before[0], "t": self.clock(), "text": text, "run": False}
        self._note(c, "running", "차량에 보냈습니다.")

    # ================================================================ 차량의 답 확인
    def car(self):
        """NAV_STATUS의 car: {phase, ready, reason, n(받은 명령 수), ans{n, ok, text}, end{n, phase, text}}. 없으면 None"""
        return (self.node.nav_status or {}).get("car") if self.node.jetson_alive else None

    def _refuse(self, before):
        """주행 명령을 보내면 안 되는 이유. before에는 보내기 직전 차가 받은 명령 수를 남김"""
        car = self.car()
        if car is None and self.need_car:
            return "차량 주행 프로그램이 켜져 있지 않습니다."
        if car is not None and (self._active or not car.get("ready")):
            return car.get("reason") or "앞 명령을 처리하는 중입니다. 정지한 뒤 다시 보내 주세요."
        before.append(None if car is None else car.get("n", 0))
        return None

    def status_sentence(self):
        car = self.car()
        if car is None:
            return self.node.status_sentence()
        return "지금은 {}입니다.{}".format(PHASES.get(car.get("phase"), car.get("phase")),
                                        " " + car["reason"] if car.get("reason") else "")

    def check_results(self):
        """정지·주행 명령의 결과를 차량 상태에서 확인해 문서에 씁니다 (0.1초마다)."""
        now, nav, alive = self.clock(), self.node.nav_status or {}, self.node.jetson_alive
        for item in list(self._stops):
            c, sent = item
            motors = nav.get("sensors") or {}
            if alive and self.node.nav_status_time > sent and nav.get("state") == protocol.NAV_VOICE_STOP \
                    and not motors.get("motor_left") and not motors.get("motor_right"):
                self._finish(c, "done", "차가 멈췄습니다.")
            elif now - sent > STOP_CONFIRM_S:
                self._finish(c, "failed", "멈췄는지 확인하지 못했습니다. 차량을 직접 확인해 주세요.")
            else:
                continue
            self._stops.remove(item)
        a, car = self._active, self.car()
        if a is None:
            return
        if car is None:
            self._end(a, "failed", "차량 연결이 끊겨 결과를 확인하지 못했습니다. 차량을 직접 확인해 주세요.")
        elif not a["run"]:
            ans = car.get("ans") or {}
            if ans.get("n", 0) > a["n"]:
                if not ans.get("ok"):
                    return self._end(a, "failed", ans.get("text") or "차량이 명령을 거절했습니다.")
                a["run"], a["n"] = True, ans["n"]
                self._note(a["c"], "running", a["text"])
            elif now - a["t"] > ACK_S:
                self._end(a, "failed", "차량이 명령을 받지 않았습니다.")
        if a["run"] and car is not None and (car.get("end") or {}).get("n", -1) >= a["n"]:
            end = car["end"]
            status = {"parked": "done", "stopped": "canceled"}.get(end.get("phase"), "failed")
            self._end(a, status, end.get("text") or "")

    def _end(self, a, status, result):
        self._active = None
        self._finish(a["c"], status, result)

    def _note(self, c, status, result):
        self.writes.put(lambda: self.tables.finish(c.id, {"status": status, "result": result}))

    def _finish(self, c, status, result):
        log.info("웹 명령 '%s' → %s (%s)", c.text, status, result)
        self.writes.put(lambda: self.tables.finish(c.id, {"is_finish": 0, "status": status, "result": result}))

    # ================================================================ 센서값 올리기
    def sensing_row(self):
        """지금 올릴 값. Jetson 상태가 끊겼으면 None (오래된 값을 새 값처럼 올리지 않음)"""
        nav, seen = self.node.nav_status, self.node.nav_status_time
        if not self.node.jetson_alive or nav is None or seen is None or self.node.clock() - seen > 1.0:
            return None
        row = {"state": nav["state"], "goal_color": nav.get("goal_color"), "estop": bool(nav.get("estop")),
               "estop_cause": nav.get("estop_cause"), "pi_link": bool(nav.get("pi_link")),
               "detail": nav.get("detail") or ""}
        sensors = nav.get("sensors") or {}
        for key in SENSOR_KEYS:
            row[key] = sensors.get(key)
        car = nav.get("car")
        if car:
            row.update(phase=car.get("phase"), ready=bool(car.get("ready")), reason=car.get("reason") or "",
                       colors=list(protocol.COLORS))
        slot, seen = self.node.last_slot, self.node.last_slot_time
        fresh = slot is not None and seen is not None and self.node.clock() - seen < 0.5 and slot.detected
        row["slot_color"] = slot.color if fresh else None
        row["slot_near"] = round(float(slot.near), 2) if fresh else None
        row["slot_offset"] = round(float(slot.offset), 2) if fresh else None
        return row

    def sensing_step(self):
        """1초마다 한 번까지. 값이 그대로거나 차가 서 있으면 5초에 한 번, 상태가 바뀌면 바로. 올렸으면 True"""
        row = self.sensing_row()
        if row is None:
            self._last_row = None
            return False
        elapsed = None if self._last_upload is None else self.clock() - self._last_upload
        last = self._last_row or {}
        key = [(r.get("phase"), r.get("ready"), r.get("reason"), r.get("state"), r.get("estop")) for r in (row, last)]
        still = row.get("phase") in ("ready", "parked", "failed", "stopped") and not row["motor_left"]
        wait = 0.2 if "phase" in row and key[0] != key[1] else \
            self.idle_period_s if row == last or still else self.period_s
        if elapsed is not None and elapsed < wait:
            return False
        self._last_row, self._last_upload = row, self.clock()
        now = datetime.now(KST)
        self._row_seq += 1
        doc_id = "{}.{:03d}_{:05d}".format(now.strftime("%Y-%m-%d %H:%M:%S"), now.microsecond // 1000,
                                           self._row_seq % 100000)
        try:
            saved = self.tables.add_sensing(doc_id, dict(row, time=now.strftime("%Y-%m-%d %H:%M:%S")))
        except Exception:
            self._offline = True
            raise
        if self._offline:
            self._offline, self._rewatch = False, True
        self.server.observe(saved)
        return True

    # ================================================================ 스레드
    def _work_loop(self):
        while self._running:
            c = self.jobs.get()
            if c is not None:
                self._safe(lambda: self.run_command(c), "웹 명령 처리")

    def _write_loop(self):
        while self._running:
            write = self.writes.get()
            if write is not None:
                self._safe(write, "명령 결과 저장")

    def _sensing_loop(self):
        while self._running:
            self._safe(self.sensing_step, "센서값 저장")
            time.sleep(0.1)

    def _result_loop(self):
        while self._running:
            self._safe(self.check_results, "명령 결과 확인")
            time.sleep(0.1)

    def _watch_loop(self):
        """알림이 멈췄거나 인터넷이 끊겼다 돌아오면 다시 등록합니다(끊긴 연결이 살아 있는 것처럼 남을 수 있음).
        끊긴 동안의 명령은 5초 기준으로 걸러집니다."""
        while self._running:
            if self._rewatch or not self.tables.watching():
                self._rewatch = False
                self._safe(lambda: self.tables.watch(self.on_commands), "commandTable 연결")
            time.sleep(1.0)

    @staticmethod
    def _safe(step, name):
        try:
            step()
        except Exception as error:
            log.warning("%s 실패: %s", name, error)


class FirestoreTables(object):
    """Firestore 읽기·쓰기 (google-cloud-firestore). 시험에서는 같은 함수를 가진 가짜 객체를 씁니다."""

    TIMEOUT_S = 4.0

    def __init__(self, key_path=None, project=None):
        from google.api_core import exceptions
        from google.cloud import firestore
        self._fs = firestore
        self._exc = exceptions
        if os.environ.get("FIRESTORE_EMULATOR_HOST"):
            from google.auth.credentials import AnonymousCredentials
            self.client = firestore.Client(project=project or "demo-drive-log", credentials=AnonymousCredentials())
        else:
            self.client = firestore.Client.from_service_account_json(os.path.expanduser(key_path))
        self.commands = self.client.collection("commandTable")
        self.sensing = self.client.collection("sensingTable")
        self._watch = None

    def watch(self, callback):
        self._unwatch()
        flt = self._fs.FieldFilter if hasattr(self._fs, "FieldFilter") else None
        if flt is None:
            from google.cloud.firestore_v1.base_query import FieldFilter as flt
        query = self.commands.where(filter=flt("source", "==", SOURCE)).where(filter=flt("is_finish", "==", 1))

        def on_snapshot(docs, changes, read_time):
            try:
                added = [self._command(ch.document) for ch in changes if ch.type.name == "ADDED"]
                callback(sorted(added, key=lambda c: c.created or 0), _epoch(read_time))
            except Exception:       # 알림 스레드가 죽지 않게
                log.exception("commandTable 알림 처리 오류")
        self._watch = query.on_snapshot(on_snapshot)

    @staticmethod
    def _command(doc):
        data = doc.to_dict() or {}
        return WebCommand(doc.id, data.get("cmd_string"), data.get("arg_string"), _epoch(data.get("createdAt")),
                          doc.update_time, data.get("status"))

    def watching(self):
        return self._watch is not None and self._watch.is_active

    def claim(self, c):
        """processing으로 바꾸고 서버 시각을 돌려줍니다. 그사이 문서가 바뀌었으면 None"""
        try:
            done = self.commands.document(c.id).update(
                {"status": "processing"}, option=self.client.write_option(last_update_time=c.version),
                retry=None, timeout=self.TIMEOUT_S)
        except (self._exc.FailedPrecondition, self._exc.NotFound):
            return None
        return _epoch(done.update_time)

    def finish(self, doc_id, fields):
        if fields.get("is_finish") == 0:
            fields = dict(fields, finishedAt=self._fs.SERVER_TIMESTAMP)
        self.commands.document(doc_id).update(fields, timeout=self.TIMEOUT_S)

    def add_sensing(self, doc_id, row):
        row = dict(row, createdAt=self._fs.SERVER_TIMESTAMP)
        return _epoch(self.sensing.document(doc_id).set(row, retry=None, timeout=self.TIMEOUT_S).update_time)

    def _unwatch(self):
        if self._watch is not None:
            try:
                self._watch.unsubscribe()
            except Exception:
                pass
            self._watch = None

    def close(self):
        self._unwatch()
        self.client.close()


def _epoch(value):
    return value.timestamp() if hasattr(value, "timestamp") else None
