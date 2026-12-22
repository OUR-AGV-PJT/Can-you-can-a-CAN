# -*- coding: utf-8 -*-
"""주차 칸과 나란히 들어가는 후진 주차 계산과 순서 (실차 시험용, Python 3.6).
좌표는 parkpose.py와 같음: 카메라 아래 바닥이 원점, x=후방 화면 오른쪽, z=차 뒤쪽, 단위=칸 한 변/2.354 (SIDE = 칸 한 변).
칸 위치는 후방 카메라 값만 쓰고, 안 보이는 동안은 모터 출력으로 잠깐 이어서 계산함."""
import math

SIDE = 2.354
BODY = (0.10, -1.70)        # 차 몸체 중심 (사진과 24번 주행의 회전 중심으로 구함, 오차 약 0.2)
PSI = math.radians(-4.0)     # 차 몸체 축과 카메라 축의 각도 차 (2026-12-22 14:43 이후 녹화로 구함, 오차 약 2도)
# 2026-12-22 22번·24번 주행을 함께 맞춘 값: 최대 출력일 때의 회전 속도, 회전 중심 / 후진·전진 속도, 밀림, 좌우 출력 차의 효과
DEAD = 0.0643
TURN_L, ROT_L = 0.394, (-0.075, -1.90)      # CCW
TURN_R, ROT_R = 0.359, (-0.17, -1.57)       # CW
V_BACK, W_BACK, V_FWD, W_FWD, K_STEER = 0.72, -0.022, 0.86, 0.007, 0.15
REAR, FRONT, HALF = 0.58, 0.65, 0.70        # 차 중심에서 바퀴 뒤끝, 앞끝, 옆까지 (칸 단위). 후방 카메라는 0.72까지 나옴
AIM = 0.05                  # 매트 끝에서 이만큼(칸) 떨어진 쪽으로 맞춤
# 칸 색별 배치 (칸 중심 기준, 칸 단위, X=주차했을 때 차 뒤쪽, Y=바닥 가장자리 쪽). 2026-12-22 후방 녹화 4개의 칸 자세와 매트 끝선으로 구함
# mat: (앞 끝, 뒤 끝, 안쪽 끝, 가장자리 끝), edge: 가장자리 끝까지 거리와 각도(도), lane: 길을 따라갈 때 차 몸체가 지나는 자리 (X, Y, 각도)
GEO = {
    'green': dict(mat=(-2.25, 4.5, -5.4, 0.95), edge=(0.95, 0.0),
                  lane=[(2.0, 0, 0), (1.0, 0, 0), (0, 0, 0), (-0.5, 0, 0), (-1.0, 0, 0), (-1.4, -0.05, 10), (-0.9, -0.15, 30), (-0.5, -0.45, 42), (-0.75, -0.72, 52),
                        (-0.95, -1.0, 62), (-1.05, -1.4, 72), (-1.0, -1.65, 82), (-1.2, -0.8, 90), (-1.2, -1.6, 90), (-1.15, -2.4, 90)]),
    'purple': dict(mat=(-4.8, 1.96, -5.4, 0.96), edge=(0.96, 0.9),
                   lane=[(0.5, -0.2, -15), (0, -0.15, -13), (-0.65, -0.07, -9), (-1.0, 0.0, -7), (-1.4, 0.05, -3), (-1.7, 0.1, 1), (-2.0, 0.1, 9), (-2.3, 0.05, 20),
                         (-2.5, 0.0, 28), (-1.6, -0.2, -4), (-1.9, -0.1, 13), (-2.2, -0.25, 25), (-2.7, -0.27, 33), (-3.1, -0.5, 34)]),
    'red': dict(mat=(-3.1, 1.97, -2.5, 0.96), edge=(0.96, 3.8),
                lane=[(0, 0, -20), (-0.6, 0.0, -14), (-1.0, 0.25, -8), (-1.5, 0.27, 0), (-2.0, 0.25, 8), (-2.3, 0.08, 22), (-2.45, -0.1, 30)]),
    'orange': dict(mat=(-2.0, 5.0, -2.5, 0.93), edge=(0.93, 0.5),
                   lane=[(0, 0, 0), (-0.7, 0.05, 3), (-0.95, 0.04, 12), (-1.2, -0.02, 24), (-1.4, -0.12, 33), (-1.5, -0.24, 38)]),
}
# 계획 방식. keep: 차 모서리와 매트 끝 사이에 남길 거리(칸, 시작 자리가 더 좁으면 시작 자리만큼), w: 끝에 가까운 계획에 주는 벌점,
# tol: 옆으로 이만큼(칸, 멀 때/가까울 때)까지는 고치지 않고 그대로 들어감, cap: 끝까지 거리를 지도 값보다 이만큼까지만 크게 믿음,
# stop: 시작 자리보다 이만큼 더 나가면 정지, fwd: 먼저 앞으로 나가도 되는 거리(칸)
WIDE = dict(keep=0.01, w=10.0, tol=(0.08, 0.13), cap=0.07, stop=0.08, fwd=0.0)      # 초록: 22~24번 주행 자리에서 더 나은 값
TIGHT = dict(keep=0.06, w=40.0, tol=(0.14, 0.14), cap=0.02, stop=0.05, fwd=0.8)     # 옆 끝이 0.2칸 앞이라 크게 돌면 앞 모서리가 나감
MAT, LANE, EDGE, WAY = GEO['green']['mat'], GEO['green']['lane'], GEO['green']['edge'], WIDE
CCW, CW = (-30, 40), (40, -30)


