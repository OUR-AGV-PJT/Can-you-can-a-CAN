# -*- coding: utf-8 -*-
"""색만 보고 후진 주차 (실차 시험용, Python 3.6). 모든 색이 같은 방법.
1) 후방 카메라에 목표 색이 보여 정지한 뒤  2) 그 칸 쪽으로 조금씩 돌아 방향을 맞추고  3) 색이 안 보일 때까지 후진하고,
4) 후방 카메라가 못 보는 바닥만큼(EXTRA) 곧게 더 후진하고 정지 (33번 실차에서 칸 중심보다 약 5 cm 앞에 멈춘 것을 보정).
"안 보임" 판단과 완료 처리는 저장소 Navigator가 함. 여기서는 방향 맞추기와 후진 중 작은 조향, 거리 제한만 맡음.
좌표: 후방 카메라 아래 바닥이 원점, x=화면 오른쪽, z=차 뒤쪽, 단위=칸 한 변/2.354. 각도 +는 왼쪽(CCW) 회전."""
import math

SIDE = 2.354
BODY, PSI = (0.10, -1.70), math.radians(-4.0)               # 차 몸체 중심, 몸체 축과 카메라 축의 각도 차
DEAD, V_BACK, W_BACK, K_STEER = 0.0643, 0.72, -0.022, 0.15   # 22번·24번 주행에서 잰 모터 특성
TURN_L, ROT_L, TURN_R, ROT_R = 0.394, (-0.075, -1.90), 0.359, (-0.17, -1.57)
REAR, FRONT, HALF = 0.58, 0.65, 0.70                         # 몸체 중심에서 뒤끝, 앞끝, 옆까지 (칸)
CCW, CW = (-30, 40), (40, -30)
GONE = 0.48                                                  # 색이 화면에서 사라질 때 칸 중심까지 남은 거리 (칸, 카메라 기하)
EXTRA = 0.33                                                 # 색이 사라진 뒤 더 후진할 거리 (칸, 약 5 cm)
D = math.radians


class Abort(Exception):
    pass


def wrap(a, p=2 * math.pi):
    return (a + p / 2) % p - p / 2


def clip(v, c):
    return max(-c, min(c, v))


def turn(p, c, a):
    x, z, s, k = p[0] - c[0], p[1] - c[1], math.sin(a), math.cos(a)
    return c[0] + k * x - s * z, c[1] + s * x + k * z


def rate(l, r):
    """모터 출력(%) -> (후진 속도, 왼쪽 회전 속도)"""
    f = lambda u: math.copysign(max(abs(u) / 100.0 - DEAD, 0), u) if u else 0.0
    a, b = f(l), f(r)
    if not a and not b:
        return 0.0, 0.0
    if l * r < 0:
        return 0.0, (TURN_L if r > 0 else -TURN_R) * (abs(a) + abs(b)) / (0.7 - 2 * DEAD)
    q = abs(a + b) / (0.6 - 2 * DEAD)
    return q * V_BACK * (1 if a + b < 0 else -1.2), -W_BACK * q + K_STEER * (b - a)


def want(m):
    """화면 한 장에서 더 돌아야 할 각도(라디안, +는 왼쪽). 알 수 없으면 None.
    멀 때는 칸 가운데 쪽으로 향하고, 가까울수록 칸 변의 기울기에 맞춰 나란히 섬"""
    if not m.get('blob'):
        return None
    left, right = m['cut']
    c, known = m['blob'], not (left and right)              # 양쪽이 다 잘렸으면 보이는 부분의 가운데는 뜻이 없음
    if not m.get('seen'):
        if not known:
            return None
        bias = D(6) * (int(left) - int(right))              # 한쪽만 잘렸으면 실제 가운데는 잘린 쪽으로 더 있음
        return clip(-wrap(math.atan2(c[0] - BODY[0], c[1] - BODY[1]) - PSI) + bias, D(30))
    tau = wrap(D(m['th']) + PSI, math.pi / 2)
    if m['fix'] or m['free'] is not None and abs(wrap(D(m['free']) - math.pi / 2, math.pi)) < D(30):
        c, known = (m['x'], m['z']), True
    if not known:
        return tau
    dx, dz = c[0] - BODY[0], c[1] - BODY[1]
    b, r = wrap(math.atan2(dx, dz) - PSI + tau), math.hypot(dx, dz)
    room = r / SIDE - GONE                    # 색이 사라질 때까지 후진할 거리(칸). 짧으면 옆 위치보다 나란함이 먼저
    return tau - clip(clip(1.3 * b, abs(b) + D(4)), D(5) + D(75) * max(0.0, min(1.0, (room - 0.45) / 0.5)))


def margin(m, a=0.0):
    """보이는 매트 끝선까지 차 모서리의 가장 짧은 거리(칸). a만큼 돌린 뒤의 값. 끝선이 안 보이면 None"""
    if not m or not m.get('edge'):
        return None
    t, d = D(m['edge'][0]), m['edge'][1]
    u, v, o = (math.sin(PSI), math.cos(PSI)), (math.cos(PSI), -math.sin(PSI)), 9.0
    for i in (REAR, -FRONT):
        for j in (HALF, -HALF):
            p = (BODY[0] + SIDE * (i * u[0] + j * v[0]), BODY[1] + SIDE * (i * u[1] + j * v[1]))
            p = turn(p, ROT_L if a > 0 else ROT_R, a) if a else p
            o = min(o, (d - p[0] * math.cos(t) - p[1] * math.sin(t)) / SIDE)
    return o


