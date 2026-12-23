# -*- coding: utf-8 -*-
"""웹 명령으로 주행 (Jetson, Python 3.6). 한 번 켜 두면 명령마다 주행 -> 칸 찾기 -> 주차를 하고 다시 기다림.
    import web_go; threading.Thread(target=web_go.web_go, args=(30, '27_web.log')).start()
    끝내기: QUIT.set()
- 기다리는 동안 모터 0. 주행 제한 시간(drive_sec)은 명령을 받은 때부터 셈. 켜 두는 시간은 max_minutes.
- 정지(PI_STOP)는 브리지가 ParkHw에 바로 걸고, ParkHw는 20ms마다 확인하므로 회전·후진·턱 넘기 중에도 모터가 0이 됨.
  멈춘 뒤에는 정지 요청을 계속 걸어 두고, 새 주행 명령을 받아들일 때만 풀음.
- 주행 중에 온 다른 주행 명령은 거절. 결과와 거절 이유는 NAV_STATUS의 car에 넣어 Pi 5로 보냄."""
import collections, sys, time
import rear_park as RP
from agv13.controller import MANUAL
from saypark_bridge import protocol
from saypark_bridge.bridge import ESTOP_NAMES, SayParkBridge

LATE = 1.0          # 이보다 늦게 도착한 주행 명령은 버림 (끊겼다 이어질 때 밀려 온 명령)
CAN_STALE = 0.5
CAUSE = dict(OBSTACLE='장애물', HEARTBEAT_TIMEOUT='통신 끊김', STOP_REQUEST='정지 요청', TILT='기울어짐', COLLISION='충돌')
RUNNING = ('IDLE', 'SEARCH')


class CarBridge(SayParkBridge):
    """저장소 브리지에 명령 받기 규칙과 car·sensors 정보를 더함"""
    car = None

    def __init__(self, *a, **k):
        self.goal_after = None  # 복구 후 첫 Pi 하트비트 시각
        self.clk, self.tick_t = collections.deque(maxlen=50), time.monotonic()
        super(CarBridge, self).__init__(*a, **k)

    def _on_heartbeat(self, msg, t):
        if self.goal_after is None and self.car and self.car.recovered:
            self.goal_after = msg['ts']
        self.clk.append(msg['ts'] - time.monotonic())
        super(CarBridge, self)._on_heartbeat(msg, t)

    def _on_stop(self, msg, t):
        # 정지 해제는 따로 받지 않음. 새 주행 명령을 받아들일 때 함께 풀림
        if msg['stop']:
            super(CarBridge, self)._on_stop(msg, t)

    def _on_goal(self, msg, t):
        if msg['action'] in ('status', 'stop'):
            return
        with self._lock:
            c = self.car
            if c is None:
                return
            c.n += 1
            late = max(self.clk) - (msg['ts'] - time.monotonic()) if self.clk else 0
            why = c.blocker()
            if not why and c.recovered and (self.goal_after is None or msg['ts'] <= self.goal_after):
                why = '복구 후 새 명령을 보내 주세요.'
            if not why and late > LATE:
                why = '명령이 %.1f초 늦게 도착해 실행하지 않았습니다.' % late
            if not why and (msg['action'] == 'avoid' or msg.get('avoid')):
                why = '피할 칸 지정은 아직 지원하지 않습니다.'
            if why:
                c.ans = dict(n=c.n, ok=False, text=why)
                self._note(self.clock(), '명령 거절: ' + why)
                return
            if self.gateway.hw.fault:
                self.gateway.hw.fault = None        # blocker가 장애물이 치워진 것을 확인함
            super(CarBridge, self)._on_goal(msg, t)
            c.ans = dict(n=c.n, ok=True)
            c.order = (c.n, time.time())

    def tick(self, now=None):
        r = super(CarBridge, self).tick(now)
        self.tick_t = time.monotonic()
        return r

    def status_body(self):
        b, h = super(CarBridge, self).status_body(), self.gateway.hw
        if h.trace and time.monotonic() - h.trace[-1][0] < CAN_STALE:
            b['sensors'] = dict(front_mm=h.dist, motor_left=h.applied[0], motor_right=h.applied[1])
            if h.angle:
                b['sensors'].update(roll=h.angle[0], pitch=h.angle[1])
        if self.car:
            b['car'] = self.car.info()
        return b


def make_bridge(hw):
    """rear_park.make_bridge의 설정을 그대로 쓰고 브리지 종류만 바꿈"""
    old, RP.SayParkBridge = RP.SayParkBridge, CarBridge
    try:
        return RP.make_bridge(hw)
    finally:
        RP.SayParkBridge = old


