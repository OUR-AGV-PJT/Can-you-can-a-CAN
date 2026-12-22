# -*- coding: utf-8 -*-
"""길 추적(trace) 단위 테스트. 실행: python3 tests/test_segment.py"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agv13.segment import trace

R = []


def check(name, ok, detail=''):
    R.append(ok); print('[{}] {} {}'.format('PASS' if ok else 'FAIL', name, detail))


def road(fn, rows=range(20, 56), w=4):
    p = np.zeros((56, 56), np.float32)
    for y in rows:
        c = int(fn(y)); p[y, max(0, c - w):c + w] = 0.95
    return p


z = np.zeros((56, 56), np.float32)
check('길 없음 -> 확신도 0', trace(z)[2] == 0)
x = trace(road(lambda y: 28)); check('가운데 직선', abs(x[0]) < 0.05 and x[2] > 0.9, str(x))
x = trace(road(lambda y: 28 + (55 - y))); check('오른쪽 커브 -> x 양수', x[0] > 0.4 and x[2] > 0.75, str(x))
x = trace(road(lambda y: 28 - (55 - y))); check('왼쪽 커브 -> x 음수', x[0] < -0.4 and x[2] > 0.75, str(x))
p = road(lambda y: 28); p[44:48] = 0; x = trace(p); check('반사광 4줄 끊김은 이어감', x[2] >= 0.75, str(x))
p = road(lambda y: 28); p[39:50] = 0; check('길게 끊기면 정지', trace(p)[2] < 0.75)
check('멀리만 보이는 길은 정지', trace(road(lambda y: 28, range(10, 40)))[2] == 0)
p = np.maximum(road(lambda y: 26), road(lambda y: 48)); x = trace(p)
check('길이 둘이면 정면 쪽', abs(x[0]) < 0.15, str(x))
print('결과: {}/{}'.format(sum(R), len(R))); sys.exit(0 if all(R) else 1)
