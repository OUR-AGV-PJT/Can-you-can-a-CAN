"""주행 기록을 Firestore에 저장 (Raspberry Pi 5). rear_node.py가 node.start() 뒤에 log_hook.attach(node) 한 줄로 붙임.
Jetson의 drive_log.py가 MQTT(saypark/log)로 보낸 기록과 이 Pi의 기록(명령·칸 발견·온도)을 모아 저장함.
- 명령 처리와 칸 인식 쪽에는 목록에 한 줄 넣는 일만 더함. 저장은 따로 도는 스레드가 하므로 느리거나 끊겨도 기다리지 않음.
- 인터넷이 끊기면 MAX_DOCS개까지 쌓았다가 다시 연결되면 보냄. 문서 이름을 기록 번호로 정하므로 두 번 보내도 하나만 남음.
- 문제가 생겨도 기록만 빠지고 노드는 그대로 돌아감. 이 파일을 지우고 노드를 다시 켜면 전과 같음.

vehicleLogs/{id}                 사건 하나: time(ms), source(stm32|jetson|pi), level, kind, text, run, 그때의 값
vehicleRuns/{run}                주행 하나: start, end, result, result_text, duration_s, stops, color, mode, command
vehicleRuns/{run}/samples/{id}   숫자 기록 약 30초 묶음: source, t0(ms), dt[ms], 값마다 배열 하나 (없는 값은 null)"""
import collections, json, logging, os, threading, time, uuid

KEY, TOPIC = '~/firebase-key.json', 'saypark/log'
EVENTS, RUNS = 'vehicleLogs', 'vehicleRuns'
MAX_DOCS, BATCH = 3000, 100
CHUNK_S, IDLE_S, LOST_S = 30.0, 3.0, 60.0       # 묶음 길이, 이만큼 새 값이 없으면 묶음을 닫음, 이만큼 소식이 없으면 끝 기록 없음으로 봄
DAY_SAMPLES, DAY_ALL = 3000, 4000               # 하루 쓰기 한도 (Firestore 무료 20,000번을 sensingTable·commandTable과 나눠 씀)
STM = ('front_mm', 'motor_left', 'motor_right', 'roll', 'pitch')
HOT, COOL = 80.0, 75.0                          # Pi 5는 80도부터 스스로 속도를 낮춤
CAUSE = {1: '장애물', 2: '통신 끊김', 3: '정지 요청', 4: '기울어짐', 5: '충돌'}
log = logging.getLogger('saypark.log')


def temperature():
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as f:
            return round(int(f.read()) / 1000.0, 1)
    except Exception:
        return None


class Store(object):
    """Firestore에 여러 문서를 한 번에 저장. 시험에서는 save()만 있는 가짜 객체를 씀"""
    def __init__(self):
        from saypark_pi.web_bridge import FirestoreTables
        self.client = FirestoreTables(KEY).client

    def save(self, docs):
        b = self.client.batch()
        for path, data in docs:
            b.set(self.client.document(path), data, merge=True)
        b.commit(retry=None, timeout=6.0)


