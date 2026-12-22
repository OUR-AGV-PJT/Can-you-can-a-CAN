"""Jetson SayPark 브리지: Pi 5(Wi-Fi, MQTT) ↔ CAN 게이트웨이 (docs/SAYPARK.md 3·5·6장, WBS #106·#110·#119)

하는 일
  - PI_STOP(true)  → 게이트웨이 request_stop(StopReason.OPERATOR) → CAN STOP_REQUEST(0x110) → STM32 정지
  - PI_STOP(false) / NAV_GOAL resume → 브리지가 낸 정지 요청만 해제
  - NAV_GOAL, SLOT_STATUS → Navigator가 뒤 카메라 후진 주차(SEARCH → FOUND → REVERSING → PARKED)와
    피할 칸 정지를 판단 → 정지 요청, speed_scale, drive_override(후진 출력)로 알림
  - PI_HEARTBEAT가 PI_HEARTBEAT_TIMEOUT_S(초안 500ms) 끊기면
      전진 탐색 중: 목표 취소(PI_LOST), 선 따라가기로 복귀
      후진 주차 중(FOUND·REVERSING): 즉시 정지 요청 + PARK_FAILED (보호 장치 3)
  - 100ms마다 NAV_STATUS(내비게이션 상태 + CAN ESTOP_STATUS의 비상정지 여부·원인)를 Pi 5에 송신

주행 루프와의 연결 (담당자 협의 필요, README 2장)
  후진에는 음수 출력 DRIVE_CMD가 필요하지만 DRIVE_CMD는 주행 루프(AutoDriver, jetson/gateway_py) 한 곳만
  보냅니다. 브리지는 CAN 주행 명령을 직접 보내지 않고 아래 값만 내놓습니다.
      bridge.poll_drive_override() -> None 또는 (speed, steer)
          None        : 평소대로 선 따라가기 (speed_scale 곱하기)
          (speed, steer): 이 출력으로 덮어씀. 후진 중 (-20, 0), 주차 정지·실패 중 (0, 0)
      주행 루프는 매 주기 이 함수를 불러야 합니다. 부른 기록이 loop_timeout_s(0.3초) 안에 없으면
      브리지는 "주행 루프가 연결되지 않음"으로 보고 후진을 시작하지 않습니다(정지 유지 → PARK_FAILED).

게이트웨이
  jetson/gateway_py/agv_can의 CanGateway(PR #90)를 그대로 받습니다. 쓰는 것은 아래 세 가지뿐이라
  같은 이름을 가진 객체면 무엇이든 됩니다(시험에서는 가짜 게이트웨이 사용).
      gateway.request_stop(reason)   gateway.release_stop()   gateway.state.estop() -> (active, cause)
  주행 코드와 같은 프로세스에서 같은 CanGateway를 넘겨야 합니다. 게이트웨이를 두 개 띄우면
  하트비트·DRIVE_CMD가 두 곳에서 나가 STM32 판단이 꼬입니다.

안전
  - Wi-Fi는 정지 요청을 늦게 전달할 수 있지만, 비상정지(장애물·하트비트·기울기)는 STM32가 CAN만으로
    처리하므로 영향이 없습니다. 브리지는 DRIVE_CMD를 직접 보내지 않고 speed_scale·drive_override만 알려 주며,
    주차 발견·완료·실패·음성 정지 때는 CAN STOP_REQUEST로도 세웁니다(주행 루프가 덮어쓰기를 무시해도 정지).
"""
import logging
import threading
import time

from . import protocol
from .navigator import PARK_ACTIVE_STATES, STOPPED_STATES, Navigator

log = logging.getLogger("saypark.bridge")

STOP_REASON_OPERATOR = 3      # DBC VAL_ 272 StopReason 3 "OPERATOR"
ESTOP_NAMES = {0: "NONE", 1: "OBSTACLE", 2: "HEARTBEAT_TIMEOUT", 3: "STOP_REQUEST", 4: "TILT", 5: "COLLISION"}
LOOP_TIMEOUT_S = 0.3          # 주행 루프가 poll_drive_override()를 이 시간 안에 불렀어야 후진 허용


