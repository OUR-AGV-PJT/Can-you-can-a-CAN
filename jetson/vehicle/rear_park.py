# -*- coding: utf-8 -*-
"""후방 카메라 후진 주차 (실차 시험용). 칸 판단은 Pi 5 후방 카메라만 쓰고, 순서와 보호 장치는 저장소 saypark_bridge를 그대로 씀.
앞 카메라는 길 따라가기에만 씀."""
import json, os, socket, struct, sys, time
D = '/workspace/stm32_flash/'
for p in (D + 'saypark', D + 'saypark/lib'):
    if p not in sys.path:
        sys.path.insert(0, p)
import bump_drive, color_park, pjt13_can
from agv13.controller import MANUAL
from saypark_bridge.bridge import SayParkBridge
from saypark_bridge.mqtt_link import MqttLink
from saypark_bridge.navigator import Navigator

try:                                    # 주행 기록 (Firestore용). 파일이 없거나 잘못돼도 기록 없이 그대로 주행함
    sys.modules.pop('drive_log', None)
    import drive_log
except Exception:
    class drive_log(object):
        attach, begin, end = staticmethod(lambda br: br), staticmethod(lambda *a, **k: False), staticmethod(lambda *a, **k: None)

# 화면에 쓰는 칸 이름. 목표 색(NAV_GOAL의 color)을 따라감
NAMES = {'red': '빨간색', 'orange': '주황색', 'yellow': '노란색', 'green': '초록색', 'blue': '파란색', 'purple': '보라색'}
TAG = {'SEARCH': '%s 칸 찾는 중', 'FOUND': '%s 칸 발견, 정지 중', 'REVERSING': '%s 칸 쪽으로 방향 맞춰 후진 중',
       'IDLE': '길 따라 주행, 명령 기다리는 중', 'PARKED': '%s 칸에 주차 완료', 'PARK_FAILED': '주차 실패, 정지 완료', 'PI_LOST': 'Pi 5 끊김, 정지 완료'}


