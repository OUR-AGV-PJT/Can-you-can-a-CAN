"""새 후방 사진의 칸 마스크 작업. 칸의 색 있는 부분만 칠하고 길·매트·카펫·가구는 배경, 흐린 경계는 255.
 1) python label.py get            Pi의 녹화 폴더를 data/raw/<이름>/ 으로 복사
 2) python label.py draft [이름..]  비슷한 이웃 사진을 건너뛰고 초안과 시트(data/sheets/draft_<이름>_*.jpg)를 만듦
 3) fixes.json 에 사진별 수정을 적음 (시트의 번호 기준):
    {"lap1": {"colors": [[0, 20, ["red"]], [21, 40, []]],      구간마다 있을 수 있는 색 (안 적은 사진은 저장하지 않음)
              "drop": [3, 7], "top": [[0, 40, 150]], "split": [[166, 177, 260]], "box": [[0, 15, "ign", 0, 60, 90, 150]],            버릴 사진 / 이 줄보다 위는 배경
              "poly": [[12, "ign", [[0,0],[50,0],[50,60]]], [13, "purple", [...]], [14, "bg", [...]]]}}   640x480 좌표
 4) python label.py apply [이름..]  images/ masks/ labels.csv 저장, 확인 시트(final_<이름>_*.jpg) 만듦. 모든 시트를 눈으로 확인할 것"""
import csv, glob, json, os, subprocess, sys
import cv2, numpy as np
import prefill as P
from slots_poly import S as SLOT
H = os.path.dirname(os.path.abspath(__file__)) + '/'
R = H + 'data/'
PI = 'pi@' + os.environ.get('SAYPARK_PI_HOST', 'raspberrypi.local')
FIX = H + 'fixes.json'
T = np.array([[0, 0, 0], [0, 0, 255], [0, 128, 255], [0, 255, 255], [0, 255, 0], [255, 80, 0], [255, 0, 200]] + [[255, 255, 255]] * 249, np.uint8)
N, COL = 24, 3


def balance(img):       # rear_node.py와 같음. 초안을 만들 때만 씀 (저장하는 사진은 카메라 그대로)
    h = cv2.cvtColor(img, cv2.COLOR_BGR2HSV); m = (h[..., 1] < 70) & (h[..., 2] > 90) & (h[..., 2] < 245); m[:150] = False
    if m.sum() < 3000: return img
    g = np.median(img[m], 0); return np.clip(img * (g.mean() / np.maximum(g, 1)), 0, 255).astype(np.uint8)


def pick(d):
    """이미 고른 모든 사진과 충분히 다른 것만. 칸이 있는 사진은 작은 움직임도 남김"""
    K, S = [], []
    for p in sorted(glob.glob(R + 'raw/%s/*.jpg' % d)):
        f = cv2.imread(p)
        if f is None: continue
        s = cv2.GaussianBlur(cv2.resize(f, (80, 60), interpolation=cv2.INTER_AREA), (5, 5), 0).astype(np.float32)
        if S and min(np.abs(s - q).mean() for q in S) < 5.0: continue
        S.append(s); K.append(p)
    return K


