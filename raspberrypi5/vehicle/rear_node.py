"""후방 카메라 전용 칸 인식 노드 (실차 시험용).
저장소 saypark_pi를 그대로 쓰고 카메라 입력만 바꿈: camera-stream 영상, 180도 회전.
칸은 AI 모델(saypark_pi/slotnet)이 색별로 나눈 화면에서만 찾음. 색 목록도 모델의 것을 씀. 흰 바닥 색 보정은 길·매트 끝선 계산에만 씀.
명령 문장은 /tmp/saypark_cmd 파일에 쓰면 읽어서 처리.
규칙으로 이해하지 못한 문장은 LLM(Ollama agv-qwen3)이 해석. Ollama가 꺼져 있으면 재질문."""
import json, logging, os, shutil, sys, threading, time, urllib.request
import cv2, numpy as np
import paho.mqtt.client as mqtt
import parkpose
from saypark_pi import command, slotnet, vision, voice
from saypark_pi.app import SayParkNode
from saypark_pi.mqtt_link import MqttLink

CMD, OUT = '/tmp/saypark_cmd', '/tmp/park_frames'
SIZE_MIN = 0.02     # 칸을 찾는 동안: 화면의 2%보다 작은 덩어리는 버림 (바퀴 녹화에서 진짜 칸은 처음 찾은 때 2.2% 이상)
NEAR_MIN = 0.88     # 칸 아래쪽 끝이 화면 맨 아래 가까이 있어야 차 바로 뒤의 칸으로 인정


def balance(img):
    s = img[::3, ::3]                           # 3칸마다 한 점이면 중앙값에 충분함
    h = cv2.cvtColor(s, cv2.COLOR_BGR2HSV)
    m = (h[..., 1] < 70) & (h[..., 2] > 90) & (h[..., 2] < 245)
    m[:50] = False
    if m.sum() < 330:
        return img
    g = np.median(s[m], 0)
    return np.clip(img * (g.mean() / np.maximum(g, 1)), 0, 255).astype(np.uint8)


class StreamCamera(object):
    def __init__(self, url='http://127.0.0.1:8080/stream.mjpg'):
        self.url, self.jpg, self.t, self.run = url, None, 0.0, True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.run:
            try:
                s, buf = urllib.request.urlopen(self.url, timeout=2), b''
                while self.run:
                    buf += s.read(4096)
                    e = buf.rfind(b'\xff\xd9')
                    a = buf.rfind(b'\xff\xd8', 0, e) if e > 0 else -1
                    if a >= 0:
                        self.jpg, self.t, buf = buf[a:e + 2], time.monotonic(), buf[e + 2:]
            except Exception as x:
                logging.warning('stream %r', x)
                time.sleep(0.5)

    def read(self):
        # 오래된 영상이면 예외: 칸 정보를 보내지 않아 Jetson이 "정보 끊김"으로 정지
        if self.jpg is None or time.monotonic() - self.t > 0.3:
            raise RuntimeError('rear camera frame is stale')
        self.shot = self.t
        return cv2.rotate(cv2.imdecode(np.frombuffer(self.jpg, np.uint8), 1), cv2.ROTATE_180)

    def close(self):
        self.run = False


class PoseSender(object):
    """칸의 위치·방향을 시험용 주제로 보냄 (저장소 메시지 형식은 그대로 둠). age: 화면을 받은 뒤 지난 시간"""
    TOPIC = 'test/saypark/pose'

    def __init__(self, camera):
        self.cam, self.seq, self.last, self.lt, self.m = camera, 0, None, 0.0, None
        self.color = None
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='saypark-pose')
        self.c.connect_async('127.0.0.1', 1883, 10); self.c.loop_start()

    def send(self, frame, mask, color, t, blob=None, cut=(False, False), area=0.0):
        """mask: 목표 색 칸의 마스크(0/255), 목표가 없으면 None. blob: 보이는 칸 가운데의 바닥 위치 (칸이 안 보이면 None), cut: 화면 왼쪽·오른쪽 끝에서 잘렸는지"""
        r = edge = None
        if color != self.color:
            self.color, self.last = color, None
        if mask is not None:
            b = balance(frame)
            try:
                r = parkpose.find(b, self.last if time.monotonic() - self.lt < 0.6 else None, mask)
            except Exception as x:
                logging.warning('pose %r', x)
            try:
                edge = parkpose.mat_edge(b)         # 매트 끝선: 칸이 안 보일 때 옆 위치 보정용
            except Exception as x:
                logging.warning('edge %r', x)
        if r:
            self.last, self.lt = r.pop('p'), time.monotonic()
        self.seq += 1
        self.m = dict(r or {}, color=color, blob=blob, cut=cut, area=area, shot=round(t, 3), seen=r is not None, edge=edge, seq=self.seq, ts=time.time(), age=round(time.monotonic() - t, 3))
        self.c.publish(self.TOPIC, json.dumps(self.m))


