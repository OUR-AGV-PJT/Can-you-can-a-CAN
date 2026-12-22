# -*- coding: utf-8 -*-
"""칸 사진 보충 촬영: 길을 따라가다 원하는 칸을 지나면 멈춰 좌우로 돌고 후진하며 여러 각도로 찍음.
차는 직접 움직이고, 사진 저장은 Pi의 rec.sh가 함. 여기의 색 확인은 멈출 때를 정하는 데만 씀."""
import math, os, threading, time
import cv2, numpy as np
import bump_drive
import photo_geo as geo

HSV = dict(orange=[((9, 130, 110), (20, 255, 255))], yellow=[((22, 110, 110), (36, 255, 255))],
           green=[((65, 60, 60), (92, 255, 255))], purple=[((119, 60, 40), (150, 255, 255))])
ORDER = ('purple', 'green', 'orange', 'yellow')
DELAY = dict(yellow=4.5)      # 노랑 칸 바로 뒤는 매트 끝에 붙어 있어, 여유가 생기는 곳까지 더 가서 멈춤
STALE = 0.5
MOVE = 2.0                                      # 움직였으면 후방 화면이 이만큼은 달라짐 (0~255)
SIDE = 2.354                                    # 칸 한 변 (카메라 높이 = 1)
C = np.array([0.10, -1.70])                     # 차 몸체 중심 (카메라 기준)
CORNER = C + np.array([[1.65, 1.365], [-1.65, 1.365], [1.65, -1.53], [-1.65, -1.53]])
KEEP = 0.15 * SIDE                              # 매트 끝에서 바퀴 모서리까지 남길 거리
CCW, CW = (-0.30, 0.40), (0.40, -0.30)
W_CCW, W_CW, V_BACK, V_FWD = 0.394, 0.359, 0.72, 0.86       # 실차에서 구한 값 (rad/s, 카메라 높이/s)
PULSE, MAX_LEFT, MAX_RIGHT = math.radians(8), math.radians(72), math.radians(24)


class Abort(Exception):
    pass


def blobs(f):
    """색별 가장 큰 덩어리 (x0, y0, x1, y1, 넓이), 160x120 기준"""
    s = cv2.resize(f, (160, 120), interpolation=cv2.INTER_AREA)
    h, o = cv2.cvtColor(s, cv2.COLOR_BGR2HSV), {}
    for c, R in HSV.items():
        m = sum(cv2.inRange(h, np.array(a, np.uint8), np.array(b, np.uint8)) for a, b in R)
        n, _, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
        if n > 1:
            k = st[1:][st[1:, 4] > max(120, 0.12 * st[1:, 4].max())]    # 길이 칸을 가르면 나뉜 조각을 합침
            if len(k):
                o[c] = (int(k[:, 0].min()), int(k[:, 1].min()), int((k[:, 0] + k[:, 2]).max()), int((k[:, 1] + k[:, 3]).max()), int(k[:, 4].sum()))
    return o


class Trigger(object):
    """칸이 화면 아래까지 크게 보인 뒤(차가 막 지난 칸) 아래쪽 끝이 화면 안으로 올라오거나 왼쪽으로 거의 빠지면 그 색을 알림. 색마다 한 번"""
    def __init__(self, want):
        self.want, self.arm, self.due = list(want), {}, {}

    def update(self, b, t):
        for c in list(self.want):
            if c in self.due:
                if t >= self.due[c]:
                    self.want.remove(c)
                    del self.due[c]
                    return c
                continue
            q = b.get(c)
            if q and q[3] >= 118 and q[4] > 2000:
                n = self.arm.get(c, (0, 0))[0]
                self.arm[c] = (n + 1, t)
            elif c in self.arm and t - self.arm[c][1] > 4.0:
                del self.arm[c]
            elif q and c in self.arm and self.arm[c][0] >= 3 and (q[3] < 113 and q[4] > 500 or q[2] <= 40):
                del self.arm[c]
                self.due[c] = t + DELAY.get(c, 0.0)
                if t >= self.due[c]:
                    self.want.remove(c)
                    del self.due[c]
                    return c
        return None