def use(color):
    """주차할 칸 색을 정함. 매트 배치를 재지 않은 색이면 False"""
    global MAT, LANE, EDGE, WAY
    if color not in GEO:
        return False
    MAT, LANE, EDGE, WAY = GEO[color]['mat'], GEO[color]['lane'], GEO[color]['edge'], WIDE if color == 'green' else TIGHT
    return True


class Abort(Exception):
    pass


def wrap(a, p=2 * math.pi):
    return (a + p / 2) % p - p / 2


def rate(l, r):
    """모터 출력(%) -> (후진 속도, 회전 속도)"""
    f = lambda u: math.copysign(max(abs(u) / 100.0 - DEAD, 0), u) if u else 0.0
    a, b = f(l), f(r)
    if not a and not b:
        return 0.0, 0.0
    if l * r < 0:
        q = (abs(a) + abs(b)) / (0.7 - 2 * DEAD)
        return 0.0, (-TURN_L if r > 0 else TURN_R) * q
    q = abs(a + b) / (0.6 - 2 * DEAD)
    if l < 0 or r < 0:
        return q * V_BACK, W_BACK * q - K_STEER * (b - a)
    return -q * V_FWD, W_FWD * q - K_STEER * (b - a)


def icr(cmd):
    if cmd[0] * cmd[1] < 0:
        return ROT_L if cmd[1] > 0 else ROT_R
    return BODY


def margin(s, y, f, low=None):
    """(남은 거리, 옆, 각도)일 때 차 네 모서리에서 매트 끝까지 가장 짧은 거리 (칸 단위, 음수면 밖)"""
    X, Y, c, n = -s / SIDE, -y / SIDE, math.cos(f), math.sin(f)
    m, low = 9.0, MAT[3] if low is None else low
    for a in (REAR, -FRONT):
        for b in (HALF, -HALF):
            u, v = X + a * c - b * n, Y + a * n + b * c
            m = min(m, u - MAT[0], MAT[1] - u, v - MAT[2], low - v)
    return m


def turn(p, c, a):
    x, z, s, k = p[0] - c[0], p[1] - c[1], math.sin(a), math.cos(a)
    return c[0] + k * x - s * z, c[1] + s * x + k * z


