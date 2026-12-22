# -*- coding: utf-8 -*-
"""주행 기록을 Pi 5로 보냄 (Jetson, Python 3.6). Pi 5의 log_hook.py가 받아 Firestore에 저장함.
- 주행 코드는 begin()·end()로 목록에 한 줄 넣기만 함. 값 읽기·보내기는 모두 여기 스레드가 하고, 판단용 잠금은 잡지 않음.
- MQTT 연결은 정지 명령과 따로 씀. 브로커가 없거나 느리면 정해진 양까지만 쌓고 오래된 것부터 버림(버린 수를 셈).
- 기록 중 오류는 세기만 하고 주행에는 알리지 않음. 이 파일을 지우면 기록 없이 전과 똑같이 주행함.
보내는 값: STM32가 CAN으로 준 거리·모터 출력·기울기·비상정지, Jetson의 주행 단계. 속도(m/s)는 재지 않으므로 보내지 않음."""
import collections, json, os, threading, time, uuid

TOPIC = 'saypark/log'
POLL, SAMPLE, SEND = 0.05, 0.5, 1.0             # 상태 확인, 숫자 기록, 보내기 간격 (초)
MAX_EV, MAX_SM, MAX_OUT = 600, 2400, 8          # 쌓아 둘 사건 수, 숫자 기록 수(20분), 브로커 확인을 기다리는 메시지 수
CAN_STALE = 0.5
CAUSE = {1: '장애물', 2: '통신 끊김', 3: '정지 요청', 4: '기울어짐', 5: '충돌'}
COLOR = {'red': '빨간색', 'orange': '주황색', 'yellow': '노란색', 'green': '초록색', 'blue': '파란색', 'purple': '보라색'}
FAULT = 'STM32 비상정지 원인 '


def plain(text):
    text = str(text or '')
    for n, name in CAUSE.items():
        text = text.replace(FAULT + str(n), '비상정지: ' + name)
    return text[:300]


