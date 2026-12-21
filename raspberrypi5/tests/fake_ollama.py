"""시험용 가짜 Ollama 서버 (http.server, 스레드)

mode
  - "ok"   : /api/generate에 reply를 response로 돌려줌
  - "slow" : delay_s만큼 기다렸다가 답함 (원격 서버가 느린 경우)
  - "error": HTTP 500
  - "bad"  : JSON이 아닌 본문
끊긴 서버는 close()한 뒤의 주소(아무도 듣지 않는 포트)로 흉내 냅니다.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeOllama(object):
    def __init__(self, mode="ok", reply='{"action": "park", "slot": 3, "avoid": []}', delay_s=0.0):
        self.mode = mode
        self.reply = reply
        self.delay_s = delay_s
        self.requests = []          # 받은 요청 본문(dict)
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                owner.requests.append(body)
                if owner.mode == "slow":
                    time.sleep(owner.delay_s)
                if owner.mode == "error":
                    self.send_response(500)
                    self.end_headers()
                    return
                data = b"not json" if owner.mode == "bad" else json.dumps(
                    {"model": body.get("model"), "response": owner.reply, "done": True}).encode("utf-8")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:     # 클라이언트가 시간 초과로 먼저 끊은 경우
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:{}".format(self.server.server_address[1])
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05})
        self._thread.daemon = True
        self._thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(1.0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def dead_url():
    """방금 닫은 서버 주소 (연결 거부되는 원격 서버)"""
    srv = FakeOllama()
    url = srv.url
    srv.close()
    return url
