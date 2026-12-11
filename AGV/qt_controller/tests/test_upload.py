"""Firestore 업로드 경로 점검 (가짜 Firestore 객체 사용, 실제 키·네트워크 불필요).

실행: python tests/test_upload.py
- START 상태에서 버튼을 연달아 눌러도 commandTable 컬렉션에 고유 문서 ID로 모두 저장되는지 확인합니다.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

from PySide6.QtWidgets import QApplication   # noqa: E402

import mainwindow                              # noqa: E402

saved = []


class FakeDoc(object):
    def __init__(self, collection, doc_id):
        self.collection, self.doc_id = collection, doc_id

    def set(self, data):
        saved.append((self.collection, self.doc_id, dict(data)))


class FakeCollection(object):
    def __init__(self, name):
        self.name = name

    def document(self, doc_id):
        return FakeDoc(self.name, doc_id)


class FakeDB(object):
    def collection(self, name):
        return FakeCollection(name)


def main():
    mainwindow.db = FakeDB()
    app = QApplication.instance() or QApplication(sys.argv)
    win = mainwindow.MainWindow()
    win.ui.startBtn.click()
    done = []
    win.fs_thread.upload_complete.connect(done.append)
    for button in (win.ui.goBtn, win.ui.goBtn, win.ui.leftBtn, win.ui.backBtn):
        button.click()
    end = time.monotonic() + 3
    while time.monotonic() < end and len(done) < 4:
        app.processEvents()
        time.sleep(0.01)
    win.ui.startBtn.click()
    win.close()
    ids = [doc_id for _c, doc_id, _d in saved]
    ok = (len(saved) == 4 and len(done) == 4 and len(set(ids)) == 4
          and {c for c, _i, _d in saved} == {"commandTable"}
          and [d["cmd_string"] for _c, _i, d in saved] == ["Go", "Go", "Left", "Back"])
    print("[{}] Firestore 업로드 {}건, 고유 문서 ID, 순서 유지".format("PASS" if ok else "FAIL", len(saved)))
    for item in saved:
        print("   ", item)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
