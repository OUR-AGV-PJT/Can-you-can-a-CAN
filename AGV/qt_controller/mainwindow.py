# This Python file uses the following encoding: utf-8
"""PJT13 GUI 원격 제어기 (Qt for Python / PySide6).

강의 구성
- 버튼으로 commandData {time, cmd_string, arg_string, is_finish}를 만들고 commandTable에 최근 15개를 표시합니다.
- START를 누르면 UI 갱신 스레드(UpdateThread)와 Firestore 업로드 스레드(UploadData)가 함께 시작합니다.
- 버튼 명령은 Firestore commandTable 컬렉션에 시간을 문서 ID로 업로드합니다.
추가 구현
- LLM Prompt: PJT12에서 만든 온디바이스 모델(agv-qwen3, Ollama)이 문장을 명령 JSON으로 바꿉니다.
  LLM 호출은 LlmThread에서 처리해 응답을 기다리는 동안에도 화면이 멈추지 않습니다.
- Firebase 비공개 키(ssafy_embedded.json)가 없으면 업로드만 끄고 나머지 기능은 그대로 동작합니다.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime

import pytz
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QMainWindow

# Important:
# You need to run the following command to generate the ui_form.py file
#     pyside6-uic form.ui -o ui_form.py
from ui_form import Ui_MainWindow

HERE = os.path.dirname(os.path.abspath(__file__))

# 한국 시간대 (Asia/Seoul)
korea_timezone = pytz.timezone("Asia/Seoul")

# 서비스 계정 키 파일 경로. 키는 절대 외부에 공개하지 않습니다 (.gitignore로 제외).
KEY_PATH = os.environ.get("FIREBASE_KEY", os.path.join(HERE, "ssafy_embedded.json"))
OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
LLM_MODEL = os.environ.get("LLM_MODEL", "agv-qwen3")
HISTORY = 15
# 차량 상태를 받을 MQTT 브로커 "주소[:포트]". 비워 두면 받지 않습니다.
SAYPARK_BROKER = os.environ.get("SAYPARK_BROKER", "")
NAV_TOPIC = "saypark/nav/status"

# 파스텔 디자인 (Figma 파일 "PJT13 Qt Remote Controller - Pastel"의 색을 그대로 옮겼습니다)
UI_FONTS = ["Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic", "Segoe UI", "DejaVu Sans"]
MONO_FONTS = ["Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans KR"]
STYLE_SHEET = """
#centralwidget {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #FBEFF4, stop:0.45 #F7F3FC, stop:1 #EAF3FC);
}
QLabel { color: #4A4560; background: transparent; }
#logoLabel { background: #CDB8F0; color: white; border-radius: 10px; font-size: 16px; font-weight: 800; }
#titleLabel { font-size: 18px; font-weight: 800; }
#subtitleLabel, #commandHint { color: #8B86A3; font-size: 11px; }
#fbPill, #llmPill { border-radius: 12px; font-size: 11px; font-weight: 600; }
#fbPill[state="ok"] { background: #E2F5EC; color: #2F7A5B; }
#fbPill[state="off"] { background: #F1EEF6; color: #8B86A3; }
#llmPill[state="ready"] { background: #FFEDE4; color: #A3573A; }
#llmPill[state="busy"] { background: #FFF1C2; color: #8A6A12; }
#llmPill[state="error"] { background: #FDE3EA; color: #A23A5A; }

#commandCard, #sensingCard, #driveCard, #llmCard {
    background: #FFFFFF; border: 1px solid #ECE6F5; border-radius: 18px;
}
#label, #label_2, #label_3, #driveLabel { font-size: 14px; font-weight: 800; }
#commandChip { background: #CDB8F0; border-radius: 4px; }
#sensingChip { background: #9CC8EE; border-radius: 4px; }
#driveChip { background: #8FD3B4; border-radius: 4px; }
#llmChip { background: #F2D27A; border-radius: 4px; }

QPlainTextEdit {
    border: none; border-radius: 12px; padding: 6px 8px;
    color: #4A4560; font-size: 11px; selection-background-color: #E4DAF7;
}
#commandTable { background: #FBF9FE; }
#sensingTable { background: #F8FBFE; }
QTextEdit#LLMPrompt {
    background: #FFFCF2; border: 1.5px solid #F3E3A8; border-radius: 12px;
    padding: 6px 8px; color: #4A4560; font-size: 12px;
}
QTextEdit#LLMPrompt:focus { border-color: #E8C960; }

