"""MQTT 연결 (Pi 5 ↔ Jetson Wi-Fi)

이 파일은 raspberrypi5/saypark_pi/mqtt_link.py와 jetson/saypark/saypark_bridge/mqtt_link.py에
똑같이 들어 있습니다. Jetson(Python 3.6, paho-mqtt 1.x)과 Pi 5(Python 3.11+, paho-mqtt 2.x)에서
모두 돌아가도록 두 버전의 paho API 차이를 여기서 처리합니다.

    link = MqttLink("pi5", host="192.168.0.10")       # 브로커(mosquitto)는 Jetson에 둠
    link.subscribe(protocol.TOPIC_NAV_STATUS, on_status)   # on_status(msg, recv_time)
    link.start()
    link.publish(protocol.TOPIC_PI_STOP, protocol.stop_body(True))
    link.stop()

LocalBus/LocalLink는 같은 프로세스 안에서 MQTT 없이 주고받는 시험용 구현입니다.
"""
import logging
import threading
import time

from . import protocol

log = logging.getLogger("saypark.link")


class LinkBase(object):
    """MqttLink와 LocalLink의 공통 부분: 순번 붙이기, 수신 검사, 처리 함수 호출"""

    def __init__(self, src):
        self.src = src
        self._seq = protocol.SeqCounter()
        self._handlers = {}
        self.rx_errors = 0
        self.rx_count = 0
        self.tx_count = 0
        self.on_connection = None       # on_connection(connected: bool)
        self._connected = False

    @property
    def connected(self):
        return self._connected

    def subscribe(self, topic, handler):
        """handler(msg: dict, recv_time: float monotonic)"""
        self._handlers.setdefault(topic, []).append(handler)

    def encode(self, topic, body):
        return protocol.encode(topic, body, self.src, self._seq.next(topic))

    def _set_connected(self, value):
        if value != self._connected:
            self._connected = value
            log.info("MQTT %s", "연결됨" if value else "끊김")
            if self.on_connection is not None:
                self.on_connection(value)

    def _deliver(self, topic, payload):
        recv_time = time.monotonic()
        try:
            msg = protocol.decode(topic, payload)
        except protocol.ProtocolError as error:
            self.rx_errors += 1
            log.warning("잘못된 메시지 무시 (%s): %s", topic, error)
            return
        if msg.get("src") == self.src:
            return                      # 내가 보낸 메시지 (같은 토픽을 구독한 경우)
        self.rx_count += 1
        for handler in self._handlers.get(topic, []):
            try:
                handler(msg, recv_time)
            except Exception:           # 처리 함수 오류가 수신 스레드를 멈추지 않게
                log.exception("메시지 처리 중 오류 (%s)", topic)


class MqttLink(LinkBase):
    """paho-mqtt 1.x / 2.x 공통 래퍼. 끊기면 자동으로 다시 연결합니다."""

    def __init__(self, src, host="127.0.0.1", port=1883, keepalive=10, client_id=None):
        LinkBase.__init__(self, src)
        import paho.mqtt.client as mqtt     # 시험에서는 LocalLink를 쓰므로 여기서 가져옴
        self._mqtt = mqtt
        cid = client_id or "saypark-{}".format(src)
        try:                                # paho-mqtt 2.x
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=cid)
        except AttributeError:              # paho-mqtt 1.x (Jetson)
            self.client = mqtt.Client(client_id=cid)
        self.host = host
        self.port = port
        self.keepalive = keepalive
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)

    def start(self):
        self.client.connect_async(self.host, self.port, self.keepalive)
        self.client.loop_start()
        return self

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()
        self._set_connected(False)

    def publish(self, topic, body):
        payload = self.encode(topic, body)
        info = self.client.publish(topic, payload, qos=protocol.QOS.get(topic, 0))
        if info.rc == self._mqtt.MQTT_ERR_SUCCESS:
            self.tx_count += 1
            return True
        return False

    def _on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            log.warning("MQTT 연결 거부 rc=%s (%s:%s)", rc, self.host, self.port)
            return
        for topic in self._handlers:
            client.subscribe(topic, qos=protocol.QOS.get(topic, 0))
        self._set_connected(True)

    def _on_disconnect(self, client, userdata, rc):
        self._set_connected(False)

    def _on_message(self, client, userdata, message):
        self._deliver(message.topic, message.payload)


class LocalBus(object):
    """같은 프로세스 안의 가짜 브로커 (시험·단독 시연용)"""

    def __init__(self):
        self.links = []
        self.drop = set()               # 이 토픽은 전달하지 않음 (끊김 시험)
        self.log = []                   # (topic, payload) 보낸 기록

    def attach(self, link):
        self.links.append(link)

    def send(self, sender, topic, payload):
        self.log.append((topic, payload))
        if topic in self.drop:
            return
        for link in self.links:
            if link is not sender:
                link._deliver(topic, payload)


class LocalLink(LinkBase):
    def __init__(self, src, bus):
        LinkBase.__init__(self, src)
        self.bus = bus
        bus.attach(self)
        self._lock = threading.Lock()

    def start(self):
        self._set_connected(True)
        return self

    def stop(self):
        self._set_connected(False)

    def publish(self, topic, body):
        with self._lock:
            payload = self.encode(topic, body)
        self.tx_count += 1
        self.bus.send(self, topic, payload)
        return True