class ParkHw(pjt13_can.CanHardware):
    """STOP_REQUEST(0x110)를 함께 보내는 CAN 하드웨어. 게이트웨이 역할도 함."""
    stopreq = None
    ecu = (1, 0)        # STM32 상태(3이면 고장으로 잠김), 지금 고장 수

    @property
    def state(self):
        return self

    def __init__(self, cfg):
        self.stopreq = None
        super(ParkHw, self).__init__(cfg)
        self._es = (0, 0)

    def request_stop(self, reason):
        self.stopreq = int(reason)
        self.target = (0, 0)

    def release_stop(self):
        self.stopreq = 0

    def _loop(self):
        n, nxt = 0, 0.0
        while not self._quit.is_set():
            now = time.monotonic()
            hold = bool(self.stopreq) or self.estop[0]
            l, r = self.target if self.enabled and not hold else (0, 0)
            if now >= nxt:
                nxt = now + 0.02
                mode = 2 if (l or r) else 0
                try:
                    self.sock.send(struct.pack('=IB3x8s', 0x080, 1, bytes([n | 0x10]) + bytes(7)))
                    self.sock.send(struct.pack('=IB3x8s', 0x100, 4, struct.pack('bbBB', (l + r) // 2, l - r, mode | n << 4, 0) + bytes(4)))
                    if self.stopreq is not None:
                        q = self.stopreq
                        self.sock.send(struct.pack('=IB3x8s', 0x110, 1, bytes([(1 if q else 0) | q << 1 | n << 4]) + bytes(7)))
                except OSError as e:
                    self.trip('CAN 송신 오류 %s' % e)
                n = (n + 1) & 15
            try:
                f = self.sock.recv(16)
            except socket.timeout:
                continue
            i = struct.unpack('=I', f[:4])[0]
            if i == 0x220:
                self.dist, a, b = struct.unpack('<Hhh', f[8:14])
                self.angle = (a / 10.0, b / 10.0)
            elif i == 0x010:
                self.estop = (f[8] & 1, f[8] >> 1 & 7)
                if self.enabled and self.estop[0] and self.estop[1] != 3:
                    self.trip('STM32 비상정지 원인 %d' % self.estop[1])
            elif i == 0x300:
                self.ecu = (f[8] & 15, f[9])
            elif i == 0x200:
                self.applied = struct.unpack('bb', f[8:10])
                self.trace.append((round(now, 2), l, r) + self.applied + (self.dist,))
                if (l or r) and self.applied == (0, 0):
                    self._bad = self._bad or now
                    if now - self._bad > 0.3:
                        self.trip('앞쪽 초음파 센서 값이 끊김' if not self.dist else 'STM32가 명령을 적용하지 않음')
                else:
                    self._bad = None


class ParkAgv(pjt13_can.CanAgv):
    def _make_hardware(self, hardware):
        return ParkHw(self.cfg)


class Gw(object):
    def __init__(self, hw):
        self.hw, self.request_stop, self.release_stop, self.state = hw, hw.request_stop, hw.release_stop, self

    def estop(self):
        return self.hw.estop


class ParkNav(Navigator):
    """저장소 순서를 그대로 씀: 목표 색 발견 -> 정지 -> 후진 -> 색이 안 보이면 주차 완료. 여기에 두 가지만 더함.
    (1) 후진 전에 방향을 맞추는 동안(aiming)은 안 보여도 완료로 보지 않음
    (2) 완료하려면 목표 색으로 추론한 서로 다른 새 화면 GONE_N장에서 이어서 안 보여야 함 (eye: PoseLink)"""
    GONE_N, AIM_S = 3, 30.0
    aiming, eye, gone_ok, extra_done = True, None, False, False      # gone_ok: 색이 사라짐, extra_done: 추가 후진까지 끝남

    def _reset_park(self):
        super(ParkNav, self)._reset_park()
        self.aiming, self.gone_ok, self.extra_done = True, False, False

    def reversing(self, on, now):
        """on: 방향을 맞췄으니 후진 단계 시작, False: 방향 맞추기로 돌아감"""
        self.aiming, self.reverse_start, self.unseen_since = not on, now, None
        self.seen_in_reverse = True                 # 방향을 맞추면서 색을 확인했음
        if self.eye:
            self.eye.gone = self.eye.jump = 0

    def _reverse_step(self, now, drive_loop_ok):
        e = self.eye
        if e is not None and e.t is not None and e.q[1].get('color') != self.goal_color:
            return self._fail('후방 인식이 목표 색을 보고 있지 않음')
        if not self.aiming and not self.gone_ok and e is not None and e.jump >= 6:
            return self._fail('크게 보이던 칸이 갑자기 안 보임 (인식 실패)')
        if not self.aiming and not self.gone_ok and e is not None and e.gone >= self.GONE_N:
            r = super(ParkNav, self)._reverse_step(now, drive_loop_ok)
            if self.state != 'PARKED':
                return r
            self.state, self.gone_ok = 'REVERSING', True        # 완료 전에 카메라가 못 보는 만큼 더 후진
        if not drive_loop_ok:
            return self._fail('주행 루프 끊김')
        if not self.slot_fresh(now):
            return self._fail('칸 정보 끊김')
        if now - self.reverse_start > (self.AIM_S if self.aiming else self.reverse_timeout_s):
            return self._fail('방향 맞추기 시간 초과' if self.aiming else '후진 시간 초과')
        if self.gone_ok:
            if self.extra_done:
                self.state, self.fail_reason = 'PARKED', ''
                return self._stopped('주차 완료')
            return self._reversing('색이 사라져 조금 더 후진 중')
        return self._reversing('방향 맞추는 중' if self.aiming else '색이 안 보일 때까지 후진 중')


class PoseLink(object):
    """Pi가 보내는 칸 위치·방향 (test/saypark/pose)"""
    def __init__(self, host):
        import paho.mqtt.client as mqtt
        self.q, self.t, self.gone, self.shot = None, None, 0, None      # gone: 목표 색이 이어서 안 보인 새 화면 수
        self.area, self.jump = 0.0, 0               # area: 마지막으로 본 칸의 화면 넓이 비율, jump: 크게 보이던 칸이 갑자기 안 보인 화면 수
        self.c = mqtt.Client(client_id='jetson-pose')
        self.c.on_connect = lambda c, u, f, rc: c.subscribe('test/saypark/pose')
        self.c.on_message = self._msg
        self.c.connect_async(host, 1883, 10)
        self.c.loop_start()

    def _msg(self, c, u, x):
        t = time.monotonic()
        m = json.loads(x.payload.decode())
        if m.get('blob') or not m.get('color'):
            self.gone = self.jump = 0
            self.area = m.get('area') or 0.0
        elif m.get('shot') != self.shot and m['age'] < 0.3:
            if self.area > 0.15:                    # 후진으로 사라질 때는 화면 아래로 점점 줄어듦. 크게 보이다 없어지면 인식 실패
                self.jump += 1
            else:
                self.gone += 1
        self.shot = m.get('shot')
        self.q, self.t = (m['seq'], m, t - m['age']), t

    def close(self):
        self.c.disconnect()
        self.c.loop_stop()


class ParkIO(object):
    """color_park.ColorPark가 쓰는 입출력. 쉬는 동안마다 안전 점검을 함"""
    STALE = 0.3

    def __init__(self, d, link):
        self.d, self.link, self.want, self.log = d, link, (0, 0), []
        self.now = time.monotonic

    def wait(self, sec):
        time.sleep(sec)
        d, h = self.d, self.d.hw
        ok = d.tick('PARK')
        o, s = d.poll()
        if s == 'PARKED':
            h.stop()
            return
        why = h.fault or d.why or (None if ok else '중단') or ('비상정지 %s' % (h.estop,) if h.estop[0] else None)
        if why is None and s != 'REVERSING':
            why = '%s %s' % (s, d.br.nav.fail_reason)
        if why is None and (self.link.t is None or self.now() - self.link.t > self.STALE or self.link.q[1]['age'] > self.STALE):
            why = '칸 위치 정보 끊김'
        if why:
            h.stop()
            raise color_park.Abort(why)

    def motors(self, l, r):
        self.want = (l, r)
        self.d.hw.set_motors(l / 100.0, r / 100.0)

    def applied(self):
        return self.d.hw.applied

    def pose(self):
        q = self.link.q
        if q and (not self.log or self.log[-1][1] != q[0]):
            self.log.append((round(q[2], 3), q[0], self.d.hw.applied, q[1]))
        return q

    def front(self):
        return self.d.hw.dist

    def reversing(self, on):
        with self.d.br._lock:
            if self.d.br.nav.state == 'REVERSING':
                self.d.br.nav.reversing(on, self.now())

    def gone(self):
        return self.d.br.nav.gone_ok

    def finish(self):
        self.d.br.nav.extra_done = True
        e = self.now() + 1.0
        while self.d.br.nav.state == 'REVERSING' and self.now() < e:
            self.wait(0.02)
        if self.d.br.nav.state != 'PARKED':
            raise color_park.Abort('주차 완료 처리 안 됨: %s' % self.d.br.nav.state)

    def say(self, *a):
        self.d.say(*a)


def make_bridge(hw, host=os.environ.get('SAYPARK_PI_HOST', 'raspberrypi.local')):
    return drive_log.attach(SayParkBridge(Gw(hw), MqttLink('jetson', host), ParkNav(reverse_speed=-30, max_offset=1.0, reverse_timeout_s=14.0, found_confirm=3)))


class RearPark(bump_drive.BumpDrive):
    def __init__(self, agv, say, quit_event, bridge, name, show):
        super(RearPark, self).__init__(agv, say, quit_event)
        self.br, self.name, self.show, self.last, self.N = bridge, name, show, None, []

    def poll(self):
        o, s = self.br.poll_drive_override(), self.br.nav.state
        if s != self.last:
            self.say('%.1f초 %s' % (self.el(), s), self.br.nav.fail_reason, '칸', self.br.nav.slot and {k: self.br.nav.slot[k] for k in ('color', 'offset', 'near', 'confidence')},
                     '모터', self.hw.applied)
            self.last = s
            t = TAG.get(s, s)
            self.name = NAMES.get(self.br.nav.goal_color, self.name)
            self.show(t % self.name if '%s' in t else t)
        return o, s

    def tick(self, tag):
        ok = super(RearPark, self).tick(tag)
        o, s = self.poll()
        if self.phase == 'SEARCH' and s not in ('IDLE', 'SEARCH') and self.why is None:
            self.why = s
        return ok and self.why is None

    def slot(self):
        m = self.br.nav.slot
        return m if self.br.nav.is_target(m) else None

    def sweep(self):
        """제자리에서 왼쪽으로 조금씩 돌며 후방 카메라로 칸 찾기"""
        self.phase, self.t0, self.hw.enabled = 'SWEEP', time.time(), True
        for k in range(12):
            self.tick('SWEEP')
            if self.br.nav.state != 'SEARCH':
                return True
            if not self.move(-0.3, 0.4, 0.2, 'SWEEP'):
                return False
            time.sleep(0.25)
            self.poll()
        return self.br.nav.state != 'SEARCH'

    def park(self, sec):
        own, r = drive_log.begin(self.br), '코드 오류'      # 웹 명령이면 web_go가 이미 열어 두었으므로 False
        try:
            r = self._park(sec)
            return r
        finally:
            if own:
                drive_log.end(self.br, None, r)

    def _park(self, sec):
        self.phase = 'SEARCH'
        if self.br.nav.state in ('IDLE', 'SEARCH'):
            self.run(sec)
        else:
            self.why = self.br.nav.state
        why, self.why, self.phase = self.why, None, 'PARK'
        if why not in ('FOUND', 'REVERSING'):
            return why or '시간 끝'
        # 정지 1초가 끝나 후진이 허용될 때까지 기다림
        self.link = link = PoseLink(self.br.link.host)
        self.br.nav.eye = link
        try:
            e = time.time() + 4
            while self.br.nav.state == 'FOUND' and time.time() < e and not self.quit.is_set():
                self.tick('PARK')
                self.poll()
                time.sleep(0.02)
            if self.br.nav.state != 'REVERSING' or self.quit.is_set() or self.hw.fault or self.why:
                self.br.nav.abort_park(self.hw.fault or self.why or '중단')
                return self.hw.fault or self.why or self.br.nav.state
            # 발견 뒤 걸어 둔 정지 요청(원인 3)이 STM32에서 풀렸다고 올 때까지 기다림. 다른 원인은 기다리지 않음
            w = time.time() + 0.5
            while self.hw.estop == (1, 3) and time.time() < w and self.br.nav.state == 'REVERSING' and not self.quit.is_set():
                self.poll()
                time.sleep(0.01)
            self.io = ParkIO(self, link)
            while link.t is None and time.time() < e:
                self.poll()
                time.sleep(0.02)
            self.hw.enabled = True
            self.plan = color_park.ColorPark(self.io)
            try:
                ok, info = self.plan.run()
            except color_park.Abort as x:
                ok, info = False, x
            self.hw.stop()
            self.hw.enabled = False
            self.say('%.1f초 끝' % self.el(), info, '후진 %.2f칸, 회전 %.0f도' % (self.plan.rev / color_park.SIDE, self.plan.net * 57.3))
            if not ok:
                self.br.nav.abort_park('주차 중단: %s' % info)
            self.poll()
            return self.br.nav.state if ok else str(info)
        except BaseException:
            self.br.nav.abort_park('코드 오류')
            raise
        finally:
            self.hw.stop()
            self.hw.enabled = False
            self.br.nav.eye = None
            link.close()