class WebPark(RP.RearPark):
    freed = False

    def poll(self):
        q = super(WebPark, self).poll()
        if q[1] == 'REVERSING' and not self.freed:
            # 발견 뒤 걸어 둔 정지 요청이 STM32에서 풀렸다고 올 때까지 기다림 (바로 움직이면 비상정지로 잘못 봄)
            self.freed, e = True, time.time() + 0.5
            while self.hw.estop == (1, 3) and time.time() < e and self.br.nav.state == 'REVERSING':
                self.br.poll_drive_override()
                time.sleep(0.01)
            q = super(WebPark, self).poll()
        return q

    def tick(self, tag):
        ok = super(WebPark, self).tick(tag)
        t, w = time.monotonic(), None
        if t - self.hw.trace[-1][0] > CAN_STALE:
            w = 'STM32에서 오는 값이 끊겼습니다.'
        elif t - self.br.tick_t > CAN_STALE:
            w = '판단 프로그램이 멈췄습니다.'
        if w and self.why is None:
            self.why = w
            self.hw.stop()
        return ok and self.why is None


class Session(object):
    def __init__(self, agv, br, say, quit_event, start_ok, show, drive_sec):
        self.agv, self.hw, self.br, self.say, self.quit, self.start_ok, self.show = agv, agv.hw, br, say, quit_event, start_ok, show
        self.drive_sec, self.n, self.order, self.ans, self.end, self.last, self.closing = drive_sec, 0, None, None, None, 'ready', False
        self.started, self.run, self.on_drive = False, None, lambda d: None
        self.unlock, self.good, self.tried, self.fixing, self.lock_text = None, None, -99.0, False, ''
        self.manual_fault = None
        self.recovered = False
        br.car = self

    # ------------------------------------------------------------ Pi 5로 보내는 정보
    def phase(self):
        if not self.order:
            return self.last
        return {'IDLE': 'driving', 'SEARCH': 'driving', 'FOUND': 'found', 'REVERSING': 'parking'}.get(self.br.nav.state, 'stopping')

    def info(self):
        why = self.blocker()
        return dict(phase=self.phase(), ready=not why, n=self.n, ans=self.ans, end=self.end,
                    reason=why or (self.end['text'] if self.end and self.last == 'failed' else ''))

    def blocker(self):
        """지금 주행 명령을 받을 수 없는 이유. 받을 수 있으면 None"""
        h, t = self.hw, time.monotonic()
        if self.closing or self.quit.is_set():
            return '주행 프로그램을 끝내는 중입니다.'
        if not self.started:
            return '주행 프로그램을 준비하는 중입니다.'
        if self.order:
            return '이미 움직이는 중입니다. 정지한 뒤 다시 보내 주세요.'
        if not h.trace or t - h.trace[-1][0] > CAN_STALE:
            return '모터 제어기(STM32)와 연결이 끊겼습니다.'
        if h.estop in ((1, 4), (1, 5)):
            return '차량 자세와 주변 확인 후 B1을 2초 이상 눌렀다가 떼세요.'
        if h.estop[0] and h.estop[1] != 3:
            return '비상정지 상태입니다: %s' % CAUSE.get(ESTOP_NAMES.get(h.estop[1]), h.estop[1])
        if self.manual_fault:
            return '모터 제어기의 정상 복귀를 확인하고 있습니다.'
        if self.fixing or h.ecu[0] == 3:
            return self.lock_text or '앞쪽 거리 센서가 끊겨 차가 잠겼습니다. 센서가 10초 동안 정상이면 자동으로 풀립니다.'
        if h.dist is None or h.dist < 100:
            return '앞에 물체가 너무 가깝거나 거리 값이 없습니다.'
        if h.fault and not h.fault.endswith('원인 1'):
            return '차량 고장: %s. 주행 프로그램을 다시 켜야 합니다.' % h.fault
        if t - self.agv.frame_time > 0.5:
            return '앞 카메라 영상이 오지 않습니다.'
        if not self.br.pi_link:
            return 'Pi 5와 연결이 끊겼습니다.'
        if not self.br.nav.slot_fresh(self.br.clock()):
            return '후방 카메라 정보가 오지 않습니다.'
        return None

    # ------------------------------------------------------------ 고장 잠금 풀기 (기다리는 동안만)
    def recover(self, now):
        """초음파 센서가 끊겨 STM32가 잠겼을 때, 차가 서 있고 센서가 10초 이어서 정상이면 STM32를 다시 시작해 풂"""
        h = self.hw
        # 0x010의 기울기·충격 원인은 ST-Link 자동 재시작 대상에서 제외.
        estop = h.estop
        if estop in ((1, 4), (1, 5)):
            self.manual_fault = 'STM32 비상정지 원인 %d' % estop[1]
            self.good = None
            return
        if self.manual_fault:
            with self.br._lock:
                if (self.order or h.enabled or h.ecu != (1, 0) or h.estop != (0, 0)
                        or h.applied != (0, 0) or not h.trace or now - h.trace[-1][0] > CAN_STALE):
                    return
                h.stop()
                if h.fault == self.manual_fault:
                    h.fault = None
                self.br.goal_after = None
                self.recovered = True
                self.manual_fault = None
                self.say('STM32 고장 해제 확인, 새 명령 대기')
            return
        if h.ecu[0] != 3:
            self.good, self.lock_text = None, ''
            return
        if h.ecu[1] or not h.dist or h.applied != (0, 0):
            self.good = None
            return
        self.good = self.good or now
        if not self.unlock or now - self.good < 10 or now - self.tried < 20:
            return
        with self.br._lock:                 # 이때부터 새 주행 명령은 거절됨
            if self.order:
                return
            self.fixing, self.tried = True, now
        try:
            why = self.unlock()             # 풀면 안 되는 고장이면 그 이유
            e = time.monotonic() + 6
            while not why and h.ecu[0] == 3 and time.monotonic() < e:
                time.sleep(0.05)
            if why or h.ecu[0] == 3:
                self.lock_text = why or '차가 고장 상태로 잠겨 있습니다. 차량을 확인해 주세요.'
            else:
                h.fault, self.lock_text = None, ''
            self.say('고장 잠금 풀기', why or h.ecu)
        except Exception as x:
            self.lock_text = '고장 잠금을 풀지 못했습니다. 차량을 확인해 주세요.'
            self.say('고장 잠금 풀기 실패', repr(x)[:200])
        finally:
            self.fixing, self.good = False, None

    # ------------------------------------------------------------ 실행
    def serve(self, until):
        self.started = True
        self.show('웹 명령 기다리는 중')
        while not self.quit.is_set() and time.time() < until:
            if self.order:
                self.drive(*self.order)
                self.show('명령 기다리는 중: ' + (self.end['text'] or ''))
            else:
                if len(self.hw.trace) > 60000:
                    del self.hw.trace[:30000]
                self.recover(time.monotonic())
                time.sleep(0.02)
        self.closing = True
        if self.order:                      # 끝나는 순간에 받아들인 명령
            self.finish(self.order[0], '주행 프로그램이 끝났습니다.')

    def pause(self, sec, done):
        """모터 0으로 기다림. done()이 참이 되면 True, 정지·중단이면 False"""
        e = time.time() + sec
        while time.time() < e and not self.quit.is_set() and self.br.nav.state in RUNNING:
            self.br.poll_drive_override()
            if done():
                return True
            time.sleep(0.02)
        return False

    def drive(self, n, t0):
        nav, r = self.br.nav, None
        name = RP.NAMES.get(nav.goal_color) or ('%s번' % nav.goal_slot if nav.goal_slot else '')
        self.goal = bool(name)
        self.say('명령 %d: %s' % (n, name + ' 칸에 주차' if name else '길 따라 주행'))
        RP.drive_log.begin(self.br, 'web')
        d = self.run = WebPark(self.agv, self.say, self.quit, self.br, name, self.show)
        d.t0, d.phase = time.time(), 'WAIT'
        self.on_drive(d)
        try:
            if not self.pause(2.0, lambda: not self.hw.estop[0]) and nav.state in RUNNING:
                r = '정지 요청이 풀리지 않았습니다.'
            elif nav.state in RUNNING and not self.start_ok(self.hw):
                r = '출발 조건이 맞지 않습니다. 거리 %s, 비상정지 %s, 고장 %s' % (self.hw.dist, self.hw.estop, self.hw.fault)
            elif not self.pause(1.5, lambda: d.road() is not None) and nav.state in RUNNING:
                r = '앞에 길이 보이지 않아 출발하지 않았습니다.'
            elif nav.state != 'VOICE_STOP':
                r = d.park(max(1.0, self.drive_sec - (time.time() - t0)))
        except BaseException:
            self.hw.stop()
            self.hw.enabled = False
            self.finish(n, '주행 프로그램 오류')
            raise
        self.finish(n, r)

    def finish(self, n, r):
        h, br = self.hw, self.br
        h.stop()
        h.enabled = False
        with br._lock:
            s = br.nav.state
            if s not in ('VOICE_STOP', 'PARKED'):
                why = 'Pi 5와 연결이 끊겨 멈췄습니다.' if s == 'PI_LOST' else h.fault or (br.nav.fail_reason if s == 'PARK_FAILED' else r) or r or s
                if why == '시간 끝':
                    why = '%.0f초 안에 칸을 찾지 못해 멈췄습니다.' % self.drive_sec if self.goal else '주행 시간 %.0f초가 끝나 멈췄습니다.' % self.drive_sec
                br.nav._fail(str(why))              # 정지 요청을 걸어 둠
                br._apply(br.nav.step(br.clock(), True))
        e = time.time() + 1.0
        while h.applied != (0, 0) and time.time() < e:
            time.sleep(0.01)
        with br._lock:
            s = br.nav.state
            phase = {'VOICE_STOP': 'stopped', 'PARKED': 'parked'}.get(s, 'failed')
            text = {'stopped': '정지했습니다.', 'parked': '주차를 마쳤습니다.'}.get(phase, br.nav.fail_reason)
            if h.applied != (0, 0):
                phase, text = 'failed', '모터가 멈췄는지 확인하지 못했습니다. ' + text
            self.last, self.end, self.order = phase, dict(n=n, phase=phase, text=text), None
        RP.drive_log.end(br, phase, text)
        self.say('명령 %d 끝: %s %s' % (n, phase, text), '모터', h.applied, 'estop', h.estop)


