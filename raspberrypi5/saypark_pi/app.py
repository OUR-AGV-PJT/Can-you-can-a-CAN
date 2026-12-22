"""SayPark Pi 5 노드 (음성 명령 + 색 칸 인식 + 안내)

스레드
  - 하트비트: 100ms마다 PI_HEARTBEAT (STT·비전·TTS 상태 포함)
  - 비전    : 100ms마다 뒤 카메라 프레임 → SlotDetector(목표 색 우선) → SLOT_STATUS
  - 감시    : NAV_STATUS가 1초 넘게 안 오면 "Jetson 연결 끊김" 안내
  - 음성    : push-to-talk로 녹음 → STT → handle_text() (메인 스레드 또는 __main__에서 호출)

안전 원칙 (SAYPARK.md 6장)
  - Pi 5는 모터 명령을 보내지 않습니다. 목표(NAV_GOAL)와 정지 요청(PI_STOP)만 보냅니다.
  - "정지·멈춰"는 LLM 없이 바로 PI_STOP을 보냅니다. 다만 STT 지연(1~2초)이 있어
    비상정지(STM32 단독, 약 61ms)를 대신하지 않습니다.
"""
import logging
import threading
import time

from . import protocol
from .voice import AsyncSpeaker, goal_message, goal_name, nav_message

log = logging.getLogger("saypark.app")