class RearCam(object):
    def __init__(self, url='http://%s:8080/stream.mjpg' % os.environ.get('SAYPARK_PI_HOST', 'raspberrypi.local')):
        self.url, self.f, self.t, self.on = url, None, 0.0, True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        import urllib.request
        while self.on:
            try:
                s, buf = urllib.request.urlopen(self.url, timeout=2), b''
                while self.on:
                    d = s.read(4096)
                    if not d:
                        break
                    buf += d
                    e = buf.rfind(b'\xff\xd9')
                    a = buf.rfind(b'\xff\xd8', 0, e) if e > 0 else -1
                    if a >= 0:
                        j, t, buf = buf[a:e + 2], time.time(), buf[e + 2:]
                        f = cv2.imdecode(np.frombuffer(j, np.uint8), 1)
                        if f is not None:
                            self.f, self.t = cv2.rotate(f, cv2.ROTATE_180), t
                s.close()
            except Exception:
                time.sleep(0.3)

    def close(self):
        self.on = False


class Edges(object):
    """매트 끝 직선을 기억하고, 차가 움직인 만큼 옮겨 바퀴 모서리까지 남은 거리를 구함"""
    def __init__(self):
        self.L, self.side, self.held = [], False, False

    def see(self, F):
        """멈춘 상태의 화면 여러 장에서 2장 이상 같은 자리에 나온 직선만 받아들임"""
        A = [[(n, d) for n, d, _ in geo.mat_edges(f)] for f in F]
        new = []
        for i, a in enumerate(A):
            for n, d in a:
                g = [q for b in A for q in b if q[0].dot(n) > 0.985 and abs(q[1] - d) < 0.08 * max(d, 2)]
                k = sum(any(q[0].dot(n) > 0.985 and abs(q[1] - d) < 0.08 * max(d, 2) for q in b) for b in A)
                if k >= min(2, len(F)) and all(q[0].dot(n) < 0.95 for q in new):
                    m = np.mean([q[0] for q in g], 0)
                    new.append((m / np.hypot(*m), float(np.median([q[1] for q in g]))))
        gap = lambda q: float((q[1] - CORNER.dot(q[0])).min())
        ok, held = [], False
        for q in new:
            old = [o for o in self.L if o[0].dot(q[0]) >= 0.87]
            if old and not self.held and gap(q) - min(map(gap, old)) > 0.12 * SIDE:
                held = True                     # 갑자기 멀어진 값은 다음 확인에서도 같아야 받아들임
            else:
                ok.append(q)
        self.held = held
        self.L = [q for q in self.L if all(q[0].dot(n) < 0.87 for n, _ in ok)] + ok
        self.side = self.side or any(n[0] > 0.8 for n, _ in ok)

    def turn(self, th):                         # th: 왼쪽(CCW)이 +
        c, s = math.cos(th), math.sin(th)
        R = np.array([[c, s], [-s, c]])
        self.L = [(R @ n, float((R @ n) @ C + d - n @ C)) for n, d in self.L]

    def back(self, x):
        self.L = [(n, float(d - n[1] * x)) for n, d in self.L]

    def margin(self, x=0.0, th=None):
        """x만큼 후진한 뒤, 또는 th만큼 도는 동안의 가장 작은 여유"""
        m = 9.0
        for n, d in self.L:
            if th is None:
                m = min(m, float((d - n[1] * x - CORNER @ n).min()))
            else:
                for t in np.linspace(0, th, 5):
                    c, s = math.cos(t), math.sin(t)
                    k = np.array([[c, s], [-s, c]]) @ n
                    m = min(m, float((k @ C + d - n @ C - CORNER @ k).min()))
        return m