class RearDetector(vision.ModelSlotDetector):
    """칸으로 인정하는 조건: 모델이 목표 색으로 본 덩어리 가운데 가장 큰 것이 화면 맨 아래 가까이 닿아 있음 (차 바로 뒤)"""
    n = 0
    low = False         # 주차 중 칸이 화면 맨 아래에 닿은 적이 있음
    node = None
    pose = None
    sweep = os.path.exists('/tmp/saypark_sweep')

    def detect(self, frame, prefer=None):
        st = (self.node.nav_status or {}).get('state') if self.node else None
        # 주차를 시작한 뒤에는 도는 동안 칸이 화면 위로 올라가거나 작게 보여도 놓치지 않게 범위를 넓힘
        parking = st in ('FOUND', 'REVERSING') or self.sweep
        self.low = self.low and parking
        # 칸이 한 번 화면 맨 아래에 닿은 뒤에는 작은 조각(5% 미만)은 맨 아래에 이어진 것만 칸으로 봄 (멀리 있는 손·빨간 표시를 칸으로 보고 계속 후진하지 않게)
        near_min, size_min = (0.2, 0.006) if parking else (NEAR_MIN, SIZE_MIN)
        blob, cut, big = None, (False, False), 0.0
        if frame[::16, ::16].mean() < 20:
            raise RuntimeError('rear camera frame is dark')     # 화면이 까매서 안 보이는 것은 "사라짐"이 아님. 보내지 않으면 Jetson이 정지
        o, self.why, mask = vision.SlotObservation(False), [], None
        t0 = time.monotonic()
        if prefer:
            h, w = frame.shape[:2]
            self.last_classes = self.net(frame)
            mask = self.pick(self.last_classes, prefer)
            t1 = time.monotonic()
            n, lab, stat, cen = cv2.connectedComponentsWithStats(mask)
            part = []
            for k in sorted(range(1, n), key=lambda i: -stat[i, 4]):
                x, y, bw, bh, area = [int(v) for v in stat[k]]
                if area < size_min * w * h:
                    break
                near = (y + bh) / float(h)
                self.why.append((round(near, 2), round(area / float(w * h), 3)))
                if near >= near_min and not (self.low and near < 0.9 and area < 0.05 * w * h):
                    part.append(k)
                    if o.detected:
                        continue
                    o = vision.SlotObservation(True, self.slot_for(prefer), prefer, float(cen[k][0]) / (w / 2.0) - 1.0, min(1.0, near),
                                               min(1.0, area / (self.full_area_ratio * w * h)), (x, y, bw, bh))
            if part:            # 길이 칸을 둘로 나누므로 조각을 모두 합쳐서 가운데와 잘린 쪽을 봄
                self.low = self.low or parking and o.near >= 0.95
                w0 = np.array([stat[k, 4] for k in part], float)
                big = round(float(w0.sum()) / (w * h), 3)
                blob = [round(float(v), 3) for v in parkpose.ground((np.array([cen[k] for k in part]) * w0[:, None]).sum(0) / w0.sum())]
                e = np.isin(lab[:, [2, w - 3]], part).sum(0) > 8
                cut = (bool(e[0]), bool(e[1]))
        if self.pose is not None:
            self.pose.send(frame, mask, prefer, self.pose.cam.shot, blob, cut, big)
        if prefer:
            self.ms = (round(1000 * (t1 - t0)), round(1000 * (time.monotonic() - t0)))      # 모델, 전체 (ms)
        self.n += 1
        if prefer and self.n % 2 == 0:
            cv2.imwrite('%s/%.2f_%s.jpg' % (OUT, time.time(), o.color or 'none'), frame)
        return o


def warm_llm(llm):
    """첫 명령이 모델을 읽는 시간만큼 늦어지지 않게 미리 한 번 부름. 실패해도 노드는 그대로 동작"""
    try:
        t = time.monotonic(); llm.generate('지금 어디야')
        logging.info('LLM 준비 %.1f초', time.monotonic() - t)
    except Exception as x:
        logging.warning('LLM 사용 불가, 규칙으로만 해석: %s', x)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
    if os.path.exists(CMD): os.remove(CMD)
    det = RearDetector(full_area_ratio=0.02)
    cam = StreamCamera()
    det.pose = PoseSender(cam)
    llm = command.make_llm(remote_host=os.environ.get('LLM_REMOTE_HOST'))
    threading.Thread(target=warm_llm, args=(llm,), daemon=True).start()
    node = SayParkNode(MqttLink('pi5', '127.0.0.1'), command.CommandParser(llm), voice.PrintTts(), det, cam)
    det.node = node
    time.sleep(1.5)
    node.start()
    os.path.exists('web_hook.py') and __import__('web_hook').attach(node)      # 웹 명령 연결. 파일이 없으면 건너뜀
    os.path.exists('log_hook.py') and __import__('log_hook').attach(node)      # 주행 기록 저장. 파일이 없으면 건너뜀
    k = 0
    while True:
        time.sleep(0.1); k += 1
        det.sweep = os.path.exists('/tmp/saypark_sweep')
        if os.path.exists(CMD):
            text = open(CMD, encoding='utf-8').read().strip(); os.remove(CMD)
            logging.info('CMD %s -> %r', text, node.handle_text(text))
        if k % 20 == 0:
            logging.info('pose %s 처리(모델, 전체 ms) %s', det.pose.m, getattr(det, 'ms', None))
            logging.info('slot %r jetson %s nav %s', node.last_slot, node.jetson_alive, (node.nav_status or {}).get('state'))
