"""시험 노드(rear_node.py)에 웹 명령 연결을 붙임. rear_node.py에서는 node.start() 뒤에 web_hook.attach(node) 한 줄만 부름.
웹·인터넷·키에 문제가 있으면 기록만 남기고 다시 시도하며, 노드의 다른 동작에는 영향을 주지 않음."""
import logging, threading, time

KEY = '~/firebase-key.json'
log = logging.getLogger('saypark.webhook')
bridge = None


def attach(node, make_tables=None):
    def connect():
        global bridge
        while True:
            try:
                from saypark_pi.web_bridge import FirestoreTables, WebBridge
                bridge = WebBridge(node, (make_tables or (lambda: FirestoreTables(KEY)))(), need_car=True).start()
                log.info('웹 연결 시작')
                return
            except Exception as x:
                log.warning('웹 연결 실패, 10초 뒤 다시: %s', type(x).__name__)
                time.sleep(10)
    threading.Thread(target=connect, name='web-connect', daemon=True).start()