QPushButton {
    border: 2px solid #FFFFFF; border-radius: 14px;
    font-size: 14px; font-weight: 700; color: #4A4560; background: #CDB8F0;
}
QPushButton:pressed { padding-top: 3px; }
QPushButton:disabled { background: #E7E3EE; color: #A9A4BB; }
#goBtn { background: #BFE8D6; color: #2F7A5B; }
#goBtn:hover { background: #ADE0C9; }
#leftBtn, #rightBtn { background: #C9E2F7; color: #2D6A99; }
#leftBtn:hover, #rightBtn:hover { background: #B6D7F3; }
#midBtn { background: #F9C9D6; color: #A23A5A; border-radius: 22px; }
#midBtn:hover { background: #F5B6C7; }
#backBtn { background: #FFD9C7; color: #A3573A; }
#backBtn:hover { background: #FFC9B1; }
#enterBtn { background: #CDB8F0; color: #5B3FA3; border-radius: 12px; }
#enterBtn:hover { background: #BFA6EC; }
#startBtn { border-radius: 18px; }
#startBtn[running="false"] { background: #BFE8D6; color: #2F7A5B; }
#startBtn[running="false"]:hover { background: #ADE0C9; }
#startBtn[running="true"] { background: #F9C9D6; color: #A23A5A; }
#startBtn[running="true"]:hover { background: #F5B6C7; }

QStatusBar { background: #EFE8FB; color: #6B5E8E; font-size: 11px; min-height: 24px; }
QStatusBar::item { border: none; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 2px; }
QScrollBar::handle:vertical { background: #DCD2EE; border-radius: 3px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QScrollBar:horizontal { height: 0; }
"""

db = None
FIREBASE_STATUS = "Firebase 키 없음 → 업로드 끔"
if os.path.isfile(KEY_PATH):
    try:
        import firebase_admin
        from firebase_admin import credentials, firestore

        cred = credentials.Certificate(KEY_PATH)
        # Firebase Admin SDK 초기화 / Firestore 클라이언트 초기화
        firebase_admin.initialize_app(cred)
        db = firestore.client()
        FIREBASE_STATUS = "Firebase 연결됨"
    except Exception as error:  # 키 형식 오류 등
        FIREBASE_STATUS = "Firebase 초기화 실패: {}".format(error)


# UI Update용 스레드
class UpdateThread(QThread):
    # UI 갱신을 위한 Signal
    update_signal = Signal()

    def __init__(self):
        super().__init__()
        # 객체 생성되자마자 동작
        self.running = True

    # start 받으면 바로 동작
    def run(self):
        while self.running:
            self.update_signal.emit()   # UI 갱신 요청
            time.sleep(0.1)             # 0.1초마다 반복

    # stop 받으면 정지
    def stop(self):
        self.running = False


# Firestore 업로드용 스레드
class UploadData(QThread):
    # 업로드 완료 시 메인 스레드로 문서 ID 전달하는 Signal
    upload_complete = Signal(str)
    upload_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.running = True
        # 업로드 대기 데이터 저장용 리스트
        self.queue = []

    def run(self):
        while self.running or self.queue:
            # 업로드 요청이 있으면
            if self.queue:
                # 큐에서 맨 앞 요청 꺼내기 (FIFO)
                item = self.queue.pop(0)
                # Firestore 업로드 처리
                self.upload_to_firestore(item)
            # 과도한 CPU 사용 방지용 딜레이
            time.sleep(0.05)

    # 명령 버튼 누르면 호출
    def request_upload(self, collection, document_id, data):
        # 업로드 요청을 큐에 추가
        self.queue.append((collection, document_id, data))

    def upload_to_firestore(self, item):
        # 업로드 정보 파싱
        collection, document_id, data = item
        if db is None:
            self.upload_failed.emit("{} (업로드 꺼짐)".format(document_id))
            return
        try:
            # Firestore 문서 참조 / 문서에 데이터 저장
            doc_ref = db.collection(collection).document(document_id)
            doc_ref.set(data)
            print(f"[Firestore] {collection}/{document_id} 저장됨")
            # 업로드 완료 Signal 발생
            self.upload_complete.emit(document_id)
        except Exception as e:
            print("Firestore 업로드 오류:", e)
            self.upload_failed.emit("{} ({})".format(document_id, e))

    def stop(self):
        self.running = False


# LLM 호출용 스레드 (응답을 기다리는 동안 GUI가 멈추지 않도록 분리)
class LlmThread(QThread):
    finished_signal = Signal(str, str)   # (입력 문장, 결과 JSON 문자열 또는 오류)

    def __init__(self, prompt):
        super().__init__()
        self.prompt = prompt

    def run(self):
        payload = json.dumps({"model": LLM_MODEL, "prompt": self.prompt, "stream": False,
                              "think": False}).encode("utf-8")
        request = urllib.request.Request(OLLAMA_URL + "/api/generate", data=payload,
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                text = json.loads(response.read().decode("utf-8")).get("response", "").strip()
            self.finished_signal.emit(self.prompt, text)
        except Exception as error:
            self.finished_signal.emit(self.prompt, "ERROR: {}".format(error))


# 차량 상태 수신용 스레드 (Jetson → MQTT saypark/nav/status). 읽기만 하고 명령은 보내지 않습니다.
class SensingThread(QThread):
    sensing_signal = Signal(str)

    def __init__(self, host, port):
        super().__init__()
        self.host, self.port = host, port
        self.running = True
        self.last = 0.0

    def run(self):
        import paho.mqtt.client as mqtt
        try:                                # paho-mqtt 2.x
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
        except AttributeError:              # paho-mqtt 1.x
            client = mqtt.Client()
        client.on_connect = lambda c, u, f, rc: c.subscribe(NAV_TOPIC)
        client.on_message = self.on_message
        client.connect_async(self.host, self.port, 10)
        client.loop_start()
        while self.running:
            time.sleep(0.1)
        client.disconnect()
        client.loop_stop()

    # 100ms마다 오지만 표에는 1초에 한 줄만 표시
    def on_message(self, client, userdata, message):
        if time.monotonic() - self.last < 1.0:
            return
        try:
            text = sensingText(json.loads(message.payload.decode("utf-8")))
        except (ValueError, AttributeError, KeyError):
            return
        self.last = time.monotonic()
        self.sensing_signal.emit(text)

    def stop(self):
        self.running = False


# NAV_STATUS를 sensingTable 한 줄로 바꿈
def sensingText(msg):
    sensors = msg.get("sensors") or {}
    parts = [msg["state"]]
    if msg.get("estop"):
        parts.append("ESTOP " + str(msg.get("estop_cause")))
    if sensors.get("front_mm") is not None:
        parts.append("{}mm".format(sensors["front_mm"]))
    if sensors.get("motor_left") is not None:
        parts.append("L{} R{}%".format(sensors["motor_left"], sensors.get("motor_right")))
    return " ".join(parts)


class MainWindow(QMainWindow):

    # commandData용 dictionary
    commandData = dict()
    # commandTable 출력용 리스트
    commandDataList = list()
    # sensingTable 출력용 리스트 (Edge Device sensing Data, LLM 결과)
    sensingDataList = list()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.commandDataList = []
        self.sensingDataList = []
        self.llm_threads = []
        self.init()

    def init(self):
        print("init")
        self.applyDesign()
        self.ui.statusbar.showMessage("{} | LLM: {} @ {}".format(FIREBASE_STATUS, LLM_MODEL, OLLAMA_URL))

    # 파스텔 디자인 적용 (글꼴, 스타일시트, 카드 그림자, 상태 표시)
    def applyDesign(self):
        font = QFont()
        font.setFamilies(UI_FONTS)
        self.setFont(font)
        mono = QFont()
        mono.setFamilies(MONO_FONTS)
        mono.setStyleHint(QFont.Monospace)
        for table in (self.ui.commandTable, self.ui.sensingTable):
            table.setFont(mono)
        self.setStyleSheet(STYLE_SHEET)
        for card in (self.ui.commandCard, self.ui.sensingCard, self.ui.driveCard, self.ui.llmCard):
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(24)
            shadow.setOffset(0, 4)
            shadow.setColor(QColor(107, 84, 153, 30))
            card.setGraphicsEffect(shadow)
        self.ui.statusbar.setSizeGripEnabled(False)
        self.setPill(self.ui.fbPill, "ok" if db is not None else "off",
                     "● Firebase ON" if db is not None else "○ Firebase OFF")
        self.setPill(self.ui.llmPill, "ready", "● LLM Ready")
        self.setRunning(False)

    # 동적 속성으로 색을 바꾼 뒤 스타일을 다시 계산합니다.
    def setPill(self, pill, state, text):
        pill.setText(text)
        pill.setProperty("state", state)
        pill.style().unpolish(pill)
        pill.style().polish(pill)

    def setRunning(self, running):
        btn = self.ui.startBtn
        btn.setText("STOP" if running else "START")
        btn.setProperty("running", "true" if running else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    # commandData를 만드는 함수 (명령어, arg, 명령수행여부)
    def makeCommandData(self, str, arg, finish):
        current_time = datetime.now(korea_timezone)
        self.commandData["time"] = current_time.strftime("%Y-%m-%d %H:%M:%S")
        self.commandData["cmd_string"] = str
        self.commandData["arg_string"] = arg
        self.commandData["is_finish"] = finish
        return self.commandData

    def settingUI(self):
        # 내용이 바뀌지 않았으면 다시 그리지 않습니다 (깜빡임·스크롤 초기화 방지).
        state = (len(self.commandDataList), self.commandDataList[-1]["time"] if self.commandDataList else "",
                 id(self.commandDataList[-1]) if self.commandDataList else 0, len(self.sensingDataList),
                 self.sensingDataList[-1] if self.sensingDataList else "")
        if state == getattr(self, "_drawn", None):
            return
        self._drawn = state
        # commandTable 초기화
        self.ui.commandTable.clear()
        # commandDataList 요소 하나씩 포매팅
        for i in range(len(self.commandDataList)):
            msg = "%3d | %s | %6s | %3s | %3d" % (
                i, self.commandDataList[i]["time"],
                self.commandDataList[i]["cmd_string"],
                self.commandDataList[i]["arg_string"],
                self.commandDataList[i]["is_finish"])
            # commandTable에 표시
            self.ui.commandTable.appendPlainText(msg)
        # sensingTable 표시
        self.ui.sensingTable.clear()
        for line in self.sensingDataList:
            self.ui.sensingTable.appendPlainText(line)
        # 최신 항목이 보이도록 맨 아래로 스크롤
        for table in (self.ui.commandTable, self.ui.sensingTable):
            bar = table.verticalScrollBar()
            bar.setValue(bar.maximum())

    # 반복되는 동작을 함수로 처리
    def recordCommand(self, name, arg=100):
        self.commandData = self.makeCommandData(name, arg, 1)
        print(self.commandData)
        self.commandDataList.append(self.commandData)
        # 최신 15개 명령어만 남기기
        self.commandDataList = self.commandDataList[-HISTORY:]

        # Firestore 업로드 요청 (START 상태일 때만 업로드 스레드가 있음)
        if hasattr(self, "fs_thread") and self.fs_thread.isRunning():
            # 같은 초에 여러 번 눌러도 덮어쓰지 않도록 문서 ID에만 밀리초와 순번을 붙입니다.
            self.upload_seq = getattr(self, "upload_seq", 0) + 1
            ms = datetime.now(korea_timezone).strftime("%f")[:3]
            doc_id = "{}.{}_{:04d}".format(self.commandData["time"], ms, self.upload_seq)
            self.fs_thread.request_upload("commandTable", doc_id, self.commandData.copy())

        # 기존 명령 초기화
        self.commandData = dict()

    def addSensing(self, text):
        stamp = datetime.now(korea_timezone).strftime("%H:%M:%S")
        self.sensingDataList.append("{} | {}".format(stamp, text))
        self.sensingDataList = self.sensingDataList[-HISTORY:]

    def go(self):
        self.recordCommand(self.sender().text())

    def mid(self):
        self.recordCommand(self.sender().text())

    def back(self):
        self.recordCommand(self.sender().text())

    def left(self):
        self.recordCommand(self.sender().text())

    def right(self):
        self.recordCommand(self.sender().text())

    # LLM에 프롬프트 전달
    def enter(self):
        prompt = self.ui.LLMPrompt.toPlainText().strip()
        if not prompt:
            self.ui.statusbar.showMessage("LLM Prompt가 비어 있습니다.")
            return
        print("enter:", prompt)
        self.ui.enterBtn.setEnabled(False)
        self.setPill(self.ui.llmPill, "busy", "● LLM 처리 중")
        self.ui.statusbar.showMessage("LLM 처리 중: {}".format(prompt))
        thread = LlmThread(prompt)
        thread.finished_signal.connect(self.llmResult)
        thread.finished.connect(lambda: self.llm_threads.remove(thread))
        self.llm_threads.append(thread)
        thread.start()

    def llmResult(self, prompt, text):
        self.ui.enterBtn.setEnabled(True)
        if text.startswith("ERROR"):
            self.setPill(self.ui.llmPill, "error", "● LLM 오류")
            self.addSensing("[LLM 오류] " + text)
            self.ui.statusbar.showMessage("LLM 호출 실패 (Ollama 실행 여부 확인)")
            self.settingUI()
            return
        self.setPill(self.ui.llmPill, "ready", "● LLM Ready")
        self.addSensing("[LLM] {} → {}".format(prompt, text))
        try:
            cmd = json.loads(text)
            action = cmd.get("action", "unknown")
            arg = "{}>{}".format(cmd.get("from") or "-", cmd.get("to") or "-")
        except (ValueError, AttributeError):
            action, arg = "unknown", "parse_error"
        if action != "unknown":
            # LLM이 해석한 명령도 버튼 명령과 같은 commandData로 기록·업로드합니다.
            self.recordCommand("llm_" + action, arg)
        self.ui.statusbar.showMessage("LLM 결과: {}".format(action))
        self.ui.LLMPrompt.clear()
        self.settingUI()

    # Firestore 업로드 완료/실패 시 메시지
    def upload(self, doc_id):
        print(f"[업로드 완료] 문서 ID: {doc_id}")
        self.ui.statusbar.showMessage("업로드 완료: {}".format(doc_id))

    def uploadFailed(self, info):
        self.ui.statusbar.showMessage("업로드 안 됨: {}".format(info))

    def start(self):
        if self.ui.startBtn.text() == "START":
            print("START")
            self.setRunning(True)
            # Thread 객체 생성 / signal과 settingUI() 연결 / Thread 시작
            self.update_thread = UpdateThread()
            self.update_thread.update_signal.connect(self.settingUI)
            self.update_thread.start()

            # Firestore Upload Thread
            self.fs_thread = UploadData()
            self.fs_thread.upload_complete.connect(self.upload)
            self.fs_thread.upload_failed.connect(self.uploadFailed)
            # 업로드 스레드 시작
            self.fs_thread.start()

            # 차량 상태 수신 Thread
            if SAYPARK_BROKER:
                host, _, port = SAYPARK_BROKER.partition(":")
                self.sensing_thread = SensingThread(host, int(port or 1883))
                self.sensing_thread.sensing_signal.connect(self.addSensing)
                self.sensing_thread.start()

        elif self.ui.startBtn.text() == "STOP":
            print("STOP")
            self.setRunning(False)
            # Thread 정지
            self.update_thread.stop()
            if hasattr(self, "sensing_thread"):
                self.sensing_thread.stop()
            # 업로드도 정지 (큐에 남은 요청은 마저 처리하고 종료)
            self.fs_thread.stop()

    def closeEvent(self, event):
        print("exit")
        if hasattr(self, "update_thread"):
            self.update_thread.stop()
            self.update_thread.quit()
            self.update_thread.wait()

        if hasattr(self, "sensing_thread"):
            self.sensing_thread.stop()
            self.sensing_thread.wait()

        # Firestore thread 종료
        if hasattr(self, "fs_thread"):
            self.fs_thread.stop()
            self.fs_thread.quit()
            self.fs_thread.wait()

        for thread in list(self.llm_threads):
            thread.wait(3000)
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    widget = MainWindow()
    widget.show()
    sys.exit(app.exec())
