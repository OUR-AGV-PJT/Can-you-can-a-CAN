"""녹음·음성 인식(STT)·음성 안내(TTS) (docs/SAYPARK.md 4장, WBS #100·#111·#116)

- 녹음: I2S 마이크(예: INMP441)를 ALSA 장치로 잡고 arecord로 버튼을 누르는 동안만 녹음합니다(push-to-talk).
- STT: whisper.cpp(`whisper-cli`)를 기본으로 씁니다. 모델·실행 파일 경로는 설정에서 바꿉니다.
  STT 모델 비교(#100)가 끝나면 다른 엔진은 SpeechToText를 상속해 추가합니다.
- TTS: espeak-ng(한국어)로 만들어 aplay로 USB 스피커에 냅니다. MeloTTS로 바꾸면(#116) 같은 say()만 구현합니다.

외부 프로그램을 쓰므로 PC에서는 TextInput·PrintTts로 대신해 시험합니다.
"""
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

log = logging.getLogger("saypark.voice")


# ================================================================ 녹음
class ArecordRecorder(object):
    """start()로 녹음을 시작하고 stop()에서 wav 경로를 돌려줍니다."""

    def __init__(self, device="default", rate=16000, channels=1, max_seconds=8):
        self.device = device
        self.rate = rate
        self.channels = channels
        self.max_seconds = max_seconds
        self._proc = None
        self._path = None

    def start(self):
        if self._proc is not None:
            return
        fd, self._path = tempfile.mkstemp(prefix="saypark_", suffix=".wav")
        os.close(fd)
        cmd = ["arecord", "-q", "-D", self.device, "-f", "S16_LE", "-r", str(self.rate),
               "-c", str(self.channels), "-d", str(self.max_seconds), self._path]
        self._proc = subprocess.Popen(cmd)

    def stop(self):
        if self._proc is None:
            return None
        self._proc.terminate()
        try:
            self._proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        self._proc = None
        return self._path


# ================================================================ STT
class SpeechToText(object):
    name = "base"

    def transcribe(self, wav_path):
        """wav 파일 → 문장. 실패하면 빈 문자열"""
        raise NotImplementedError

    def health(self):
        return "ok"


class WhisperCppStt(SpeechToText):
    """whisper.cpp 명령줄 실행 (예: ~/whisper.cpp/build/bin/whisper-cli, 모델 ggml-base.bin)"""
    name = "whisper.cpp"

    def __init__(self, binary="whisper-cli", model="models/ggml-base.bin", language="ko",
                 threads=4, timeout=20.0):
        self.binary = binary
        self.model = model
        self.language = language
        self.threads = threads
        self.timeout = timeout

    def health(self):
        if shutil.which(self.binary) is None and not os.path.isfile(self.binary):
            return "no_binary"
        if not os.path.isfile(self.model):
            return "no_model"
        return "ok"

    def transcribe(self, wav_path):
        cmd = [self.binary, "-m", self.model, "-l", self.language, "-t", str(self.threads),
               "-nt", "-np", "-f", wav_path]
        try:
            out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 timeout=self.timeout, check=True).stdout
        except (OSError, subprocess.SubprocessError) as error:
            log.warning("whisper.cpp 실패: %s", error)
            return ""
        return parse_whisper_output(out.decode("utf-8", "replace"))


def parse_whisper_output(text):
    """whisper-cli -nt 출력에서 인식 문장만 남깁니다 ([BLANK_AUDIO] 같은 표시 제거)."""
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line or (line.startswith("[") and line.endswith("]")):
            continue
        lines.append(line)
    return " ".join(lines).strip()


BROKEN_INPUT_MSG = "입력이 깨졌습니다. 다시 입력해 주세요."


def enable_line_editing(stdin=None):
    """키보드 입력에서 한글이 글자 단위로 지워지게 합니다.

    - readline이 있으면(리눅스·Pi 5) 불러 둡니다. input()이 readline 줄 편집을 써서 백스페이스가
      바이트가 아니라 글자 단위로 지웁니다. Windows에는 없으므로 건너뜁니다.
    - 표준입력 디코딩을 errors="replace"로 바꿔, 그래도 깨진 바이트가 남으면 예외 대신 U+FFFD로 받습니다.
    readline을 불러왔으면 True
    """
    try:
        import readline  # noqa: F401  (불러오기만 하면 input()이 줄 편집을 씀)
        loaded = True
    except ImportError:
        loaded = False
    stdin = sys.stdin if stdin is None else stdin
    try:
        stdin.reconfigure(errors="replace")
    except (AttributeError, ValueError, OSError):
        pass                            # 파이프·시험용 가짜 입력 등
    return loaded


class TextInputStt(SpeechToText):
    """마이크 없이 시험: 키보드로 친 문장을 그대로 인식 결과로 씁니다.

    한글을 백스페이스로 고치다 멀티바이트 글자 일부만 지워지면 깨진 바이트가 남아 input()이
    UnicodeDecodeError를 냅니다(Pi 5 실기, 2026-12-21). 이때 노드가 죽지 않도록 안내하고 빈 문장을
    돌려줍니다(app은 "잘 듣지 못했습니다"로 다시 묻습니다). 깨진 글자(U+FFFD)가 섞인 문장도 같은 처리입니다.
    """
    name = "text"

    def __init__(self, reader=input, notify=print, line_editing=None):
        self.reader = reader
        self.notify = notify
        if line_editing is None:
            line_editing = reader is input
        self.line_editing = enable_line_editing() if line_editing else False

    def transcribe(self, wav_path=None):
        try:
            text = self.reader("말할 문장> ")
        except EOFError:
            return ""
        except UnicodeDecodeError as error:
            log.warning("키보드 입력 디코딩 실패: %s", error)
            self.notify(BROKEN_INPUT_MSG)
            return ""
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        if "\ufffd" in text:
            log.warning("키보드 입력에 깨진 글자: %r", text)
            self.notify(BROKEN_INPUT_MSG)
            return ""
        return text.strip()


