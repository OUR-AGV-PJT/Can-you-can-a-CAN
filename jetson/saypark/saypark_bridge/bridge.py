"""Jetson SayPark 브리지: Pi 5(Wi-Fi, MQTT) ↔ CAN 게이트웨이 (docs/SAYPARK.md 3·5·6장, WBS #106·#110·#119)

하는 일
  - PI_STOP(true)  → 게이트웨이 request_stop(StopReason.OPERATOR) → CAN STOP_REQUEST(0x110) → STM32 정지
  - PI_STOP(false) / NAV_GOAL resume → 브리지가 낸 정지 요청만 해제
  - NAV_GOAL, SLOT_STATUS → Navigator가 목표 칸 도착·피할 칸 앞 정지를 판단해 정지 요청
  - PI_HEARTBEAT가 PI_HEARTBEAT_TIMEOUT_S(초안 500ms) 끊기면 목표 취소(PI_LOST), 선 따라가기로 복귀
  - 100ms마다 NAV_STATUS(내비게이션 상태 + CAN ESTOP_STATUS의 비상정지 여부·원인)를 Pi 5에 송신

게이트웨이
  jetson/gateway_py/agv_can의 CanGateway(PR #90)를 그대로 받습니다. 쓰는 것은 아래 세 가지뿐이라
  같은 이름을 가진 객체면 무엇이든 됩니다(시험에서는 가짜 게이트웨이 사용).
      gateway.request_stop(reason)   gateway.release_stop()   gateway.state.estop() -> (active, cause)
  주행 코드와 같은 프로세스에서 같은 CanGateway를 넘겨야 합니다. 게이트웨이를 두 개 띄우면
  하트비트·DRIVE_CMD가 두 곳에서 나가 STM32 판단이 꼬입니다.

안전
  - Wi-Fi는 정지 요청을 늦게 전달할 수 있지만, 비상정지(장애물·하트비트·기울기)는 STM32가 CAN만으로
    처리하므로 영향이 없습니다. 브리지는 모터 출력을 직접 바꾸지 않고 speed_scale만 알려 줍니다.
"""
import logging
import threading
import time

from . import protocol
from .navigator import Navigator

log = logging.getLogger("saypark.bridge")

STOP_REASON_OPERATOR = 3      # DBC VAL_ 272 StopReason 3 "OPERATOR"
ESTOP_NAMES = {0: "NONE", 1: "OBSTACLE", 2: "HEARTBEAT_TIMEOUT", 3: "STOP_REQUEST", 4: "TILT", 5: "COLLISION"}
STOPPED_STATES = (protocol.NAV_ARRIVED, protocol.NAV_AVOID_STOP, protocol.NAV_VOICE_STOP, protocol.NAV_FAILED)


class SayParkBridge(object):
    def __init__(self, gateway, link, navigator=None, stop_reason=STOP_REASON_OPERATOR,
                 hb_timeout=protocol.PI_HEARTBEAT_TIMEOUT_S, clock=time.monotonic):
        self.gateway = gateway
        self.link = link
        self.nav = navigator or Navigator()
        self.stop_reason = stop_reason
        self.hb_timeout = hb_timeout
        self.clock = clock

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
        """주행 코드가 기본 출력에 곱할 값. 목표 칸에 다가가면 0.5, 멈춘 상태면 0"""
        return 1.0 if self.decision is None else self.decision.speed_scale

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
                self._apply(self.nav.step(recv_time))

    def _on_goal(self, msg, recv_time):
        recv_time = self.clock()        # 판단과 같은 시계 사용
        with self._lock:
            changed = self.nav.set_goal(msg["action"], msg.get("slot"), msg.get("avoid"), recv_time)
            if changed:
                self._note(recv_time, "목표 {} 칸={} 피할 색={}".format(msg["action"], msg.get("slot"), msg.get("avoid")))
                self._apply(self.nav.step(recv_time))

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
                if self.nav.state not in STOPPED_STATES:
                    # 목표만 취소하고 선 따라가기로 돌아감. 이미 멈춰 있으면 멈춘 채로 둠(안전한 쪽)
                    self.nav.cancel(protocol.NAV_PI_LOST)
            self._apply(self.nav.step(now))
            body = self.status_body()
        self.link.publish(protocol.TOPIC_NAV_STATUS, body)
        return body

    def status_body(self):
        active, cause = self._estop()
        return protocol.nav_status_body(self.nav.state, self.nav.goal_slot, self.nav.avoid, active,
                                        ESTOP_NAMES.get(cause, str(cause)), self.pi_link,
                                        self.decision.detail if self.decision else "")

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