class ColorPark(object):
    """io: now(), wait(sec)=쉬고 안전 점검(문제면 Abort), motors(l, r), applied(), pose()=(순번, 값, 찍힌 시각), say(),
    reversing(True/False)=후진 단계 시작/방향 맞추기로 돌아감, gone()=색이 사라졌는지, finish()=추가 후진까지 끝났다고 알림"""
    LAT = 0.20                                              # 카메라 전송 지연
    MAX_REV, MAX_NET, MAX_TURN = 2.5 * SIDE, D(50), D(130)

    def __init__(self, io):
        self.io, self.seq, self.m, self.new = io, None, None, False
        self.rev = self.fwd = self.net = self.tot = 0.0
        self.last, self.off, self.lost, self.tilt, self.m0 = None, 0, io.now(), None, None

    def step(self):
        io = self.io
        io.wait(0.02)
        t, (v, w) = io.now(), rate(*io.applied())
        dt = min(t - self.last, 0.2) if self.last is not None else 0.0
        self.last = t
        self.rev, self.net, self.tot = self.rev + max(v, 0) * dt, self.net + w * dt, self.tot + abs(w) * dt
        q = io.pose()
        self.new = bool(q) and q[0] != self.seq
        if self.new:
            self.seq, self.m = q[0], q[1]
            if self.m.get('blob'):
                self.lost = t
            g = margin(self.m)
            if g is not None:
                self.m0 = g if self.m0 is None else self.m0
                self.off = self.off + 1 if g < min(self.m0, 0) - 0.06 else 0
                if self.off >= 3:
                    raise Abort('차가 매트 밖으로 나가려 함')
        if self.rev > self.MAX_REV:
            raise Abort('후진 거리 한도 초과')
        if self.tot > self.MAX_TURN:
            raise Abort('회전 한도 초과')

    def look(self):
        """멈춘 뒤 찍힌 새 화면 3장으로 돌 각도를 구함 (가운데 값). 색은 보이지만 방향을 알 수 없으면 0"""
        io, L = self.io, []
        io.motors(0, 0)
        t0 = io.now()
        while len(L) < 3:
            self.step()
            if self.new and io.pose()[2] - self.LAT > t0 + 0.15 and self.m.get('blob'):
                L.append(want(self.m))
            if io.now() - max(t0, self.lost) > 1.5 or io.now() - t0 > 4:
                raise Abort('방향을 맞추는 동안 칸 색이 보이지 않음')
        L = sorted(a for a in L if a is not None)
        return L[len(L) // 2] if len(L) >= 2 else 0.0

    def aim(self):
        a = None
        for i in range(10):
            p, a = a, self.look()
            self.io.say('방향 맞추기: %.0f도 더 돌아야 함 (지금까지 %.0f도)' % (math.degrees(a), math.degrees(self.net)),
                        {k: self.m.get(k) for k in ('x', 'z', 'th', 'fix', 'free', 'cut', 'blob', 'edge')})
            if abs(a) < D(3.5) or p is not None and a * p < 0 and abs(a) < D(6):
                return
            a = clip(a, D(20))
            if abs(self.net + a) > self.MAX_NET:
                self.io.say('회전 한도에 닿아 이 방향으로 후진')
                return
            g0, g1 = margin(self.m), margin(self.m, a)
            if g1 is not None and g1 < min(0.0, g0 - 0.02):
                self.io.say('더 돌면 매트 밖이라 이 방향으로 후진')
                return
            cmd = CCW if a > 0 else CW
            self.io.motors(*cmd)
            e = self.io.now() + max(0.10, min(0.6, abs(a) * 0.92 / abs(rate(*cmd)[1]) - 0.05))
            while self.io.now() < e:
                self.step()
        self.io.motors(0, 0)

    def extra(self):
        """색이 사라진 뒤 EXTRA만큼 곧게 더 후진하고 정지"""
        r0, e = self.rev, self.io.now() + 4.0
        self.io.say('색이 사라짐. %.2f칸 더 후진' % EXTRA)
        self.io.motors(-30, -30)
        while self.rev - r0 < EXTRA * SIDE:
            self.step()
            if self.io.now() > e:
                raise Abort('추가 후진 시간 초과')
        self.io.motors(0, 0)
        self.io.finish()

    def run(self):
        again = 0
        while True:
            self.io.reversing(False)
            self.aim()
            self.io.reversing(True)
            self.io.say('색이 안 보일 때까지 후진')
            bad, c = 0, 0.0
            self.io.motors(-30, -30)
            while not self.io.gone():
                self.step()
                if self.new and self.m.get('blob'):
                    a = want(self.m)
                    if self.m.get('seen'):
                        self.tilt = math.degrees(wrap(D(self.m['th']) + PSI, math.pi / 2))
                    c = 0.0 if a is None or abs(a) < D(1) else clip(a / D(4), 1.0)
                    bad = bad + 1 if a is not None and abs(a) > D(10) else 0
                if self.io.gone():
                    break
                self.io.motors(-30 + round(min(c, 0) * -14), -30 + round(max(c, 0) * 14))
                if bad >= 4 and again < 2:
                    break
            if self.io.gone():
                self.extra()
                return True, dict(후진칸=round(self.rev / SIDE, 2), 회전=round(math.degrees(self.net)), 마지막기울기=self.tilt and round(self.tilt, 1))
            self.io.motors(0, 0)
            again += 1