class PhotoStops(bump_drive.BumpDrive):
    def __init__(self, agv, say, quit_event, cam, want=ORDER, show=None, keep_p=KEEP):
        super(PhotoStops, self).__init__(agv, say, quit_event)
        self.cam, self.trig, self.show, self.log = cam, Trigger(want), show or (lambda t: None), []
        self.keep_p = keep_p
        self.stop_for, self.seen, self.phase, self.end = None, 0.0, 'DRIVE', None

    # ---------------------------------------------------------------- 점검
    def tick(self, tag):
        ok = super(PhotoStops, self).tick(tag)
        t, now = self.cam.t, time.time()
        if now - t > STALE and self.why is None:
            self.why = '후방 화면 끊김'
        if self.phase == 'DRIVE' and self.why is None and t != self.seen and self.cam.f is not None:
            self.seen = t
            c = self.trig.update(blobs(self.cam.f), t)
            if c:
                self.stop_for = c
                self.why = 'STOP_' + c
        return ok and self.why is None

    def check(self, tag):
        ok, h = self.tick(tag), self.hw
        why = self.why or h.fault or ('비상정지 %s' % (h.estop,) if h.estop[0] else None) or (None if ok else '중단')
        if why is None and self.end and time.time() > self.end:
            why = '전체 시간 끝'
        if why:
            h.stop()
            raise Abort(why)

    def act(self, l, r, sec):
        self.check('PHOTO')
        self.hw.set_motors(l, r)
        e = time.time() + sec
        while time.time() < e:
            self.check('PHOTO')
            time.sleep(0.01)
        self.hw.stop()
        self.rest(0.4)

    def rest(self, sec):
        e = time.time() + sec
        while time.time() < e:
            self.check('PHOTO')
            time.sleep(0.02)

    # ---------------------------------------------------------------- 동작
    def look(self):
        F, t = [], 0.0
        e = time.time() + 1.0
        while len(F) < 3 and time.time() < e:   # 멈춘 뒤의 서로 다른 화면 3장
            if self.cam.t != t:
                t = self.cam.t
                F.append(self.cam.f)
            self.rest(0.08)
        self.edge.see(F)
        return blobs(F[-1]).get(self.color)

    def gray(self):
        return cv2.resize(cv2.cvtColor(self.cam.f, cv2.COLOR_BGR2GRAY), (64, 48), interpolation=cv2.INTER_AREA).astype(float)

    def moved(self, g0):
        self.bad = self.bad + 1 if np.abs(self.gray() - g0).mean() < MOVE else 0
        if self.bad >= 3:
            raise Abort('바퀴 명령은 나가는데 후방 화면이 그대로임')

    def turn(self, th, need=True):
        """th(라디안, 왼쪽이 +)만큼 제자리 회전. 매트 끝에 가까우면 돌지 않고 False"""
        if need and self.edge.margin(th=th) < self.keep:
            return False
        w, cmd = (W_CCW, CCW) if th > 0 else (W_CW, CW)
        a = self.look()
        g0 = self.gray()
        self.act(cmd[0], cmd[1], max(0.10, abs(th) * 0.92 / (w * self.kw) - 0.05))
        self.moved(g0)
        b, est = self.cam.f, th
        b = blobs(b).get(self.color)
        whole = lambda q: q and q[0] > 1 and q[2] < 159 and q[1] > 1 and q[3] < 119
        if whole(a) and whole(b):               # 칸이 통째로 보이면 실제로 돈 각도를 화면에서 구함
            g = lambda q: math.atan((q[0] + q[2] - 160) * 2 / geo.F)
            est = g(b) - g(a)
            if est * th > 0 and abs(est) > 0.15 * abs(th):
                self.kw = min(1.6, max(0.6, self.kw * max(0.8, min(1.25, 1 + 0.5 * (est / th - 1)))))
        self.phi += est
        self.path.append(('t', est))
        self.edge.turn(est)
        self.look()
        return True

    def go(self, x):
        """x > 0 후진, x < 0 전진 (카메라 높이 단위)"""
        v = V_BACK if x > 0 else V_FWD
        g0 = self.gray()
        self.act(*((-0.30, -0.30) if x > 0 else (0.30, 0.30)), sec=abs(x) / v - 0.05)
        self.moved(g0)
        self.edge.back(x)
        self.rev += x
        self.path.append(('g', x))
        return self.look()

    def sweep(self, n):
        """가운데에서 양쪽으로 n번씩 돌고 돌아옴"""
        p0 = self.phi
        for s in (1, -1):
            k = 0
            while k < n and abs(self.phi - p0) < n * PULSE and self.turn(s * PULSE):
                self.rest(0.35)
                k += 1
            self.face(p0)

    def face(self, target):
        """추정 방향 target으로 돌아옴"""
        for _ in range(14):
            d = target - self.phi
            if abs(d) < math.radians(4):
                return
            if not self.turn(max(-PULSE * 1.5, min(PULSE * 1.5, d)), need=self.color == 'purple'):
                return

    def side_views(self):
        """보라: 매트 옆 끝에 가까워 처음에는 조금만 돌 수 있음. 칸 쪽으로 틀며 후진해 안쪽으로 들어간 뒤 크게 돎"""
        mid = lambda q: (q[0] + q[2]) / 2.0
        step, far, wide, bg = 0.12 * SIDE, 0.0, [0.45, 0.85], 0
        self.rest(0.4)
        for _ in range(4):
            if self.edge.side:
                break
            self.look()
        if not self.edge.side:                  # 옆 끝을 못 봤으면 여유를 알 수 없으므로 움직이지 않음
            self.say('  매트 옆 끝을 못 봐서 움직이지 않음')
            return 0.0, 0.0, False
        self.sweep(2)
        for _ in range(26):
            q = self.look()
            if q is None or q[4] < 500 or self.rev > 1.40 * SIDE:
                break
            a = math.atan((80 - mid(q)) * 4 / geo.F)
            side = [n for n, d in self.edge.L if n[0] > 0.8]
            if side and self.rev < 0.8 * SIDE:  # 옆 끝에서 멀어지며 후진하도록 12도 안쪽으로 튼 방향까지
                a = max(a, math.asin(side[0][1]) + math.radians(12))
            a = max(-PULSE, min(PULSE, a))
            ok = abs(a) > math.radians(5) and self.phi + a < MAX_LEFT and (self.turn(a) or self.turn(a / 2))
            far = max(far, self.phi)
            if self.edge.margin(x=step) >= self.keep:
                self.go(step)
                ok = True
            self.rest(0.35)
            if wide and self.rev > wide[0] * SIDE:
                wide.pop(0)
                self.sweep(5)
            if not ok:
                self.say('  매트 끝이 가까워 후진 멈춤 %.2f칸' % (self.edge.margin() / SIDE))
                break
        back = self.rev
        t = time.time()
        self.sweep(5)
        self.say('  마지막 자리 좌우 촬영 t=%.2f~%.2f' % (t, time.time()), '화면', self.look())
        self.home(step)
        return far, back, len(wide) == 0

    def home(self, step):
        """옆 끝과 나란하게 맞추며 앞으로 돌아감. 여유가 모자란 동작은 하지 않고, 할 수 있는 동작이 없으면 그 자리에서 끝냄"""
        for _ in range(60):
            if self.rev < 0.05 and abs(self.phi) < math.radians(5):
                return
            room = self.edge.margin(x=-step) >= self.keep
            want = 0.0 if self.rev < 0.05 or not room or self.rev < 0.5 * SIDE else self.phi
            d = max(-PULSE, min(PULSE, want - self.phi))
            if abs(d) > math.radians(4) and (self.turn(d) or self.turn(d / 2)):
                continue
            if self.rev >= 0.05 and room:
                self.go(-min(step, self.rev))
                continue
            break
        if self.rev >= 0.05 or abs(self.phi) > math.radians(12):
            raise Abort('매트 끝이 가까워 돌아가지 못함 (여유 %.2f칸, 남은 거리 %.2f칸, %d도)' % (self.edge.margin() / SIDE, self.rev / SIDE, math.degrees(self.phi)))

    def views(self, c, q):
        mid = lambda q: (q[0] + q[2]) / 2.0
        # 1) 칸이 가운데를 지나 오른쪽 끝에 닿을 때까지 왼쪽으로
        centre, had = None, False
        while self.phi < MAX_LEFT - PULSE and self.turn(PULSE):
            self.rest(0.35)
            q = self.look()
            if q is None:
                if had:
                    break
                continue
            had = True
            if centre is None and mid(q) >= 72:
                centre = self.phi
            if q[2] >= 157 and mid(q) > 95:
                break
        far = self.phi
        # 2) 칸이 가운데 오게
        if centre is not None:
            for _ in range(10):
                q = self.look()
                if q is None:
                    self.face(centre)
                    q = self.look()
                    break
                if abs(mid(q) - 80) < 9:
                    break
                a = math.atan((80 - mid(q)) * 4 / geo.F)
                if not self.turn(max(-PULSE, min(PULSE, a))):
                    break
            q = self.look()
        # 3) 칸 쪽으로 조금씩 후진 (노랑은 전선 때문에 하지 않음)
        near = False
        if c != 'yellow' and centre is not None and q and abs(mid(q) - 80) < 20:
            step = 0.12 * SIDE
            for k in range(9):
                if self.edge.margin(x=step) < self.keep:
                    self.say('  매트 끝이 가까워 후진 멈춤', '%.2f칸' % (self.edge.margin() / SIDE))
                    break
                b0 = q
                q = self.go(step)
                self.rest(0.3)
                if q is None or q[3] - q[1] < 14 and q[3] >= 118:
                    break
                if k == 4:
                    near = True
                    self.sweep(2)
                    q = self.look()
                    if q is None:
                        break
        back = self.rev
        # 4) 후진한 만큼 전진해 제자리로
        while self.rev > 0.05:
            self.go(-min(self.rev, 0.24 * SIDE))
        # 5) 길 방향으로
        self.face(0.0)
        return far, back, near

    def shoot(self, c):
        """칸 하나 촬영. 끝나면 길 방향으로 돌아와 있음"""
        self.color, self.edge, self.phi, self.rev, self.kw, self.bad = c, Edges(), 0.0, 0.0, 1.0, 0
        self.path, self.keep = [], self.keep_p if c == 'purple' else KEEP
        self.show('촬영: ' + c)
        self.rest(0.6)
        x0, t0 = self.road(), time.time()
        q = self.look()
        self.say('%s 촬영 시작 t=%.2f' % (c, t0), '화면', q, '길 x', x0, '매트 여유 %.2f칸' % (self.edge.margin() / SIDE))
        far, back, near = self.side_views() if c == 'purple' else self.views(c, q)
        # 6) 앞 길 확인 (조금만 맞춤)
        for _ in range(4):
            self.rest(0.3)
            x = self.road()
            if x is None:
                raise Abort('앞 길을 다시 찾지 못함')
            if x0 is None or abs(x - x0) < 0.3:
                break
            if c == 'purple' and self.edge.margin(th=math.radians(-10 if x > x0 else 10)) < self.keep:
                break                           # 매트 옆 끝이 가까우면 맞추지 않고 길 주행에 맡김
            self.act(*(CW if x > x0 else CCW), sec=0.15)
        self.log.append((c, t0, time.time()))
        self.say('%s 촬영 끝 t=%.2f (%.0f초)' % (c, time.time(), time.time() - t0), '왼쪽 최대 %.0f도' % math.degrees(far),
                 '후진 %.2f칸' % (back / SIDE), '가까운 장면' if near else '', '길 x', x)

    def go_all(self, sec):
        """전체 실행. 끝난 이유를 돌려줌"""
        self.end = time.time() + sec
        why = '시간 끝'
        try:
            while self.trig.want and time.time() < self.end and not self.quit.is_set():
                self.phase, self.why, self.stop_for, self.nx = 'DRIVE', None, None, 0.0
                self.trig.arm.clear()
                self.trig.due.clear()
                self.show('길 따라 주행 (남은 칸 %d개)' % len(self.trig.want))
                self.run(self.end - time.time())
                self.phase = 'SHOOT'
                if not self.stop_for or self.quit.is_set():
                    why = self.why or ('중단' if self.quit.is_set() else '시간 끝')
                    break
                self.why = None
                self.hw.enabled = True
                self.shoot(self.stop_for)
                self.hw.enabled = False
            else:
                why = '모두 촬영' if not self.trig.want else ('중단' if self.quit.is_set() else '시간 끝')
        except Abort as x:
            why = '멈춤: %s' % x
        finally:
            self.hw.stop()
            self.hw.enabled = False
        self.say('촬영 결과', why, '찍은 칸', [q[0] for q in self.log], '남은 칸', self.trig.want)
        return why