class Tracker(object):
    """칸 위치(x, z, th라디안)를 모터 출력으로 이어 가고, 카메라 값이 오면 바로잡음"""
    def __init__(self, latency=0.20):
        self.S, self.lat = None, latency
        self.M = (0.0, 0.0, 0.0)            # 처음 카메라 좌표 -> 지금 카메라 좌표
        self.H, self.votes = [], [0, 0]
        self.kv, self.kw, self.n, self.seen_t, self.bad = 1.0, 1.0, 0, None, 0
        self.blind = 0.0                    # 마지막으로 본 뒤 움직인 거리
        self.off, self.E, self.edge = None, [EDGE[0], math.radians(EDGE[1])], None
        # off: 칸 각도 -> 차 뒤쪽이 향할 방향, E: 칸 중심에서 매트 끝까지 거리(칸)와 각도, edge: 마지막으로 본 매트 끝 (시각, x, z, 각도)

    @staticmethod
    def app(M, p):
        c, s = math.cos(M[2]), math.sin(M[2])
        return (M[0] + c * p[0] - s * p[1], M[1] + s * p[0] + c * p[1]) + ((p[2] + M[2],) if len(p) > 2 else ())

    @staticmethod
    def inv(M, p):
        c, s = math.cos(M[2]), math.sin(M[2])
        x, z = p[0] - M[0], p[1] - M[1]
        return (c * x + s * z, -s * x + c * z, p[2] - M[2])

    def motion(self, t, l, r, dt):
        v, w = rate(l, r)
        v, w = v * self.kv * dt, w * self.kw * dt
        def f(p):
            x, z = turn(p, icr((l, r)), w)
            return x - v * math.sin(PSI), z - v * math.cos(PSI)
        if self.S:
            self.S = f(self.S) + (self.S[2] + w,)
        self.M = f(self.M) + (self.M[2] + w,)
        self.blind += abs(v)
        self.H.append((t, self.M))
        if len(self.H) > 100:
            del self.H[:50]

    def pose(self, m, t):
        """m: Pi가 보낸 값, t: 찍힌 시각. 받아들였으면 True"""
        h = self.H[0][1] if self.H else self.M
        for a, b in self.H:
            if a > t:
                break
            h = b
        got = self.slot(m, t, h)
        if m.get('edge'):
            a, d = math.radians(m['edge'][0]), m['edge'][1]
            self.edge = (t,) + self.app(self.M, self.inv(h, (d * math.cos(a), d * math.sin(a), a)))
            if self.off is not None:
                self.mat(got)
        return got

    def rel(self, off):
        """본 매트 끝이 칸 중심에서 얼마나 떨어져 있는지: (거리(칸), 각도 차)"""
        _, x, z, a = self.edge
        b = self.S[2] + off - math.pi / 2
        return ((x - self.S[0]) * math.cos(a) + (z - self.S[1]) * math.sin(a)) / SIDE, wrap(a - b)

    def mat(self, got):
        """칸이 잘 보이면 칸과 매트 끝의 관계를 기억하고, 안 보이면 매트 끝으로 옆 위치와 각도를 바로잡음"""
        y, a = self.rel(self.off)
        if abs(a - self.E[1]) > math.radians(25) or abs(y - self.E[0]) > 0.5:
            return
        if got and self.n > 150:
            if abs(y - EDGE[0]) < 0.2 and abs(a) < math.radians(12):
                self.E = [self.E[0] + 0.3 * (y - self.E[0]), self.E[1] + 0.3 * (a - self.E[1])]
        elif not got:
            w = 0.35 * (a - self.E[1])
            x, z = turn(self.S, BODY, w)
            self.S = (x, z, self.S[2] + w)
            b = self.S[2] + self.off - math.pi / 2
            q = 0.5 * (self.rel(self.off)[0] - self.E[0]) * SIDE
            self.S = (self.S[0] + q * math.cos(b), self.S[1] + q * math.sin(b), self.S[2])

    def slot(self, m, t, h):
        if not m.get('seen') or m['n'] < 9:
            return False
        p = self.app(self.M, self.inv(h, (m['x'], m['z'], math.radians(m['th']))))
        th = p[2]
        if self.S:
            th = self.S[2] + wrap(p[2] - self.S[2], math.pi / 2)
            d, a = math.hypot(p[0] - self.S[0], p[1] - self.S[1]), abs(th - self.S[2])
            if self.bad < 6 and (d > 0.5 + 0.35 * self.blind or a > math.radians(22)):
                self.bad += 1               # 갑자기 튄 값은 버림. 6번 이어지면 새 위치로 인정
                return False
            if self.bad >= 6 and a > math.radians(30):
                raise Abort('칸 위치가 갑자기 바뀜')
            g = 0.7 if self.bad < 6 else 1.0
            self.S = tuple(o + g * (q - o) for o, q in zip(self.S, (p[0], p[1], th)))
        else:
            self.S = p
        self.bad, self.n, self.seen_t, self.blind = 0, m['n'], t, 0.0
        if m.get('road') is not None:
            k = int(round(wrap(math.radians(m['road']) - math.radians(m['th']), math.pi) / (math.pi / 2))) % 2
            j = int(round((self.S[2] - self.M[2] + h[2] - math.radians(m['th'])) / (math.pi / 2)))
            self.votes[(k - j) % 2] += 1
        return True

    def axis(self):
        a, b = self.votes
        return None if max(a, b) < 3 or max(a, b) < 3 * min(a, b) else int(b > a)