class SayParkBridge(object):
    def __init__(self, gateway, link, navigator=None, stop_reason=STOP_REASON_OPERATOR,
                 hb_timeout=protocol.PI_HEARTBEAT_TIMEOUT_S, clock=time.monotonic, loop_timeout=LOOP_TIMEOUT_S):
        self.gateway = gateway
        self.link = link
        self.nav = navigator or Navigator()
        self.stop_reason = stop_reason
        self.hb_timeout = hb_timeout
        self.clock = clock
        self.loop_timeout = loop_timeout
        self.loop_poll_time = None      # 주행 루프가 poll_drive_override()를 마지막으로 부른 시각

        self.pi_link = False
        self.hb_time = None
        self.stop_owned = False         # 브리지가 낸 정지 요청이 살아 있는지
        self.decision = None
        self.events = []                # (시각, 내용) 최근 기록 (로그·시험용)
        self._lock = threading.RLock()
        self._running = False
        self._thread = None

        link.subscribe(protocol.TOPIC_PI_STOP, self._on_stop)
        link.subscribe(protocol.TOPIC_NAV_GOAL, self._on_goal)
        link.subscribe(protocol.TOPIC_SLOT_STATUS, self._on_slot)
        link.subscribe(protocol.TOPIC_PI_HEARTBEAT, self._on_heartbeat)
        link.subscribe(protocol.TOPIC_PI_VOICE, self._on_voice)

    # ================================================================ 시작·종료
    def start(self, period=protocol.NAV_STATUS_PERIOD_S):
        self.link.start()
        self._running = True
        self._thread = threading.Thread(target=self._loop, args=(period,), name="saypark-bridge")
        self._thread.daemon = True
        self._thread.start()
        return self

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(1.0)
        self.link.stop()

    @property
    def speed_scale(self):
        """주행 코드가 기본 출력에 곱할 값. 평소 1.0, 멈춘 상태·후진 주차 중이면 0"""
        return 1.0 if self.decision is None else self.decision.speed_scale

    @property
    def drive_override(self):
        """None 또는 (speed, steer). 읽기만 하고 주행 루프 연결 기록은 남기지 않음 (로그·시험용)"""
        return None if self.decision is None else self.decision.override

    def poll_drive_override(self, now=None):
        """주행 루프가 매 주기 부르는 함수. None이면 평소 주행, (speed, steer)면 그 출력으로 DRIVE_CMD를 보냄

        부른 시각을 기록해 주행 루프가 살아 있는지 판단합니다(후진 시작 조건).
        """
        with self._lock:
            self.loop_poll_time = self.clock() if now is None else now
            return self.drive_override

    def drive_loop_ok(self, now):
        return self.loop_poll_time is not None and now - self.loop_poll_time <= self.loop_timeout

    # ================================================================ 수신 (MQTT 스레드)
    def _on_stop(self, msg, recv_time):
        recv_time = self.clock()        # 판단과 같은 시계 사용
        with self._lock:
            if msg["stop"]:
                self.nav.voice_stop()
                self._note(recv_time, "음성 정지 ({})".format(msg.get("source")))
                self._request_stop()
            else:
                self.nav.resume(recv_time)
                self._note(recv_time, "정지 해제 요청 ({})".format(msg.get("source")))
                self._apply(self.nav.step(recv_time, self.drive_loop_ok(recv_time)))

    def _on_goal(self, msg, recv_time):
        recv_time = self.clock()        # 판단과 같은 시계 사용
        with self._lock:
            changed = self.nav.set_goal(msg["action"], msg.get("slot"), msg.get("avoid"), recv_time,
                                        color=msg.get("color"))
            if changed:
                self._note(recv_time, "목표 {} 색={} 칸={} 피할 색={}".format(
                    msg["action"], msg.get("color"), msg.get("slot"), msg.get("avoid")))
                self._apply(self.nav.step(recv_time, self.drive_loop_ok(recv_time)))

    def _on_slot(self, msg, recv_time):
        recv_time = self.clock()        # 판단과 같은 시계 사용
        with self._lock:
            self.nav.update_slot(msg, recv_time)

    def _on_heartbeat(self, msg, recv_time):
        recv_time = self.clock()        # 판단과 같은 시계 사용
        with self._lock:
            if not self.pi_link:
                self._note(recv_time, "Pi 5 연결됨")
            self.pi_link = True
            self.hb_time = recv_time

    def _on_voice(self, msg, recv_time):
        log.info("Pi 음성 '%s' → %s (STT %sms, 해석 %sms, LLM %s)", msg.get("text"), msg.get("result"),
                 msg.get("stt_ms"), msg.get("parse_ms"), msg.get("used_llm"))

    # ================================================================ 주기 판단
    def tick(self, now=None):
        """100ms마다 호출: Pi 연결 감시 → Navigator 판단 → 정지 요청 반영 → NAV_STATUS 송신"""
        now = self.clock() if now is None else now
        with self._lock:
            if self.pi_link and (self.hb_time is None or now - self.hb_time > self.hb_timeout):
                self.pi_link = False
                self._note(now, "Pi 5 하트비트 끊김")
                if self.nav.state in PARK_ACTIVE_STATES:
                    # 후진 주차 중에는 칸 정보 없이 움직이면 안 되므로 즉시 정지·실패 (보호 장치 3)
                    self.nav.abort_park("Pi 연결 끊김")
                elif self.nav.state not in STOPPED_STATES:
                    # 전진 탐색 중: 목표만 취소하고 선 따라가기로 돌아감. 이미 멈춰 있으면 멈춘 채로 둠(안전한 쪽)
                    self.nav.cancel(protocol.NAV_PI_LOST)
            prev_state = self.nav.state
            self._apply(self.nav.step(now, self.drive_loop_ok(now)))
            if self.nav.state != prev_state:
                self._note(now, "상태 {} → {} ({})".format(prev_state, self.nav.state, self.decision.detail))
            body = self.status_body()
        self.link.publish(protocol.TOPIC_NAV_STATUS, body)
        return body

    def status_body(self):
        active, cause = self._estop()
        body = protocol.nav_status_body(self.nav.state, self.nav.goal_slot, self.nav.avoid, active,
                                        ESTOP_NAMES.get(cause, str(cause)), self.pi_link,
                                        self.decision.detail if self.decision else "",
                                        goal_color=self.nav.goal_color)
        sensors = self._sensors()
        if sensors:
            body["sensors"] = sensors   # 웹·Qt 화면 표시용. 판단에는 쓰지 않음
        return body

    def _sensors(self):
        """CAN으로 받은 최신 센서값. 게이트웨이에 해당 함수가 없거나 값이 끊겼으면 그 항목은 빠집니다."""
        out = {}
        for name, keys in (("front_distance_mm", ("front_mm",)), ("motor", ("motor_left", "motor_right")),
                           ("attitude", ("roll", "pitch"))):
            try:
                value = getattr(self.gateway.state, name)()
            except Exception:
                continue
            if value is not None:
                out.update(zip(keys, value if len(keys) > 1 else (value,)))
        return out

    def _estop(self):
        try:
            value = self.gateway.state.estop()
        except Exception:
            value = None
        if not value:
            return False, 0
        return bool(value[0]), int(value[1])

    def _apply(self, decision):
        self.decision = decision
        if decision.stop and not self.stop_owned:
            self._request_stop()
        elif not decision.stop and self.stop_owned:
            self.gateway.release_stop()
            self.stop_owned = False
            self._note(self.clock(), "정지 요청 해제 ({})".format(decision.state))

    def _request_stop(self):
        self.gateway.request_stop(self.stop_reason)
        if not self.stop_owned:
            self._note(self.clock(), "정지 요청 ({})".format(self.nav.state))
        self.stop_owned = True

    def _note(self, t, text):
        self.events = (self.events + [(round(t, 3), text)])[-50:]
        log.info(text)

    def _loop(self, period):
        next_time = time.monotonic()
        while self._running:
            try:
                self.tick()
            except Exception:
                log.exception("브리지 주기 처리 오류")
            next_time += period
            delay = next_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_time = time.monotonic()
