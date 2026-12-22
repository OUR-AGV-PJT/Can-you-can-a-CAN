# -*- coding: utf-8 -*-
"""주행 화면: 최신 카메라 영상(live.jpg)과 상태(live.json)를 초당 약 8번 파일로 저장."""
import json, os, threading, time
import cv2
D = '/workspace/stm32_flash/'


def put(name, data):
    with open(D + name + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(D + name + '.tmp', D + name)


class Live(object):
    def __init__(self, agv):
        self.agv, self.on, self.tag, self.note = agv, True, None, ''
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()

    def _loop(self):
        while self.on:
            t = time.time()
            try:
                a, h = self.agv, self.agv.hw
                f = a.latest_frame()
                if f is not None:
                    f, p = cv2.resize(f, (480, 480)), a.pred
                    ok = p is not None and p[2] >= 0.75
                    if ok:
                        c = (int((p[0] + 1) * 240), int(p[1] * 480))
                        cv2.line(f, (240, 479), c, (0, 255, 0), 3)
                        cv2.circle(f, c, 10, (0, 0, 255), -1)
                    put('live.jpg', cv2.imencode('.jpg', f, [1, 75])[1].tobytes())
                    put('live.json', json.dumps({'t': t, 'state': self.tag or a.pilot.state, 'mode': 'AUTO' if (self.tag or '')[-1:] in ('중', '료') else a.mode, 'x': round(p[0], 2) if ok else None,
                        'm': h.applied, 'd': h.dist, 'a': h.angle, 'e': h.estop, 'f': h.fault, 'note': self.note}).encode())
            except Exception as x:
                self.note = repr(x)
            time.sleep(max(0.02, 0.12 - (time.time() - t)))

    def stop(self):
        self.on = False
        self.t.join(1)