class SlotPark(object):
    """io: now(), wait(sec)=20ms쯤 쉬고 안전 점검(문제면 Abort), motors(l, r), applied(), pose()=(순번, 값, 찍힌 시각) 또는 None, front()=mm, say()"""
    MAX_T, MAX_REV, MAX_TURN = 80.0, 4.5 * SIDE, math.radians(420)

    def __init__(self, io):
        self.io, self.k, self.last, self.k0 = io, Tracker(), None, None
        self.seq, self.rev, self.fwd, self.tot, self.t0 = None, 0.0, 0.0, 0.0, io.now()
        self.flip, self.got = None, 0
        self.m0, self.moving = 0.0, False

    def mar(self, s, y, f):
        return margin(s, y, f, min(EDGE[0] + WAY['cap'], self.k.E[0]))

    def fix(self, o):
        self.k0, self.flip = o
        self.k.off = math.pi / 2 * o[0] + (math.pi if o[1] else 0)

    # ------------------------------------------------------------ 기본 동작
    def step(self):
        io = self.io
        io.wait(0.02)
        t = io.now()
        l, r = io.applied()
        if self.last is not None:
            dt = min(t - self.last, 0.2)
            self.k.motion(t, l, r, dt)
            v, w = rate(l, r)
            v *= dt * self.k.kv
            self.rev, self.fwd, self.tot = self.rev + max(v, 0), self.fwd + max(-v, 0), self.tot + abs(w * dt)
        self.last = t
        q = io.pose()
        if q and q[0] != self.seq:
            self.seq = q[0]
            if self.k.pose(q[1], q[2] - self.k.lat):
                self.got += 1
        if self.k0 is not None and self.moving:
            m = self.mar(*self.geo())
            if m < min(self.m0, 0) - WAY['stop']:
                raise Abort('차가 매트 밖으로 나가려 함')
        if t - self.t0 > self.MAX_T:
            raise Abort('주차 시간 초과')
        if self.rev > self.MAX_REV:
            raise Abort('후진 거리 한도 초과')
        if self.tot > self.MAX_TURN:
            raise Abort('회전 한도 초과')

    def hold(self, sec):
        self.io.motors(0, 0)
        e = self.io.now() + sec
        while self.io.now() < e:
            self.step()
        self.moving = True
        if self.k0 is not None:
            self.m0 = self.mar(*self.geo())

    def look(self, need=2, sec=0.9):
        """멈춘 뒤 새 화면으로 위치 확인. 봤으면 True"""
        self.hold(0.42)
        g, e = self.got, self.io.now() + sec - 0.42
        while self.got < g + need and self.io.now() < e:
            self.step()
        return self.got >= g + need

    def geo(self, S=None):
        """차 몸체 중심의 칸 기준 위치: (칸 중심까지 남은 거리, 옆으로 벗어난 거리, 방향 차)"""
        S = S or self.k.S
        a = S[2] + math.pi / 2 * self.k0 + (math.pi if self.flip else 0)
        e = (math.cos(a), math.sin(a))
        dx, dz = S[0] - BODY[0], S[1] - BODY[1]
        return dx * e[0] + dz * e[1], dx * e[1] - dz * e[0], wrap(a - (math.pi / 2 - PSI))

    def after(self, S=None, dphi=None):
        """지금 자리에서 돌려 나란히 맞추면 어디에 서게 되는지"""
        S = S or self.k.S
        f = self.geo(S)[2]
        c = icr(CCW if f > 0 else CW)
        return self.geo(turn(S, c, -f) + (S[2] - f,))

    def spin(self, target, tol, blind_ok=False):
        """target(): 남은 회전각(라디안, +면 CCW). 조금씩 돌며 맞춤"""
        for i in range(24):
            d = target()
            if abs(d) < tol:
                return True
            cmd = CCW if d > 0 else CW
            w = abs(rate(*cmd)[1]) * self.k.kw
            sec = max(0.10, min(0.75, (abs(d) * 0.92) / w - 0.05))
            q0 = (self.k.S[2], self.k.M[2], self.k.blind < 0.05 and self.k.n > 100)
            self.io.motors(*cmd)
            e = self.io.now() + sec
            while self.io.now() < e:
                self.step()
            ok = self.look()
            self.learn(q0)
            self.trace('회전')
            if not ok and not blind_ok:
                return False
        return abs(target()) < 2 * tol

    def learn(self, q0):
        k = self.k
        a, b = k.S[2] - q0[0], k.M[2] - q0[1]
        if q0[2] and k.blind < 0.05 and k.n > 100 and abs(b) > 0.12:
            k.kw *= max(0.8, min(1.25, 1 + 0.6 * (a / b - 1)))
            k.kw = max(0.6, min(1.6, k.kw))

    def trace(self, tag):
        if self.k0 is not None:
            s, y, f = self.geo()
            self.io.say('%.1f초 %s: 남은 거리 %.2f칸, 옆 %.2f칸, 각도 %.0f도, 보이는 점 %d%s' % (
                self.io.now() - self.t0, tag, s / SIDE, y / SIDE, math.degrees(f), self.k.n, '' if self.k.blind < .05 else ' (안 보임)'))

    def drive(self, l, r, stop, sec):
        """stop()이 참이 될 때까지 직진. 보이는 동안 실제 속도를 재서 보정"""
        e = self.io.now() + sec
        self.io.motors(l, r)
        ref = None
        while not stop():
            if self.io.now() > e:
                self.io.motors(0, 0)
                return False
            self.step()
        self.io.motors(0, 0)
        return True

    def measure_speed(self, l, r, stop, sec):
        """drive와 같지만 보이는 구간의 이동량으로 속도 보정값을 다시 구함"""
        k, a, dist = self.k, None, [0.0]
        def st():
            if k.seen_t is not None and k.blind < 0.02 and k.n > 60:
                q = (k.S[0], k.S[1], k.seen_t)
                if a_[0] is None:
                    a_[0], a_[1] = q, self.rev + self.fwd
                elif self.rev + self.fwd - a_[1] > 0.55:
                    m, p = math.hypot(q[0] - a_[0][0], q[1] - a_[0][1]), self.rev + self.fwd - a_[1]
                    g = m / p
                    if g < 0.35:
                        raise Abort('모터는 도는데 차가 거의 움직이지 않음')
                    k.kv *= max(0.75, min(1.3, 1 + 0.7 * (g - 1)))
                    a_[0], a_[1] = q, self.rev + self.fwd
            return stop()
        a_ = [None, 0.0]
        return self.drive(l, r, st, sec)

    # ------------------------------------------------------------ 계획
    def orient(self):
        """칸은 네 방향이 똑같이 생겨서, 차가 길 위에 있다는 점과 칸을 지나는 길 방향으로 어느 쪽인지 정함. (k0, flip) 또는 None"""
        if self.k.edge and self.io.now() - self.k.edge[0] < 1.0:
            # 매트 끝이 보이면 확실함: 칸에서 1칸쯤 떨어진 끝은 한쪽뿐 (다른 쪽은 2칸 이상)
            for c in range(4):
                y, a = self.k.rel(math.pi / 2 * c)
                if abs(a - self.k.E[1]) < math.radians(20) and abs(y - EDGE[0]) < 0.3:
                    return c % 2, c >= 2
        old, L = (self.k0, self.flip), []
        for c in range(4):
            self.k0, self.flip = c % 2, c >= 2
            s, y, f = self.geo()
            X, Y, f = -s / SIDE, -y / SIDE, math.degrees(f)
            L.append((min(math.hypot(X - a, Y - b) + abs(wrap(f - g, 360)) / 90.0 for a, b, g in LANE), c))
        self.k0, self.flip = old
        ax = self.k.axis()
        L.sort()
        if ax is not None and L[0][1] % 2 != ax:
            if L[1][1] % 2 != ax or L[1][0] - L[0][0] > 0.6:
                raise Abort('칸을 지나는 길 방향이 지도와 맞지 않음')
            L = L[1:]
        if L[0][0] > 1.6 or L[1][0] - L[0][0] < 0.35:
            return None
        return L[0][1] % 2, L[0][1] >= 2

    def back(self, S, L):
        return S[0] - L * math.sin(PSI), S[1] - L * math.cos(PSI), S[2]

    def swing(self, S, a):
        """제자리 회전 a 뒤의 위치와, 도는 동안 매트까지 가장 짧은 거리"""
        c, m = icr(CCW if a > 0 else CW), 9.0
        for i in range(1, 5):
            q = turn(S, c, -a * i / 4) + (S[2] - a * i / 4,)
            m = min(m, self.mar(*self.geo(q)))
        return q, m

    def plan(self):
        """곧게 후진 L0 -> a만큼 회전 -> 후진 L -> 나란히 회전. 네 모서리가 매트 안에 있는 것만 고름"""
        best, m0, now, t = None, self.mar(*self.geo()), self.k.S, self.io.now()
        lim = min(WAY['keep'], m0 - 0.01 * (WAY is TIGHT))
        front = min(WAY['fwd'], ((self.io.front() or 0) - 300) / 160.0, 1.4 - self.fwd / SIDE)     # 앞으로 나갈 수 있는 거리(칸, 한 칸은 약 160mm)
        for i0 in range(-8, 9):
            L0 = 0.1 * SIDE * i0
            if i0 < 0 and -0.1 * i0 > front:
                continue
            S0 = self.back(now, L0)
            if i0 and self.mar(*self.geo(S0)) < (lim if i0 > 0 else max(lim, 0.08)):
                continue
            for i in range(-24, 25):
                if self.io.now() - t > 0.05:        # 계산이 길어져도 안전 점검은 계속함 (정지 상태)
                    self.step()
                    t = self.io.now()
                a = math.radians(4 * i)
                S, m = self.swing(S0, a) if i else (S0, 9.0)
                if m < lim:
                    continue
                y0, y1 = self.after(S)[1] - AIM * SIDE, self.after(self.back(S, SIDE))[1] - AIM * SIDE
                if abs(y1 - y0) < 0.05 * SIDE:
                    continue
                L = SIDE * y0 / (y0 - y1)
                if not 0 <= L <= 2.5 * SIDE:
                    continue
                P = self.back(S, L)
                s, y, f = self.after(P)
                if not 0.5 * SIDE < s < 1.7 * SIDE:
                    continue
                g = self.geo(P)
                mm = min(m, self.mar(*g), self.swing(P, g[2])[1])
                if mm < lim:
                    continue
                s /= SIDE
                cost = ((L0 if L0 > 0 else -1.5 * L0) + L) / SIDE + 0.6 * abs(a) + 0.6 * abs(g[2]) + 1.0 * max(0, 0.6 - s) + WAY['w'] * max(0, 0.2 - mm)
                if best is None or cost < best[0]:
                    best = (cost, L0, a, L, s)
        return best

    def run(self):
        io, k = self.io, self.k
        if not self.look(3, 1.5):
            self.search()
        # 1) 칸이 충분히 보일 때까지 칸 쪽으로 돌고, 칸과 길의 방향을 정함
        for i in range(14):
            o = self.orient()
            b = math.atan2(k.S[0], k.S[1] + 1.0)
            if o and (k.n >= 150 or abs(b) < 0.08):
                break
            if abs(b) < 0.08:
                raise Abort('칸을 지나는 길 방향을 알 수 없음')
            if o:
                self.k0, self.flip = o
                bad = self.swing(k.S, -math.copysign(0.09, b))[1] < min(0.0, self.mar(*self.geo()))
                self.k0 = self.flip = None
                if bad:
                    break
            io.motors(*(CCW if b < 0 else CW))
            e = io.now() + max(0.12, min(0.22, abs(b) / 0.45))
            while io.now() < e:
                self.step()
            if not self.look() and k.blind > 0.6:
                raise Abort('칸 쪽으로 돌다가 칸을 놓침')
        if o is None:
            raise Abort('칸을 지나는 길 방향을 알 수 없음')
        self.fix(o)
        self.m0 = self.mar(*self.geo())
        self.trace('칸 방향 확인')
        # 2) 나란히 맞추기 (모자라면 다시)
        for n in range(6):
            s, y, f = self.geo()
            tol = WAY['tol'][0 if s > 0.8 * SIDE else 1] * SIDE
            if abs(y - AIM * SIDE) < tol and abs(f) < math.radians(5) and s > 0.2 * SIDE:
                if self.final():
                    return self.result()
                continue
            if abs(self.after()[1] - AIM * SIDE) < tol and self.swing(k.S, f)[1] > (min(0.0, self.m0) if WAY is WIDE else min(WAY['keep'], self.m0 - 0.02)):
                self.align()
                if abs(self.geo()[2]) < math.radians(5) and abs(self.geo()[1] - AIM * SIDE) < tol + 0.05 * SIDE and k.blind > 0.05:
                    if self.final():        # 칸이 화면 아래로 내려가 안 보이면 이어서 계산한 값으로 들어감
                        return self.result()
                continue
            p = self.plan()
            if p is None:
                if abs(y) < 0.17 * SIDE and abs(f) < math.radians(8) and s > 0.2 * SIDE:
                    if self.final():       # 고칠 자리는 없지만 이미 칸 폭 안에 있으므로 그대로 똑바로 들어감
                        return self.result()
                    continue
                self.forward()
                continue
            _, L0, a, L, _ = p
            io.say('%.1f초 계획: 곧게 %.2f칸 후진(-면 전진), %.0f도 돌고 %.2f칸 후진한 뒤 나란히 맞춤' % (io.now() - self.t0, L0 / SIDE, math.degrees(a), L / SIDE))
            if L0:
                r0, f0 = self.rev, self.fwd
                if L0 > 0:
                    self.measure_speed(-30, -30, lambda: self.rev - r0 >= L0 - 0.03, L0 / V_BACK * 1.8 + 1)
                else:
                    self.measure_speed(30, 30, lambda: self.fwd - f0 >= -L0 or self.mar(*self.geo()) < 0.05 or (self.io.front() or 0) < 260, -L0 / V_FWD * 1.8 + 1)
                self.look()
                self.trace('곧게 이동')
                p = self.plan()             # 새로 본 위치로 다시 계산
                if p is None or p[1]:
                    continue
                _, L0, a, L, _ = p
            f1 = self.geo()[2] - a
            self.spin(lambda: self.geo()[2] - f1, math.radians(3), blind_ok=True)
            y0 = self.after()[1] - AIM * SIDE
            if abs(y0) > 0.03 * SIDE and L > 0:
                self.measure_speed(-30, -30, lambda: (self.after()[1] - AIM * SIDE) * y0 <= 0 or self.after()[0] < 0.42 * SIDE, L / V_BACK * 1.8 + 1)
            self.look()
            self.trace('후진 끝')
            self.align()
        raise Abort('여러 번 맞춰도 칸과 나란해지지 않음')

    def align(self):
        self.spin(lambda: self.geo()[2], math.radians(3), blind_ok=True)
        if not self.look(2, 1.2) and self.k.blind > 0.9 * SIDE:
            self.recover()

    def recover(self):
        """오래 못 봤으면 매트 안에서 조금 앞으로 가며 칸을 다시 찾음"""
        for i in range(3):
            if self.mar(*self.geo(self.back(self.k.S, -0.2 * SIDE))) < 0.12:
                break
            f0 = self.fwd
            self.drive(30, 30, lambda: self.fwd - f0 >= 0.2 * SIDE or (self.io.front() or 0) < 260, 1.5)
            if self.look(2, 1.2):
                return
        raise Abort('나란히 돌린 뒤 칸이 보이지 않음')

    def forward(self):
        """고칠 자리가 없을 때만, 매트 안에서 앞으로 빠짐"""
        s, y, f = self.geo()
        if abs(f) > math.radians(6) and self.swing(self.k.S, f)[1] > 0:
            self.align()
        d = 0.0
        while d < 0.8 and self.mar(*self.geo(self.back(self.k.S, -(d + 0.05) * SIDE))) > 0.10:
            d += 0.05
        if d < 0.15 or self.fwd > 1.5 * SIDE:
            raise Abort('매트 안에서 고쳐 설 자리가 없음')
        self.io.say('앞으로 %.2f칸 빠져서 다시 맞춤' % d)
        f0 = self.fwd
        self.measure_speed(30, 30, lambda: self.fwd - f0 >= d * SIDE or self.mar(*self.geo()) < 0.06 or (self.io.front() or 0) < 260, d * SIDE / V_FWD * 1.8 + 1)
        self.look(2, 1.2)

    def search(self):
        """칸 모서리만 보여 위치를 못 구할 때: 후방 화면에서 칸이 보이는 쪽으로 조금씩 돌기"""
        io = self.io
        for i in range(12):
            o = io.slot()
            if o is None:
                raise Abort('칸이 보이지 않아 위치를 구하지 못함')
            if abs(o) < 0.15:
                raise Abort('칸이 가운데 보이는데 위치를 구하지 못함')
            io.motors(*(CCW if o < 0 else CW))
            e = io.now() + 0.18
            while io.now() < e:
                self.step()
            io.motors(0, 0)
            if self.look(2, 0.9):
                io.say('%.1f초 칸 쪽으로 %d번 돌아 위치를 구함' % (io.now() - self.t0, i + 1))
                return
        raise Abort('칸 쪽으로 돌아도 위치를 구하지 못함')

    def final(self):
        """똑바로 후진. 칸이 화면에서 사라진 뒤에는 이번 주행에서 잰 속도로 남은 거리만 이동"""
        gate = [False]
        def st():
            s, y, f = self.geo()
            if self.k.blind < 0.05 and self.k.n > 40:
                self.vis = (s, y, f)
                gate[0] = abs(f) > math.radians(9) or abs(y) > 0.2 * SIDE
            c = max(-1.0, min(1.0, math.degrees(f) / 3 ))
            self.io.motors(*((-30 , -30 + 10 * c) if c > 0 else (-30 - 10 * c, -30)) if abs(c) > .3 else (-30, -30))
            if self.k.blind > 1.5 * SIDE:
                raise Abort('칸이 안 보인 채 너무 멀리 감')
            return s <= 0.03 * SIDE or gate[0] and self.k.blind < 0.05
        s = self.geo()[0]
        ok = self.measure_speed(-30, -30, st, s / V_BACK * 1.9 + 1)
        self.hold(0.5)
        if not ok:
            raise Abort('마지막 후진 시간 초과')
        self.trace('마지막 후진 끝')
        return self.geo()[0] < 0.25 * SIDE

    def result(self):
        s, y, f = [float(v) for v in self.geo()]
        ok = abs(s) < 0.2 * SIDE and abs(y) < 0.2 * SIDE and abs(f) < math.radians(10)
        return ok, dict(남은거리칸=round(s / SIDE, 2), 옆칸=round(y / SIDE, 2), 각도=round(math.degrees(f), 1))