def sheet(I, name):
    for q in glob.glob(R + 'sheets/%s_*.jpg' % name): os.remove(q)
    for a in range(0, len(I), N):
        k = I[a:a + N]; k += [I[0] * 0] * (-len(k) % COL)
        cv2.imwrite(R + 'sheets/%s_%d.jpg' % (name, a // N), np.vstack([np.hstack(k[i:i + COL]) for i in range(0, len(k), COL)]))


def view(i, f, m):
    e = cv2.dilate((m > 0).astype(np.uint8), np.ones((5, 5))) - (m > 0); a = f.copy(); a[e > 0] = (0, 0, 255)
    u = cv2.resize(np.hstack([a, np.where((m > 0)[..., None], T[m], f // 3)]), (640, 240), interpolation=cv2.INTER_AREA)
    cv2.putText(u, str(i), (3, 20), 0, .7, (0, 0, 255), 2); return u


def names():
    return sys.argv[2:] or sorted(os.path.basename(p) for p in glob.glob(R + 'raw/*') if os.path.isdir(p))


def main():
    c = sys.argv[1]
    for d in ('images', 'masks', 'raw', 'sheets'): os.makedirs(R + d, exist_ok=True)
    if c == 'get':
        for d in subprocess.check_output(['ssh', PI, 'cd ~/saypark_test/rec && ls -d */'], text=True).split():
            d = d.strip('/'); n = d.split('_', 2)[2] if d.count('_') > 1 else d
            if os.path.exists(R + 'raw/' + n): print(n, '이미 있음 (건너뜀)', d); continue
            subprocess.check_call(['scp', '-q', '-r', PI + ':saypark_test/rec/' + d, R + 'raw/' + n]); print(n, len(os.listdir(R + 'raw/' + n)), '장')
    elif c == 'draft':
        for d in names():
            K = pick(d); json.dump([os.path.basename(p) for p in K], open(R + 'raw/%s.json' % d, 'w'))
            I = []
            for i, p in enumerate(K): f = cv2.imread(p); I.append(view(i, f, P.mask(balance(f), P.C, top=100)))
            if I: sheet(I, 'draft_' + d)
            print(d, '전체', len(glob.glob(R + 'raw/%s/*.jpg' % d)), '고른 것', len(K))
    elif c == 'apply':
        F = json.load(open(FIX, encoding='utf-8')); D = names(); L = R + 'labels.csv'; hd = ['file', 'set', 'source', 'n'] + [x + '_px' for x in P.C] + ['ignore_px']
        rows = [r for r in csv.DictReader(open(L, encoding='utf-8-sig')) if r['set'] not in D] if os.path.exists(L) else []
        for d in D:
            if d not in F: print(d, '수정 내용이 없어 저장하지 않음'); continue
            x, I = F[d], []
            for q in glob.glob(R + 'images/%s_*.jpg' % d) + glob.glob(R + 'masks/%s_*.png' % d): os.remove(q)
            for i, s in enumerate(json.load(open(R + 'raw/%s.json' % d))):
                cs = [k for a, b, k in x['colors'] if a <= i <= b]
                if not cs or i in x.get('drop', []): continue
                f = cv2.imread(R + 'raw/%s/%s' % (d, s)); top = max([60] + [t for a, b, t in x.get('top', []) if a <= i <= b])
                m = P.mask(balance(f), cs[0], top=top, split=([y for a, b, y in x.get('split', []) if a <= i <= b] or [None])[0], loose=any(a <= i <= b for a, b in x.get('loose', [])))
                if any(a <= i <= b for a, b in x.get('pale', [])):      # 분홍빛 화면: 색 보정이 초록을 회색으로 바꾸므로 원본의 초록-빨강 차이로 칠함
                    q = cv2.GaussianBlur(f, (5, 5), 0).astype(np.float32); z = ((q[..., 1] - q[..., 2] > 12) & (q.max(2) > 60)).astype(np.uint8); z[:110] = 0
                    z = cv2.morphologyEx(z, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)); k5 = np.ones((5, 5), np.uint8); m[:] = z * 4; m[cv2.dilate(z, k5) != cv2.erode(z, k5, borderValue=1)] = 255
                for a, b, k, x0, y0, x1, y1 in x.get('box', []):
                    if a <= i <= b and k == 'hole': z = m[y0:y1, x0:x1]; z[z == 0] = 255        # 아직 안 칠한 곳만 무시
                    elif a <= i <= b: m[y0:y1, x0:x1] = 255 if k == 'ign' else 0 if k == 'bg' else P.C.index(k) + 1
                for j, k, q in x.get('poly', []):
                    if j == i: cv2.fillPoly(m, [np.array(q, np.int32)], 255 if k == 'ign' else 0 if k == 'bg' else P.C.index(k) + 1)
                if (d, i) in SLOT:            # 손으로 그린 보라 칸: 보라를 모두 지우고 칸-길을 다시 칠함. 경계 9픽셀은 무시
                    p, q = [np.array(v, np.int32) for v in SLOT[d, i]]; z = np.zeros_like(m); cv2.fillPoly(z, [p], 1); cv2.fillPoly(z, [q], 0)
                    a = np.zeros_like(m); cv2.fillPoly(a, [p], 1); cv2.fillPoly(a, [q], 1); a = cv2.dilate(a, np.ones((25, 25), np.uint8))
                    m[m == 6] = 0; m[(a > 0) & (m == 255)] = 0; m[z > 0] = 6; k9 = np.ones((9, 9), np.uint8); m[cv2.dilate(z, k9) != cv2.erode(z, k9, borderValue=1)] = 255
                n = '%s_%s' % (d, s[:-4].replace('.', '_')); open(R + 'images/%s.jpg' % n, 'wb').write(open(R + 'raw/%s/%s' % (d, s), 'rb').read()); cv2.imwrite(R + 'masks/%s.png' % n, m)
                rows.append(dict(zip(hd, [n + '.jpg', d, s, i] + [int((m == v).sum()) for v in (1, 2, 3, 4, 5, 6, 255)]))); I.append(view(i, f, m))
            if I: sheet(I, 'final_' + d)
            print(d, '저장', len(I), {k: sum(int(r[k + '_px']) > 1500 for r in rows if r['set'] == d) for k in P.C}, '칸 없음', sum(all(int(r[k + '_px']) == 0 for k in P.C) for r in rows if r['set'] == d))
        w = csv.DictWriter(open(L, 'w', newline='', encoding='utf-8-sig'), hd); w.writeheader(); w.writerows(rows)


if __name__ == '__main__':
    main()