# ================================================================ TTS
class TextToSpeech(object):
    name = "base"

    def say(self, text):
        raise NotImplementedError

    def health(self):
        return "ok"


class EspeakTts(TextToSpeech):
    """espeak-ng -v ko → aplay (USB 스피커 ALSA 장치)"""
    name = "espeak-ng"

    def __init__(self, voice="ko", speed=165, device="default"):
        self.voice = voice
        self.speed = speed
        self.device = device
        self._lock = threading.Lock()

    def health(self):
        return "ok" if shutil.which("espeak-ng") and shutil.which("aplay") else "no_binary"

    def say(self, text):
        with self._lock:                # 안내가 겹치면 차례대로
            try:
                tts = subprocess.Popen(["espeak-ng", "-v", self.voice, "-s", str(self.speed), "--stdout", text],
                                       stdout=subprocess.PIPE)
                subprocess.run(["aplay", "-q", "-D", self.device], stdin=tts.stdout, timeout=20)
                tts.wait(timeout=5)
            except (OSError, subprocess.SubprocessError) as error:
                log.warning("TTS 실패: %s", error)


class PrintTts(TextToSpeech):
    """스피커 없이 시험: 화면에 출력하고 기록합니다."""
    name = "print"

    def __init__(self):
        self.spoken = []

    def say(self, text):
        self.spoken.append(text)
        print("[TTS] {}".format(text))


class AsyncSpeaker(object):
    """안내 문장을 별도 스레드에서 말합니다. 같은 문장을 짧은 시간에 반복하지 않습니다."""

    def __init__(self, tts, repeat_guard_s=3.0):
        self.tts = tts
        self.repeat_guard_s = repeat_guard_s
        self._last = {}

    def say(self, text, block=False):
        now = time.monotonic()
        if now - self._last.get(text, -1e9) < self.repeat_guard_s:
            return False
        self._last[text] = now
        if block:
            self.tts.say(text)
        else:
            th = threading.Thread(target=self.tts.say, args=(text,), name="saypark-tts")
            th.daemon = True
            th.start()
        return True


# ================================================================ 안내 문장 (#116)
COLOR_KO = {"red": "빨간색", "orange": "주황색", "yellow": "노란색", "green": "초록색", "blue": "파란색",
            "purple": "보라색"}


def color_list_ko(colors):
    return ", ".join(COLOR_KO.get(c, c) for c in colors)


def goal_name(color=None, slot=None):
    """목표 칸 이름: 색 목표면 "주황색 칸", 칸 번호 목표면 "3번 칸" """
    if color:
        return "{} 칸".format(COLOR_KO.get(color, color))
    if slot is not None:
        return "{}번 칸".format(slot)
    return "목표 칸"


def goal_message(action, slot=None, avoid=None, color=None):
    if action == "park":
        msg = "{}을 찾아 주차합니다.".format(goal_name(color, slot))
        if avoid:
            msg += " {} 칸은 피합니다.".format(color_list_ko(avoid))
        return msg
    if action == "avoid":
        return "{} 칸은 피합니다.".format(color_list_ko(avoid or []))
    if action == "resume":
        return "다시 출발합니다."
    if action == "go":
        return "선을 따라 주행합니다."
    if action == "status":
        return "현재 상태를 확인합니다."
    return ""


ESTOP_KO = {"OBSTACLE": "장애물", "HEARTBEAT_TIMEOUT": "통신 끊김", "STOP_REQUEST": "정지 요청",
            "TILT": "기울어짐", "COLLISION": "충돌"}


def nav_message(status):
    """NAV_STATUS가 바뀌었을 때 말할 문장. 말할 것이 없으면 빈 문자열"""
    state = status.get("state")
    if status.get("estop") and status.get("estop_cause") not in (None, "NONE", "STOP_REQUEST"):
        return "비상정지했습니다. 원인은 {}입니다.".format(ESTOP_KO.get(status.get("estop_cause"), "알 수 없음"))
    name = goal_name(status.get("goal_color"), status.get("goal_slot"))
    if state == "FOUND":
        return "{}을 찾았습니다. 잠시 멈춘 뒤 후진합니다.".format(name)
    if state == "REVERSING":
        return "후진을 시작합니다."
    if state == "PARKED":
        return "{}에 주차했습니다.".format(name)
    if state == "PARK_FAILED":
        detail = status.get("detail")
        return "주차하지 못하고 멈췄습니다." + (" 원인은 {}입니다.".format(detail) if detail else "")
    if state == "AVOID_STOP":
        return "피할 칸에서 멈췄습니다. 출발이라고 말하면 다시 갑니다."
    if state == "VOICE_STOP":
        return "정지했습니다."
    if state == "FAILED":
        return "목표 칸을 찾지 못했습니다."
    if state == "PI_LOST":
        return "통신이 끊겨 목표를 취소했습니다."
    return ""