class DriveLog(object):
    def __init__(self, br, host, port, topic):
        self.br, self.hw, self.topic = br, br.gateway.hw, topic
        self.sid = uuid.uuid4().hex[:10]
        self.calls, self.ev, self.sm = collections.deque(maxlen=50), collections.deque(), collections.deque()
        self.open, self.run, self.closing = False, None, None       # open: 주행 스레드가 보는 값, run: 기록 스레드가 보는 값
        self.i = self.sent = self.acked = self.dropped = self.errors = 0
        self.up, self.nx_sample, self.nx_send = False, 0.0, 0.0
        self.t0, self.tokens, self.tok_t = time.monotonic(), 40.0, time.monotonic()
        self.key = self.cand = self.es = self.flt = self.pi = self.can = None
        self.es_log = {}
        import paho.mqtt.client as mqtt
        cid = 'jetson-log-' + self.sid
        try:
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=cid)
        except AttributeError:
            self.c = mqtt.Client(client_id=cid)
        self.c.reconnect_delay_set(1, 5)
        self.c.on_connect = lambda c, u, f, rc: setattr(self, 'up', rc == 0)
        self.c.on_disconnect = lambda c, u, rc: setattr(self, 'up', False)
        self.c.on_publish = self._ack
        self.c.connect_async(host, port, 10)
        self.c.loop_start()
        th = threading.Thread(target=self._loop, name='drive-log')
        th.daemon = True
        th.start()

    def _ack(self, c, u, mid):
        self.acked += 1

    # ------------------------------------------------------------ 기록 스레드
    def _loop(self):
        while True:
            for step in (self._calls, self._watch, self._sample, self._send):
                try:
                    step(time.monotonic())
                except Exception:
                    self.errors += 1
            if self.closing and (time.monotonic() - self.closing > 10 or not (self.calls or self.ev or self.sm or self.sent > self.acked)):
                break
            time.sleep(POLL)
        try:
            self.c.disconnect()
            self.c.loop_stop()
        except Exception:
            self.errors += 1

    def _calls(self, now):
        while self.calls:
            what, t, a = self.calls.popleft()
            if what == 'begin':
                self.run = dict(id=self.sid + '-' + uuid.uuid4().hex[:4], t=t, stops=0, last=None)
                self._event(t, 'jetson', 'INFO', 'run_start', '주행 시작 (웹 명령)' if a['mode'] == 'web' else '주행 시작', keep=True, mode=a['mode'], color=self.br.nav.goal_color)
            elif self.run:
                self._watch(now, True)                  # 마지막 상태까지 이 주행에 남김
                level = {'parked': 'INFO', 'stopped': 'INFO', 'ended': 'INFO'}.get(a['result'], 'WARNING')
                dur = round(t - self.run['t'], 1)
                self._event(t, 'jetson', level, 'run_end', '주행 끝 (%.0f초): %s' % (dur, plain(a['text'])), keep=True, result=a['result'], result_text=plain(a['text']),
                            duration_s=dur, stops=self.run['stops'], color=self.br.nav.goal_color, dropped=self.dropped, errors=self.errors)
                self.run = None

    def _fresh(self, now):
        tr = self.hw.trace
        return bool(tr) and now - tr[-1][0] < CAN_STALE

    def _values(self, now):
        """STM32가 보낸 최신 값. 끊겼으면 비움. 거리 0은 측정 실패라 넣지 않음"""
        h, out = self.hw, {}
        if self._fresh(now):
            if h.dist:
                out['front_mm'] = int(h.dist)
            out['motor_left'], out['motor_right'] = [int(v) for v in h.applied]
            if h.angle:
                out['roll'], out['pitch'] = [round(float(v), 1) for v in h.angle]
        return out

    def _event(self, t, src, level, kind, text, keep=False, **k):
        now = time.monotonic()
        self.tokens, self.tok_t = min(40.0, self.tokens + (now - self.tok_t) * 0.5), now
        if not keep and self.tokens < 1:                # 같은 일이 짧게 되풀이될 때 쓰기 횟수가 불어나지 않게 함
            self.dropped += 1
            return
        self.tokens -= 0 if keep else 1
        if len(self.ev) >= MAX_EV:
            self.ev.popleft()
            self.dropped += 1
        self.i += 1
        k = dict(self._values(now), state=self.br.nav.state, **k)
        self.ev.append(dict(i=self.i, t=round(t, 3), src=src, level=level, kind=kind, text=text, run=self.run and self.run['id'], f={a: b for a, b in k.items() if b is not None}))

    def _state_text(self, key):
        s, aiming, gone, color, why = key
        name = COLOR.get(color, '목표')
        if s == 'REVERSING':
            return 'INFO', '칸 색이 사라짐, 조금 더 후진' if gone else '%s 칸 쪽으로 방향 맞추기' % name if aiming else '색이 안 보일 때까지 후진'
        if s in ('PARK_FAILED', 'FAILED'):
            return 'WARNING', '멈춤: %s' % (plain(why) or '이유 기록 없음')
        return dict(IDLE=('INFO', '길 따라 주행 (목표 칸 없음)'), SEARCH=('INFO', '%s 칸 찾기' % name), FOUND=('INFO', '%s 칸 발견, 정지' % name), PARKED=('INFO', '%s 칸에 주차 완료' % name),
                    VOICE_STOP=('INFO', '정지 명령으로 멈춤'), PI_LOST=('ERROR', 'Pi 5와 연결이 끊겨 목표 취소')).get(s, ('INFO', s))

    def _watch(self, now, last=False):
        n, h = self.br.nav, self.hw
        # 단계: 두 번 이어서 같을 때만 남김 (판단 도중의 잠깐 값은 거름)
        rev = n.state == 'REVERSING'
        key = (n.state, rev and getattr(n, 'aiming', False), rev and getattr(n, 'gone_ok', False), n.goal_color, n.fail_reason if n.state in ('PARK_FAILED', 'FAILED') else '')
        if self.cand is None or key != self.cand[0]:
            self.cand = (key, now)
        if (last or now > self.cand[1]) and key != self.key:
            old, self.key = self.key, key
            if old is not None or key[0] != 'IDLE':
                level, text = self._state_text(key)
                self._event(self.cand[1], 'jetson', level, 'state', text, color=key[3])
        # 비상정지와 원인 (STM32가 0x010으로 보낸 값)
        es = tuple(h.estop)
        if self.es is None and self._fresh(now):
            self.es = (0, 0)
        if self.es is not None and es != self.es:
            old, self.es = self.es, es
            if es[0]:
                c, boot = es[1], es[1] == 2 and now - self.t0 < 6 and not self.run
                self.es_log[c] = now
                name = CAUSE.get(c, '원인 %s' % c)
                if c != 3 and self.run:
                    self.run['stops'] += 1
                text = '정지 요청을 받아 바퀴 정지' if c == 3 else '주행 프로그램이 켜지기 전이라 정지 상태 (통신 없음)' if boot else '비상정지: %s' % name
                if c == 1 and h.dist:
                    text += ' (앞 거리 %d mm)' % h.dist
                self._event(now, 'stm32', 'INFO' if c == 3 or boot else 'WARNING' if c == 1 else 'ERROR', 'estop', text, cause=c)
            elif old[0]:
                self._event(now, 'stm32', 'INFO', 'estop_clear', '정지 요청 풀림' if old[1] == 3 else '비상정지 풀림 (%s)' % CAUSE.get(old[1], old[1]), cause=old[1])
        # 고장. STM32 비상정지로 생긴 것은 위에서 이미 남겼으면 넘어감
        f = h.fault
        if f != self.flt:
            self.flt = f
            c = int(f[len(FAULT):]) if f and f.startswith(FAULT) and f[len(FAULT):].isdigit() else None
            if f and not (c and now - self.es_log.get(c, -9) < 1):
                self._event(now, 'jetson', 'WARNING' if c == 1 else 'ERROR', 'fault', '멈춤: ' + plain(f))
        # 연결
        if self.br.pi_link != self.pi:
            old, self.pi = self.pi, self.br.pi_link
            if self.pi or old:
                self._event(now, 'jetson', 'INFO' if self.pi else 'WARNING', 'link', 'Pi 5와 연결됨' if self.pi else 'Pi 5와 연결 끊김')
        ok = self._fresh(now)
        if ok != self.can and (ok or self.can):
            if self.can is not None:
                self._event(now, 'jetson', 'INFO' if ok else 'ERROR', 'link', 'STM32 값이 다시 들어옴' if ok else 'STM32에서 오는 값이 끊김')
            self.can = ok
        elif self.can is None and ok:
            self.can = True

    def _sample(self, now):
        if not self.run or now < self.nx_sample:
            return
        self.nx_sample = now + SAMPLE
        v = self._values(now)
        if not v:
            return
        if len(self.sm) >= MAX_SM:
            self.sm.popleft()
            self.dropped += 1
        self.i += 1
        self.sm.append([self.run['id'], self.i, round(now, 3)] + [v.get(k) for k in ('front_mm', 'motor_left', 'motor_right', 'roll', 'pitch')])

    def _send(self, now):
        if not self.up or self.sent - self.acked >= MAX_OUT or not (self.ev or self.sm) or not (self.ev or self.closing) and now < self.nx_send:
            return
        self.nx_send = now + SEND
        ev = [self.ev.popleft() for _ in range(min(len(self.ev), 60))]
        sm = [self.sm.popleft() for _ in range(min(len(self.sm), 120))]
        body = json.dumps(dict(v=1, sid=self.sid, now=round(time.monotonic(), 3), ev=ev, sm=sm), ensure_ascii=False, separators=(',', ':'), default=float).encode('utf-8')
        self.sent += 1
        self.c.publish(self.topic, body, qos=1)         # 연결이 끊겨도 paho가 들고 있다가 다시 보냄. 다시 온 것은 Pi 5가 번호로 거름


