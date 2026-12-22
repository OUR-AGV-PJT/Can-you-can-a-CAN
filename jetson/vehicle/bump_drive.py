# -*- coding: utf-8 -*-
"""AI 길 주행 + 방지턱 걸림 처리: 2초 이상 못 가면 후진 -> 길 방향 정렬 -> 다시 넘기 (최대 3회 연속)."""
import time
import cv2, numpy as np
from agv13.controller import AUTO, MANUAL


class Stuck(object):
    """1초 전 화면과 거의 같은 상태가 1초 이어지면(합쳐서 2초) 걸린 것으로 봄."""
    def __init__(self, thr=5.0):
        self.thr = thr
        self.reset()

    def reset(self):
        self.h = []
        self.since = None

    def update(self, t, frame, moving):
        if not moving:
            self.reset()
            return False
        g = cv2.cvtColor(cv2.resize(frame, (56, 56)), cv2.COLOR_BGR2GRAY).astype(float)
        self.h.append((t, g))
        old = [x for x in self.h if t - x[0] >= 0.99]
        if not old:
            return False
        self.h = [x for x in self.h if x[0] >= old[-1][0]]
        if float(np.abs(g - old[-1][1]).mean()) < self.thr:
            if self.since is None:
                self.since = t
            return t - self.since >= 0.99
        self.since = None
        return False


class BumpDrive(object):
    def __init__(self, agv, say, quit_event):
        self.agv, self.hw, self.say, self.quit = agv, agv.hw, say, quit_event
        self.F, self.S, self.nx, self.t0 = [], [], 0.0, None
        self.base = dict(agv.pilot.cfg)
        self.why = None

    def el(self):
        return time.time() - self.t0

    def tick(self, tag):
        e = self.el()
        if e >= self.nx:
            f = self.agv.latest_frame()
            self.F.append((e, f.copy()))
            self.S.append((round(e, 1), tag, self.agv.pred, self.hw.applied, self.hw.dist, self.hw.angle))
            self.nx = e + 0.5
        h = self.hw
        if h.dist is not None and h.dist < 40 and h.applied != (0, 0) and self.why is None:
            self.why = '프로그램 정지: 거리 %s' % h.dist
        return self.why is None and not self.quit.is_set() and h.fault is None

    def move(self, l, r, sec, tag):
        """정해진 시간만 움직이고 멈춤. 고장·비상정지면 False."""
        self.hw.set_motors(l, r)
        e = time.time() + sec
        ok = True
        while ok and time.time() < e:
            ok = self.tick(tag)
            time.sleep(0.01)
        self.hw.stop()
        e = time.time() + 0.4
        while ok and time.time() < e:
            ok = self.tick(tag)
            time.sleep(0.01)
        return ok

    def road(self):
        p = self.agv.pred
        return p[0] if p is not None and p[2] >= self.base['confidence'] else None

    def recover(self, n):
        """후진 -> 길 방향 정렬. 성공하면 True."""
        self.agv.set_mode(MANUAL)
        self.hw.stop()
        self.say('%.1f초 걸림 %d회째: 후진' % (self.el(), n), '길 x', self.road(), '거리', self.hw.dist)
        if not self.move(-0.3, -0.3, 3.0, 'BACK'):
            return False
        for _ in range(2):
            if self.road() is None and not self.move(-0.3, -0.3, 0.8, 'BACK'):
                return False
        x0 = self.road()
        for k in range(24):
            x = self.road()
            if x is None:
                break
            if abs(x) < 0.15:
                self.say('%.1f초 정렬 완료 x %.2f -> %.2f, 회전 %d번' % (self.el(), x0, x, k))
                return True
            l, r = (0.4, -0.3) if x > 0 else (-0.3, 0.4)
            if not self.move(l, r, 0.25 if abs(x) > 0.35 else 0.15, 'ALIGN'):
                return False
        self.say('%.1f초 정렬 안 됨' % self.el(), x0, self.road())
        self.why = '길 방향 정렬 실패'
        return False

    def cross(self):
        """최대 50% 출력으로 턱 넘기. 길이 옆으로 가면 바깥 바퀴는 그대로 두고 안쪽 바퀴를 줄임. 'ok', 'stuck', 'stop' 중 하나."""
        self.say('%.1f초 다시 넘기 (최대 50%%)' % self.el())
        stuck, e, lost = Stuck(), time.time() + 6.0, None
        try:
            while time.time() < e:
                if not self.tick('CROSS'):
                    return 'stop'
                x = self.road()
                if x is None:
                    lost = lost or time.time()
                    if time.time() - lost > 0.5:
                        return 'stuck'
                else:
                    lost = None
                    cut = max(-0.25, 0.5 - 1.2 * abs(x))
                    self.hw.set_motors(cut if x < 0 else 0.5, cut if x > 0 else 0.5)
                if stuck.update(time.time(), self.agv.latest_frame(), any(self.hw.applied)):
                    return 'stuck'
                time.sleep(0.03)
            return 'ok'
        finally:
            self.hw.stop()

    def run(self, sec, start_stuck=False):
        agv, hw, stuck = self.agv, self.hw, Stuck()
        agv.set_method('model')
        hw.enabled = True
        self.t0 = time.time()
        clear, fails, last, lost, hit = None, 0, -99.0, None, start_stuck
        if not hit:
            agv.set_mode(AUTO)
        try:
            while self.el() < sec and not self.quit.is_set() and self.why is None:
                self.tick(agv.pilot.state)
                if hw.fault:
                    if not hw.fault.endswith('원인 1'):
                        self.why = hw.fault
                        break
                    stuck.reset()
                    lost = None
                    clear = (clear or time.time()) if (hw.dist or 0) >= 100 else None
                    if clear and time.time() - clear > 1 and hw.estop[0] == 0:
                        self.say('%.1f초 장애물 사라짐, 재개' % self.el(), hw.dist)
                        hw.fault, clear = None, None
                        agv.set_mode(MANUAL)
                        hw.enabled = True
                        agv.set_mode(AUTO)
                    time.sleep(0.01)
                    continue
                if stuck.update(time.time(), agv.latest_frame(), any(hw.applied)):
                    hit = True
                # 턱을 넘은 지 20초 안에 길을 2초 놓치면 이것도 걸린 것으로 봄
                if agv.mode == AUTO and agv.pilot.state == 'LOST' and self.el() - last < 20:
                    lost = lost or time.time()
                    hit = hit or time.time() - lost > 2
                else:
                    lost = None
                if hit:
                    hit, lost = False, None
                    fails = fails + 1 if self.el() - last < 20 else 1
                    if fails > 4:
                        self.why = '4번 다시 해도 못 넘음'
                        break
                    r = self.cross() if self.recover(fails) else 'stop'
                    self.say('%.1f초 넘기 결과 %s' % (self.el(), r), '길 x', self.road(), '각도', hw.angle)
                    stuck.reset()
                    last = self.el()
                    if r == 'stuck':
                        hit = True
                    elif r == 'ok':
                        agv.set_mode(MANUAL)
                        agv.set_mode(AUTO)
                time.sleep(0.03)
        finally:
            hw.enabled = False
            agv.set_mode(MANUAL)
            hw.stop()
        self.say('종료 %.1f초' % self.el(), self.why or '시간 끝', '거리', hw.dist)