class SayParkNode(object):
    def __init__(self, link, parser, speaker, detector=None, camera=None, stt=None, recorder=None,
                 clock=time.monotonic):
        self.link = link
        self.parser = parser
        self.speaker = speaker if isinstance(speaker, AsyncSpeaker) else AsyncSpeaker(speaker)
        self.detector = detector
        self.camera = camera
        self.stt = stt
        self.recorder = recorder
        self.clock = clock

        self.nav_status = None          # 마지막 NAV_STATUS
        self.nav_status_time = None
        self.jetson_alive = False
        self.last_slot = None
        self.last_slot_time = None
        self.goal_color = None          # 마지막으로 보낸 색 목표 (비전이 이 색 칸을 우선 보고)
        self.vision_state = "off" if detector is None else "ok"
        self.history = []               # (문장, Command) 최근 기록
        self.stop_seq = 0               # 정지 명령 횟수. 해석 중에 정지가 들어왔는지 확인할 때 씀
        self._send_lock = threading.Lock()

        self._running = False
        self._threads = []
        link.subscribe(protocol.TOPIC_NAV_STATUS, self._on_nav_status)

    # ================================================================ 시작·종료
    def start(self):
        self.link.start()
        self._running = True
        self._spawn(self._heartbeat_loop, "saypark-hb")
        if self.detector is not None and self.camera is not None:
            self._spawn(self._vision_loop, "saypark-vision")
        self._spawn(self._watch_loop, "saypark-watch")
        return self

    def stop(self):
        self._running = False
        for th in self._threads:
            th.join(1.0)
        if self.camera is not None:
            self.camera.close()
        self.link.stop()

    def _spawn(self, target, name):
        th = threading.Thread(target=target, name=name)
        th.daemon = True
        th.start()
        self._threads.append(th)

    # ================================================================ 음성 명령
    def listen_once(self, wait_release):
        """push-to-talk 한 번: wait_release()가 돌아올 때까지 녹음 → STT → 명령 처리"""
        stt_start = self.clock()
        wav = None
        if self.recorder is not None:
            self.recorder.start()
            wait_release()
            wav = self.recorder.stop()
        try:
            text = self.stt.transcribe(wav) if self.stt is not None else ""
        except (KeyboardInterrupt, EOFError):
            raise
        except Exception:               # STT·입력 오류 한 번으로 노드가 끝나지 않게
            log.exception("음성 인식(입력) 오류")
            text = ""
        stt_ms = round((self.clock() - stt_start) * 1000, 1)
        if not text:
            self.speaker.say("잘 듣지 못했습니다. 다시 말씀해 주세요.")
            self.link.publish(protocol.TOPIC_PI_VOICE, protocol.voice_body("", protocol.VOICE_STT_FAIL, stt_ms))
            return None
        return self.handle_text(text, stt_ms)

    def handle_text(self, text, stt_ms=None, stop_seq=None, check=None):
        """인식한 문장을 명령으로 바꿔 Jetson에 보내고 안내합니다. Command를 돌려줍니다.

        음성과 웹(web_bridge)이 서로 다른 스레드에서 부릅니다. 문장을 해석하는 동안 다른 쪽에서 정지가
        들어왔으면 주행 명령을 보내지 않고 None을 돌려줍니다. stop_seq는 명령을 받은 시점의 self.stop_seq
        check(cmd): 주행 명령을 보내기 직전에 부르는 함수. 이유(문자열)를 돌려주면 보내지 않고 cmd.refused에 남깁니다.
        """
        stop_seq = self.stop_seq if stop_seq is None else stop_seq
        cmd = self.parser.parse(text)
        with self._send_lock:
            if cmd.kind == "stop":
                self.stop_seq += 1
            elif cmd.kind == "goal" and cmd.action != "status" and stop_seq != self.stop_seq:
                log.info("'%s' 취소: 해석 중에 정지 명령이 들어옴", text)
                return None
            if check is not None and cmd.kind == "goal" and cmd.action != "status":
                cmd.refused = check(cmd)
                if cmd.refused:
                    log.info("'%s' 거절: %s", text, cmd.refused)
                    return cmd
            return self._send(cmd, text, stt_ms)

    def _send(self, cmd, text, stt_ms):
        self.history = (self.history + [(text, cmd)])[-20:]
        if cmd.kind == "stop":
            self.link.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True, "voice_keyword"))
            self.speaker.say("정지합니다.")
            result = protocol.VOICE_KEYWORD_STOP
        elif cmd.kind == "goal":
            if cmd.action == "resume":
                # 음성 정지·도착 정지를 풀고 다시 출발 (Jetson이 STOP_REQUEST를 해제)
                self.link.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(False, "voice_resume"))
            self.link.publish(protocol.TOPIC_NAV_GOAL, cmd.goal_body())
            if cmd.action == "park":
                self.goal_color = cmd.color
            elif cmd.action == "go":
                self.goal_color = None
            if cmd.action == "status":
                self.speaker.say(self.status_sentence())
            else:
                self.speaker.say(goal_message(cmd.action, cmd.slot, cmd.avoid, cmd.color))
            result = protocol.VOICE_OK
        else:
            self.speaker.say("명령을 이해하지 못했습니다. 다시 말씀해 주세요.")
            result = protocol.VOICE_LLM_FAIL if cmd.error.startswith("LLM") else protocol.VOICE_UNKNOWN
        self.link.publish(protocol.TOPIC_PI_VOICE, protocol.voice_body(
            text, result, stt_ms, cmd.parse_ms, cmd.used_llm, cmd.log_dict()))
        log.info("음성 '%s' → %s (%s, %s%s, %.0fms)", text, cmd, result, cmd.source or "-",
                 " 원격 실패→로컬" if cmd.llm_fallback else "", cmd.parse_ms)
        return cmd

    def status_sentence(self):
        st = self.nav_status
        if not self.jetson_alive or st is None:
            return "Jetson과 연결되어 있지 않습니다."
        names = {"IDLE": "목표 없이 선을 따라가는 중", "SEARCH": "{}을 찾는 중",
                 "FOUND": "{}을 찾아 후진을 기다리는 중", "REVERSING": "{}으로 후진하는 중",
                 "PARKED": "{}에 주차한 상태", "PARK_FAILED": "주차하지 못하고 멈춘 상태",
                 "AVOID_STOP": "피할 칸에서 멈춘 상태",
                 "VOICE_STOP": "음성 정지 상태", "PI_LOST": "통신 끊김으로 목표를 취소한 상태",
                 "FAILED": "목표 칸을 찾지 못한 상태"}
        sentence = names.get(st["state"], st["state"]).format(goal_name(st.get("goal_color"), st.get("goal_slot")))
        if st.get("estop"):
            sentence += ", 비상정지 중"
        return "지금은 {}입니다.".format(sentence)

    # ================================================================ 수신
    def _on_nav_status(self, msg, recv_time):
        prev = self.nav_status
        self.nav_status = msg
        self.nav_status_time = self.clock()
        if not self.jetson_alive:
            self.jetson_alive = True
            log.info("Jetson NAV_STATUS 수신 시작")
        if prev is None or (prev["state"], prev["estop"], prev["estop_cause"]) != (
                msg["state"], msg["estop"], msg["estop_cause"]):
            sentence = nav_message(msg)
            if sentence:
                self.speaker.say(sentence)

    # ================================================================ 주기 작업
    def heartbeat_body(self):
        return protocol.heartbeat_body(
            stt=self.stt.health() if self.stt is not None else "off",
            vision=self.vision_state,
            tts=self.speaker.tts.health())

    def vision_step(self):
        frame = self.camera.read()
        if frame is None:
            self.vision_state = "no_frame"
            obs_body = protocol.slot_body(False)
        else:
            self.vision_state = "ok"
            self.last_slot = self.detector.detect(frame, prefer=self.goal_color)
            self.last_slot_time = self.clock()
            obs_body = self.last_slot.body()
        self.link.publish(protocol.TOPIC_SLOT_STATUS, obs_body)

    def check_jetson(self, now=None):
        now = self.clock() if now is None else now
        if self.jetson_alive and (self.nav_status_time is None
                                  or now - self.nav_status_time > protocol.NAV_STATUS_TIMEOUT_S):
            self.jetson_alive = False
            log.warning("Jetson NAV_STATUS 끊김")
            self.speaker.say("Jetson과 연결이 끊겼습니다.")
        return self.jetson_alive

    def _heartbeat_loop(self):
        self._periodic(protocol.HEARTBEAT_PERIOD_S,
                       lambda: self.link.publish(protocol.TOPIC_PI_HEARTBEAT, self.heartbeat_body()))

    def _vision_loop(self):
        self._periodic(protocol.SLOT_PERIOD_S, self.vision_step)

    def _watch_loop(self):
        self._periodic(0.2, self.check_jetson)

    def _periodic(self, period, step):
        next_time = time.monotonic()
        while self._running:
            try:
                step()
            except Exception:
                log.exception("주기 작업 오류")
            next_time += period
            delay = next_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_time = time.monotonic()    # 밀렸으면 따라잡지 않고 다시 시작