def make_unlock(AC, stlink_min):
    """STM32의 고장 기록이 통신 끊김·초음파뿐일 때만 다시 시작함. 아니면 이유를 돌려줌"""
    def unlock():
        AC.fix_stlink()
        L = stlink_min.STLink()
        try:
            L.connect()
            r = L.read(AC.DEM_RECORDS, 56)
            # 링크 주소가 달라진 펌웨어에서는 임의 RAM을 정상 DTC로 오인하지 않는다.
            codes = (0xC10000, 0x500100, 0x500200, 0x500300, 0x500400, 0x500500, 0xC07300)
            if len(r) != 56 or any(int.from_bytes(r[i*8:i*8+4], 'little') != code
                                   for i, code in enumerate(codes)):
                return '펌웨어의 고장 기록 주소를 확인해 주세요.'
            bad = [AC.NAMES[i] for i in range(2, 7) if r[i * 8 + 4] & 9]
            if bad:
                return '차량 고장(%s)으로 잠겨 있습니다. 차량을 확인해 주세요.' % ', '.join(bad)
            AC.reset(L)
        finally:
            L.close()
        time.sleep(1.0)
        return None
    return unlock


def web_go(max_minutes, logname, drive_sec=180, env=None):
    """max_minutes: 켜 두는 시간(분), drive_sec: 명령 하나의 길 주행 제한 시간(초). 주차 순서는 color_park와 ParkNav의 제한을 따름"""
    G = sys.modules['__main__'].__dict__ if env is None else env
    say, QUIT, LIVE = G['say'], G['QUIT'], G['LIVE']
    agv = h = br = rl = None
    if QUIT.is_set():
        say('QUIT가 켜져 있어 시작하지 않음'); return
    try:
        with open('/sys/class/net/can0/operstate') as f:
            busy = f.read().strip() != 'down'
        if busy:
            say('CAN이 이미 켜져 있음 (다른 주행 중). 시작하지 않음'); return
    except IOError:
        pass
    try:
        say('칸 색', protocol.COLORS)
        G['setcan'](True); h = G['_cs'](logname); rl = G['Relay'](); agv = RP.ParkAgv(); LIVE[0] = G['LV'].Live(agv); LIVE[0].tag = '준비 중'; hw = agv.hw
        def show(t): LIVE[0].tag = t
        br = make_bridge(hw)
        s = Session(agv, br, say, QUIT, G['start_ok'], show, drive_sec)
        def keep(d): G['BX'][0] = d
        s.on_drive = keep
        if G.get('AC') and G.get('stlink_min'):
            s.unlock = make_unlock(G['AC'], G['stlink_min'])
        if not G['cam_ok'](agv):
            say('앞 카메라 화면이 오지 않음'); return
        br.start(); time.sleep(6)
        say('준비', hw.dist, hw.angle, hw.estop, hw.fault, 'Pi', br.pi_link, '길', agv.pred)
        if not br.pi_link or not G['start_ok'](hw):
            say('출발 조건 미달'); return
        say('웹 명령 기다림 (%s분)' % max_minutes)
        s.serve(time.time() + max_minutes * 60)
    except BaseException:
        import traceback; say('오류', traceback.format_exc()[-900:])
    finally:
        if br and br.car: br.car.closing = True
        if agv: agv.hw.enabled = False; agv.set_mode(MANUAL); agv.hw.stop(); time.sleep(0.5)
        if br: G['EV'].extend(br.events); br.stop()
        if agv:
            agv.hw.release_stop(); time.sleep(0.5); say('끝 모터', agv.hw.applied, 'estop', agv.hw.estop); G['TR'][0] = list(agv.hw.trace)
            if LIVE[0]: LIVE[0].stop()
            agv.close(); agv.hw.shutdown()
        if rl: rl.on = False
        if h: h[0].terminate(); h[0].wait(); h[1].close()
        G['setcan'](False); say('DONE')