class LogHook(object):
    def __init__(self, node, make_store=Store, host='127.0.0.1', port=1883, topic=TOPIC, temp=temperature):
        self.node, self.make_store, self.temp, self.topic = node, make_store, temp, topic
        self.rx, self.notes = collections.deque(maxlen=2000), collections.deque(maxlen=200)     # 다른 스레드가 넣는 목록
        self.docs, self.lock = collections.OrderedDict(), threading.Lock()                       # 저장을 기다리는 문서 {경로: 내용}
        self.seen, self.offset, self.chunks, self.done = collections.OrderedDict(), {}, {}, collections.deque(maxlen=50)
        self.run, self.last_cmd = None, None        # run: 진행 중인 주행 {id, sid, heard}, last_cmd: (문장, 시각)
        self.sid, self.i = uuid.uuid4().hex[:10], 0
        self.errors = self.dropped = self.saved = 0
        self.day, self.writes = None, 0
        self.jetson, self.slot, self.slot_t, self.hot, self.nx = False, False, None, False, 0.0
        self.now_temp, self.store, self.stopping = None, None, False
        self._wrap()
        import paho.mqtt.client as mqtt
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='saypark-log-' + self.sid)
        self.c.on_connect = lambda c, *a: c.subscribe(self.topic, 1)
        self.c.on_message = lambda c, u, m: self.rx.append((time.time(), m.payload))
        self.c.reconnect_delay_set(1, 5)
        self.c.connect_async(host, port, 10)
        self.c.loop_start()
        self.now_temp = self.temp()
        self._event(time.time(), 'INFO', 'node_start', '후방 카메라 노드 시작')
        for f, name in ((self._watch_loop, 'log-watch'), (self._write_loop, 'log-write')):
            threading.Thread(target=f, name=name, daemon=True).start()

    # ------------------------------------------------------------ 명령 (다른 스레드에서 불림: 원래 일을 먼저 끝내고 한 줄만 넣음)
    def _wrap(self):
        old = self.node.handle_text

        def handle_text(text, *a, **k):
            cmd = old(text, *a, **k)
            self.notes.append(('cmd', time.time(), text, cmd))
            return cmd
        self.node.handle_text = handle_text

    def _wrap_web(self):
        import sys
        b = getattr(sys.modules.get('web_hook'), 'bridge', None)
        if b is None or getattr(b, 'log_hooked', None):
            return
        old = b._finish

        def finish(c, status, result):
            old(c, status, result)
            self.notes.append(('web', time.time(), c.text, (status, result)))
        b._finish, b.log_hooked = finish, True

    def _note(self, n):
        what, t, text, x = n
        text = str(text)[:200]
        if what == 'web':
            for n_, name in CAUSE.items():
                x = (x[0], str(x[1]).replace('STM32 비상정지 원인 %d' % n_, '비상정지: ' + name))
            return self._event(t, 'INFO' if x[0] in ('done', 'canceled') else 'WARNING', 'command_result', "웹 명령 '%s' 결과: %s" % (text, x[1]), result=x[0])
        if x is None:
            return self._event(t, 'WARNING', 'command', "명령 '%s' 취소: 해석하는 중에 정지가 들어옴" % text)
        if getattr(x, 'refused', None):
            return                                  # 거절 이유는 웹 명령 결과로 남음
        if x.kind == 'stop':
            return self._event(t, 'INFO', 'command', "명령 받음: '%s' → 정지" % text)
        if x.kind != 'goal':
            return self._event(t, 'WARNING', 'command', "명령을 이해하지 못함: '%s'" % text)
        from saypark_pi.voice import goal_message
        if x.action == 'status':
            means = '상태 물어봄'
        else:
            means = goal_message(x.action, x.slot, x.avoid, x.color)
            self.last_cmd = (text, t)
        self._event(t, 'INFO', 'command', "명령 받음: '%s' → %s" % (text, means), color=x.color)

    # ------------------------------------------------------------ 기록 만들기 (log-watch 스레드)
    def _put(self, path, data):
        with self.lock:
            self.docs[path] = dict(self.docs.pop(path, {}), **data)
            while len(self.docs) > MAX_DOCS:        # 숫자 묶음부터 버리고, 없으면 가장 오래된 것
                k = next((k for k in self.docs if '/samples/' in k), None) or next(iter(self.docs))
                del self.docs[k]
                self.dropped += 1

    def _event(self, t, level, kind, text, **k):
        self.i += 1
        k = {a: b for a, b in dict(k, temp_c=self.now_temp).items() if b is not None}
        self._put('%s/%s-%05d' % (EVENTS, self.sid, self.i), dict(k, time=int(t * 1000), source='pi', level=level, kind=kind, text=text, run=self.run and self.run['id']))

    def _new(self, key):
        """처음 온 기록이면 True"""
        if key in self.seen:
            return False
        self.seen[key] = 1
        while len(self.seen) > 20000:
            self.seen.popitem(last=False)
        return True

    def _message(self, at, raw):
        m = json.loads(raw.decode('utf-8'))
        if m.get('v') != 1:
            return
        sid = str(m['sid'])
        # Jetson 시계는 맞지 않을 수 있어 Pi 시각으로 바꿈. 늦게 온 메시지일수록 차이가 크므로 가장 작은 값을 씀
        off = self.offset[sid] = min(self.offset.get(sid, 1e18), at - m['now'])
        for s in m.get('sm') or []:
            if self._new((sid, s[1])):
                self._sample(s[0], 'stm32', s[1], int((off + s[2]) * 1000), dict(zip(STM, s[3:])))
        for e in m.get('ev') or []:
            if self._new((sid, e['i'])):
                self._jetson_event(sid, e, int((off + e['t']) * 1000))
        if self.run and self.run['sid'] == sid:
            self.run['heard'] = time.monotonic()

    def _jetson_event(self, sid, e, t):
        f, run = e.get('f') or {}, e.get('run')
        doc = {k: f[k] for k in STM + ('state', 'color', 'cause', 'result', 'duration_s', 'stops') if f.get(k) is not None}
        self._put('%s/%s-%05d' % (EVENTS, sid, e['i']), dict(doc, time=t, source=e['src'], level=e['level'], kind=e['kind'], text=e['text'], run=run))
        path = '%s/%s' % (RUNS, run)
        if e['kind'] == 'run_start':
            self.run = dict(id=run, sid=sid, heard=time.monotonic())
            d = dict(run=run, start=t, result='running', mode=f.get('mode'), color=f.get('color'), source='jetson')
            if self.last_cmd and f.get('mode') == 'web' and -2 < t / 1000.0 - self.last_cmd[1] < 5:
                d['command'] = self.last_cmd[0]
            self._put(path, d)
        elif e['kind'] == 'run_end':
            self._put(path, dict(end=t, result=f.get('result'), result_text=f.get('result_text') or '', duration_s=f.get('duration_s'), stops=f.get('stops'), dropped=f.get('dropped', 0), **({'color': f['color']} if f.get('color') else {})))     # Pi 끊김 등으로 목표가 지워졌으면 시작할 때의 색을 둠
            if self.run and self.run['id'] == run:
                self.run = None

    def _sample(self, run, src, first, t, values):
        key = (run, src)
        c = self.chunks.get(key)
        if c and t - c['t0'] >= CHUNK_S * 1000:
            self._close(key)
            c = None
        if c is None:
            c = self.chunks[key] = dict(first=first, t0=t, dt=[], v={k: [] for k in values})
        c['dt'].append(t - c['t0'])
        for k in c['v']:
            c['v'][k].append(values.get(k))
        c['at'] = time.monotonic()

    def _close(self, key):
        c = self.chunks.pop(key)
        v = {k: a for k, a in c['v'].items() if any(x is not None for x in a)}
        if v:
            self._put('%s/%s/samples/%s-%s' % (RUNS, key[0], key[1], c['first']), dict(v, source=key[1], t0=c['t0'], dt=c['dt']))

    def _watch(self):
        now, wall = time.monotonic(), time.time()
        while self.notes:                           # 명령을 먼저 읽어야 뒤따라온 주행 시작에 명령 문장을 붙일 수 있음
            self._safe(self._note, self.notes.popleft())
        while self.rx:
            self._safe(self._message, *self.rx.popleft())
        self._wrap_web()
        for k in [k for k, c in self.chunks.items() if now - c['at'] > IDLE_S]:
            self._close(k)
        if self.run and now - self.run['heard'] > LOST_S:
            self._put('%s/%s' % (RUNS, self.run['id']), dict(result='unknown', result_text='끝 기록을 받지 못했습니다.'))
            self._event(wall, 'WARNING', 'run_lost', '주행 끝 기록을 받지 못함')
            self.run = None
        live = self.run and now - self.run['heard'] < 5
        if self.node.jetson_alive != self.jetson:
            self.jetson = self.node.jetson_alive
            self._event(wall, 'INFO' if self.jetson or not self.run else 'WARNING', 'link', 'Jetson 주행 프로그램과 연결됨' if self.jetson else 'Jetson 주행 프로그램과 연결 끊김')
        # 칸 발견·놓침: 주행 중에만, 0.3초 이어서 보이거나 0.5초 이어서 안 보일 때
        s, st = self.node.last_slot, self.node.last_slot_time
        fresh = s is not None and st is not None and self.node.clock() - st < 0.5
        see = bool(fresh and s.detected)
        if not self.run:
            self.slot, self.slot_t = False, None
        elif see == self.slot:
            self.slot_t = None
        else:
            self.slot_t = self.slot_t or now
            if now - self.slot_t >= (0.3 if see else 0.5):
                self.slot, self.slot_t = see, None
                from saypark_pi.voice import goal_name
                name = goal_name(s.color if see else self.node.goal_color, None)
                self._event(wall, 'INFO', 'slot', ('후방 카메라에 %s 보임' if see else '후방 카메라에서 %s 안 보임') % name, slot_near=round(float(s.near), 2) if see else None, color=s.color if see else self.node.goal_color)
        if now >= self.nx:
            self.nx = now + (1.0 if live else 10.0)
            c = self.now_temp = self.temp()
            if live:
                self._sample(self.run['id'], 'pi', int(wall * 1000), int(wall * 1000), dict(slot_near=round(float(s.near), 2) if see else None, temp_c=c))
            if c is not None and (c >= HOT if not self.hot else c < COOL):
                self.hot = not self.hot
                self._event(wall, 'WARNING' if self.hot else 'INFO', 'temperature', 'Pi 5 온도 높음 (%.1f도)' % c if self.hot else 'Pi 5 온도가 내려감 (%.1f도)' % c)
        elif live and self.nx > now + 1.0:
            self.nx = now                           # 주행이 막 시작됨

    def _safe(self, f, *a):
        try:
            return f(*a)
        except Exception as x:
            self.errors += 1
            if self.errors < 20:
                log.warning('기록 처리 오류 %s: %r', getattr(f, '__name__', ''), x)

    def _watch_loop(self):
        while not self.stopping:
            self._safe(self._watch)
            time.sleep(0.1)

    # ------------------------------------------------------------ 저장 (log-write 스레드)
    def _take(self):
        day = time.strftime('%Y-%m-%d')
        if day != self.day:
            self.day, self.writes = day, 0
        out = []
        with self.lock:
            while self.docs and len(out) < BATCH:
                k, d = self.docs.popitem(last=False)
                if self.writes + len(out) >= (DAY_SAMPLES if '/samples/' in k else DAY_ALL):
                    self.dropped += 1
                    continue
                out.append((k, d))
        return out

    def _back(self, docs):
        with self.lock:
            for k, d in reversed(docs):
                self.docs[k] = dict(d, **self.docs.pop(k, {}))
                self.docs.move_to_end(k, last=False)

    def write_once(self):
        """쌓인 문서를 한 번 저장. 다음까지 쉴 시간(초)을 돌려줌"""
        docs = self._take()
        if not docs:
            return 1.0
        try:
            if self.store is None:
                self.store = self.make_store()
            self.store.save(docs)
        except Exception as x:
            name = type(x).__name__
            if name in ('InvalidArgument', 'TypeError', 'ValueError') and self.store is not None:
                for d in docs:                      # 잘못된 문서 하나 때문에 나머지가 막히지 않게 하나씩 저장
                    try:
                        self.store.save([d])
                        self.writes += 1
                        self.saved += 1
                    except Exception as y:
                        if type(y).__name__ not in ('InvalidArgument', 'TypeError', 'ValueError'):
                            self._back([d])
                        else:
                            self.dropped += 1
                return 2.0
            self._back(docs)
            self.fails = getattr(self, 'fails', 0) + 1
            if self.fails in (1, 10, 100):
                log.warning('주행 기록 저장 실패(%d번째): %s, 쌓인 문서 %d', self.fails, name, len(self.docs))
            return 300.0 if name == 'ResourceExhausted' else min(30.0, 2.0 * self.fails)
        self.writes += len(docs)
        self.saved += len(docs)
        self.fails = 0
        return 0.2 if len(docs) >= BATCH else 2.0

    def _write_loop(self):
        while not self.stopping:
            time.sleep(self._safe(self.write_once) or 2.0)


hook = None


def attach(node, **k):
    """실패해도 노드에는 알리지 않음"""
    global hook
    try:
        if os.environ.get('SAYPARK_LOG_TOPIC'):
            k.setdefault('topic', os.environ['SAYPARK_LOG_TOPIC'])
        hook = LogHook(node, **k)
        log.info('주행 기록 시작')
    except Exception as x:
        log.warning('주행 기록 안 됨: %r', x)
    return hook