# ---------------------------------------------------------------- 주행 코드가 부르는 함수. 예외를 내지 않음
def attach(br):
    """브리지에 기록을 붙임. br.stop()을 부르면 남은 기록을 뒤에서 보내고 끝남"""
    try:
        at = os.environ.get('SAYPARK_LOG_HOST')         # 시험용 "주소:포트", 끄려면 off
        if at == 'off' or not at and not hasattr(br.link, 'client'):
            return br
        host, port = (at.split(':')[0], int(at.split(':')[1])) if at else (br.link.host, br.link.port)
        g = br.dlog = DriveLog(br, host, port, os.environ.get('SAYPARK_LOG_TOPIC', TOPIC))
        stop = br.stop

        def stop_all():
            g.closing = time.monotonic()
            stop()
        br.stop = stop_all
    except Exception as x:
        br.dlog_error = repr(x)[:200]
    return br


def begin(br, mode='manual'):
    """주행 하나의 시작. 이미 열려 있으면 False"""
    try:
        g = getattr(br, 'dlog', None)
        if g is None or g.open:
            return False
        g.open = True
        g.calls.append(('begin', time.monotonic(), dict(mode=mode)))
        return True
    except Exception:
        return False


def end(br, result, text=''):
    """result: parked, stopped, failed. None이면 text(RearPark.park의 결과)와 내비게이션 상태로 정함"""
    try:
        g = getattr(br, 'dlog', None)
        if g is None or not g.open:
            return
        g.open, n = False, br.nav
        if result is None:
            result, text = {'PARKED': ('parked', '주차를 마쳤습니다.'), 'VOICE_STOP': ('stopped', '정지했습니다.')}.get(n.state) or \
                (('ended', '주행 시간이 끝났거나 중단해 멈췄습니다.') if text == '시간 끝' else ('failed', n.fail_reason or text))
        g.calls.append(('end', time.monotonic(), dict(result=result, text=text)))
    except Exception:
        pass
