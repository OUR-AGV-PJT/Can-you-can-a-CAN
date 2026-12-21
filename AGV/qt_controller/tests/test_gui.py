"""Qt 원격 제어기 자동 점검 (창을 띄우지 않고 위젯을 직접 조작합니다).

실행: python tests/test_gui.py [캡처 저장 폴더]
- 버튼 7개 연결, commandData 형식, 최근 15개 유지, START/STOP 스레드, LLM 비동기 호출을 확인합니다.
- Ollama(agv-qwen3)가 실행 중이면 LLM 결과까지 확인하고, 아니면 오류 처리 경로를 확인합니다.
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

from PySide6.QtWidgets import QApplication   # noqa: E402

import mainwindow                              # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print("[{}] {} {}".format("PASS" if ok else "FAIL", name, detail))


def pump(seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until else True


def main(out_dir):
    app = QApplication.instance() or QApplication(sys.argv)
    win = mainwindow.MainWindow()
    ui = win.ui
    check("창 크기 800x480 고정", win.minimumSize() == win.maximumSize() and win.width() == 800)
    check("Firebase 상태 표시", bool(ui.statusbar.currentMessage()), ui.statusbar.currentMessage())

    # 1) STOP 상태에서 버튼 → 기록만, 업로드 스레드 없음
    ui.goBtn.click()
    check("Go 버튼 commandData 생성", win.commandDataList[-1]["cmd_string"] == "Go", str(win.commandDataList[-1]))
    d = win.commandDataList[-1]
    check("commandData 필드 형식", set(d) == {"time", "cmd_string", "arg_string", "is_finish"} and
          re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$", d["time"]) and d["is_finish"] == 1)

    # 2) START → 화면 갱신·업로드 스레드 시작
    ui.startBtn.click()
    check("START → STOP 표시", ui.startBtn.text() == "STOP")
    check("UI 갱신 스레드 실행", win.update_thread.isRunning())
    check("업로드 스레드 실행", win.fs_thread.isRunning())
    for btn in (ui.leftBtn, ui.midBtn, ui.rightBtn, ui.backBtn, ui.goBtn):
        btn.click()
    pump(0.5)
    text = ui.commandTable.toPlainText()
    check("commandTable 표시 (5개 버튼)", all(k in text for k in ("Left", "Mid", "Right", "Back")), "\n" + text)
    for _ in range(20):
        ui.goBtn.click()
    pump(0.4)
    check("최근 15개만 유지", len(win.commandDataList) == 15 and
          len(ui.commandTable.toPlainText().splitlines()) == 15)
    if mainwindow.db is None:
        msg = ui.statusbar.currentMessage()
        check("키 없을 때 업로드 생략 처리", "업로드" in msg, msg)

    # 3) LLM Prompt (비동기)
    ui.LLMPrompt.setPlainText("A구역 상자를 B구역으로 옮겨줘")
    t0 = time.monotonic()
    ui.enterBtn.click()
    responsive = pump(0.05) and not ui.enterBtn.isEnabled()
    check("LLM 호출 중 GUI 응답 유지(버튼 잠금)", responsive)
    done = pump(90, until=lambda: ui.enterBtn.isEnabled())
    sensing = ui.sensingTable.toPlainText()
    llm_ok = "[LLM]" in sensing and "deliver" in sensing
    check("LLM 응답 수신", done and ("[LLM" in sensing), "{:.1f}s".format(time.monotonic() - t0))
    if llm_ok:
        check("LLM 명령 commandData 기록", win.commandDataList[-1]["cmd_string"] == "llm_deliver",
              str(win.commandDataList[-1]))
    else:
        print("   (Ollama 미실행 또는 다른 응답) sensingTable:", sensing.strip()[-200:])

    pump(0.3)
    os.makedirs(out_dir, exist_ok=True)
    shot = os.path.join(out_dir, "02_Qt_원격제어기_실행화면.png")
    win.grab().save(shot)
    check("화면 캡처 저장", os.path.getsize(shot) > 10000, shot)

    # 4) STOP → 스레드 정지, 창 닫기 정리
    ui.startBtn.click()
    # 업로드 스레드는 큐에 남은 요청을 모두 올린 뒤 종료하므로, 실제 Firestore 연결 시 수 초가 걸립니다.
    stopped = pump(30, until=lambda: not win.update_thread.isRunning() and not win.fs_thread.isRunning())
    check("STOP → 스레드 정지 (남은 업로드 처리 후)", stopped and not win.fs_thread.queue)
    win.close()
    print("\n결과: {}/{} 통과".format(sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "docs")))
