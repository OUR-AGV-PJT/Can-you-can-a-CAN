"""후방 카메라 사진 녹화 (학습 자료용). 카메라 서버 영상을 초당 약 4장, rear_node.py와 같은 방향(180도 회전)으로 저장.
색 보정은 하지 않음(카메라가 준 그대로). 용량·시간 한도에 닿으면 스스로 멈춤."""
import os, shutil, signal, sys, time, urllib.request
import cv2, numpy as np

ROOT = os.path.expanduser('~/saypark_test/rec')
PERIOD, MAX_TOTAL, MIN_FREE, MAX_SEC = 0.24, 2e9, 5e9, 1800
cv2.setNumThreads(1)
os.nice(10)
run = [True]
signal.signal(signal.SIGTERM, lambda *a: run.__setitem__(0, False))
out = os.path.join(ROOT, sys.argv[1])
os.makedirs(out)
total = sum(os.path.getsize(os.path.join(d, f)) for d, _, q in os.walk(ROOT) for f in q)
n, last, t0 = 0, 0.0, time.time()
print('시작', out, '기존 %.0f MB' % (total / 1e6), flush=True)
while run[0]:
    try:
        s, buf = urllib.request.urlopen('http://127.0.0.1:8080/stream.mjpg', timeout=2), b''
        while run[0]:
            buf += s.read(4096)
            e = buf.rfind(b'\xff\xd9')
            a = buf.rfind(b'\xff\xd8', 0, e) if e > 0 else -1
            if a < 0:
                continue
            jpg, buf, now = buf[a:e + 2], buf[e + 2:], time.time()
            if now - last < PERIOD:
                continue
            f = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1)
            if f is None:
                continue
            last = now
            b = cv2.imencode('.jpg', cv2.rotate(f, cv2.ROTATE_180), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
            p = os.path.join(out, '%.3f.jpg' % now)
            with open(p + '.tmp', 'wb') as h:       # 전원이 갑자기 꺼져도 깨진 사진이 남지 않게 함
                h.write(b); h.flush(); os.fsync(h.fileno())
            os.rename(p + '.tmp', p)
            n, total = n + 1, total + len(b)
            if n % 20 == 0:
                print('%d장 %.0f초 전체 %.0f MB' % (n, now - t0, total / 1e6), flush=True)
            why = '용량 한도' if total > MAX_TOTAL else '빈 공간 부족' if shutil.disk_usage(ROOT).free < MIN_FREE else '30분 한도' if now - t0 > MAX_SEC else None
            if why:
                print('자동으로 멈춤:', why, flush=True); run[0] = False
    except Exception as x:
        print('영상 끊김 %r' % x, flush=True)
        time.sleep(1)
print('끝 %d장 %.0f초' % (n, time.time() - t0), flush=True)
