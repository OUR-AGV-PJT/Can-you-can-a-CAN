"""후방 카메라 칸 색 분할 학습 (사진과 마스크는 data 폴더). python train.py 이름 --val 세트,.. --test lap3  출력: 이름.pt, 이름.onnx, 이름.txt"""
import sys, glob, os, random, time, cv2, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
H = os.path.dirname(os.path.abspath(__file__)) + '/'
R = H + 'data/'
C = ['bg', 'red', 'orange', 'yellow', 'green', 'blue', 'purple']
W0, H0 = 320, 240


def block(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


class Net(nn.Module):
    """입력 320x240 -> 출력 160x120, 7개 분류"""
    def __init__(s, c=(16, 32, 64, 96, 96)):
        super().__init__()
        s.a, s.b, s.c, s.d, s.e = block(3, c[0], 2), block(c[0], c[1], 2), block(c[1], c[2], 2), block(c[2], c[3], 2), block(c[3], c[4], (2, 2))
        s.u4, s.u3, s.u2, s.u1 = block(c[4] + c[3], 64), block(64 + c[2], 48), block(48 + c[1], 32), block(32 + c[0], 24)
        s.o = nn.Conv2d(24, 7, 1)

    def forward(s, x):
        a = s.a(x); b = s.b(a); c = s.c(b); d = s.d(c); e = s.e(d)
        up = lambda t, r: F.interpolate(t, size=r.shape[2:], mode='nearest')
        t = s.u4(torch.cat([up(e, d), d], 1)); t = s.u3(torch.cat([up(t, c), c], 1))
        t = s.u2(torch.cat([up(t, b), b], 1)); t = s.u1(torch.cat([up(t, a), a], 1))
        return s.o(t)


def load(d):
    o = []
    for p in sorted(glob.glob(d + 'images/*.jpg')):
        m = cv2.imread(d + 'masks/' + os.path.basename(p)[:-3] + 'png', 0)
        o.append((os.path.basename(p), cv2.resize(cv2.imread(p), (W0, H0), interpolation=cv2.INTER_AREA), m))
    return o


def aug(x, y, bgs, r=random):
    """x: 320x240 BGR, y: 640x480 마스크"""
    y = cv2.resize(y, (W0, H0), interpolation=cv2.INTER_NEAREST)
    if r.random() < .5:
        x, y = x[:, ::-1], y[:, ::-1]
    if r.random() < .75:                 # 원근·크기·회전 변화. 밖은 무시
        s = np.float32([[0, 0], [W0, 0], [W0, H0], [0, H0]]); k = r.uniform(.45, 1.25)
        c = np.float32([W0 / 2, H0 / 2]); a = np.radians(r.uniform(-25, 25)); M = np.float32([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        d = (s - c) @ M.T * k + c + np.float32([r.uniform(-90, 90), r.uniform(-60, 80)]); w = r.uniform(0, .35)
        d[0, 0] += w * W0 * k; d[1, 0] -= w * W0 * k; d += np.random.uniform(-15, 15, (4, 2)).astype(np.float32)
        P = cv2.getPerspectiveTransform(s, d)
        x = cv2.warpPerspective(x, P, (W0, H0), borderValue=(0, 0, 0)); ins = cv2.warpPerspective(np.full((H0, W0), 255, np.uint8), P, (W0, H0), flags=cv2.INTER_NEAREST)
        y = cv2.warpPerspective(y, P, (W0, H0), flags=cv2.INTER_NEAREST, borderValue=255)
        if bgs and r.random() < .8:       # 빈 곳은 칸 없는 사진으로 채움
            b = bgs[r.randrange(len(bgs))]; x = np.where(ins[..., None] > 0, x, b); y = np.where(ins > 0, y, 0).astype(np.uint8)
    f = x.astype(np.float32)
    f *= np.float32([r.uniform(.8, 1.22) for _ in range(3)])          # 화이트밸런스
    f = 255 * np.clip(f / 255, 0, 1) ** r.uniform(.65, 1.5) * r.uniform(.6, 1.25)
    if r.random() < .5:                  # 채도
        g = f.mean(2, keepdims=True); f = g + (f - g) * r.uniform(.5, 1.4)
    if r.random() < .3:                  # 반사광·그림자
        cx, cy, sz = r.uniform(0, W0), r.uniform(0, H0), r.uniform(20, 90); yy, xx = np.mgrid[:H0, :W0]
        f += r.choice([90, -60]) * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sz * sz))[..., None]
    if r.random() < .3:
        f = cv2.GaussianBlur(f, (0, 0), r.uniform(.5, 2))
    if r.random() < .4:
        f += np.random.normal(0, r.uniform(2, 9), f.shape)
    return np.clip(f, 0, 255).astype(np.float32), y[1::2, 1::2]


def tens(x):
    return torch.from_numpy(np.ascontiguousarray(x).astype(np.float32).transpose(2, 0, 1) / 255 - .5)


def cm(net, S, dev):
    M = np.zeros((7, 7), np.int64); per = []
    net.eval()
    with torch.no_grad():
        for n, x, y in S:
            o = F.interpolate(net(tens(x)[None].to(dev)), size=(480, 640), mode='bilinear', align_corners=False)[0].argmax(0).cpu().numpy()
            k = y < 255; m = np.bincount(y[k].astype(int) * 7 + o[k], minlength=49).reshape(7, 7); M += m; per.append((n, m, o))
    return M, per


def report(M, per, out=print):
    for c in range(1, 7):
        iou = M[c, c] / max(M[c].sum() + M[:, c].sum() - M[c, c], 1)
        big = [m for _, m, _ in per if m[c].sum() > 1500]; miss = sum(m[c, c] < .5 * m[c].sum() for m in big)
        non = [m for _, m, _ in per if m[c].sum() == 0]; fp = sum(m[:, c].sum() > 1000 for m in non)
        out('%-7s IoU %.3f  재현 %.3f 정밀 %.3f | 칸 있는 사진 %d 중 놓침 %d | 칸 없는 사진 %d 중 오검출 %d | 잘못 본 색 %s' % (C[c], iou if M[c].sum() else float('nan'), M[c, c] / max(M[c].sum(), 1), M[c, c] / max(M[:, c].sum(), 1), len(big), miss, len(non), fp,
            {C[j]: round(float(M[c, j] / max(M[c].sum(), 1)), 2) for j in range(7) if j != c and M[c, j] > .05 * M[c].sum()}))


if __name__ == '__main__':
    name = sys.argv[1]; opt_ = lambda k, d: (sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d).split(',')
    VS, TS = opt_('--val', 'lap2'), opt_('--test', 'lap3')
    random.seed(1); np.random.seed(1); torch.manual_seed(1); dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    log = open(H + name + '.txt', 'w', encoding='utf-8')
    def say(*a):
        s = ' '.join(map(str, a)); print(s, flush=True); log.write(s + '\n'); log.flush()
    A = load(R); st = lambda s: s[0].rsplit('_', 2)[0]
    import csv
    NO = {r['file']: int(r['n']) for r in csv.DictReader(open(R + 'labels.csv', encoding='utf-8-sig'))}
    def inn(s, Q):                       # 'lap1' 또는 'lap1:16-64' (시트 번호 구간 = 칸을 한 번 지나가는 장면)
        for q in Q:
            d, _, g = q.partition(':'); a, b = map(int, g.split('-')) if g else (0, 10 ** 9)
            if st(s) == d and a <= NO[s[0]] <= b: return True
        return False
    va, te = [s for s in A if inn(s, VS)], [s for s in A if inn(s, TS)]; tr = [s for s in A if not inn(s, VS + TS)]
    cnt = lambda S: {C[c]: sum((y == c).sum() > 1500 for _, _, y in S) for c in range(1, 7)}
    say('학습', len(tr), cnt(tr), '검증', len(va), cnt(va), '시험', len(te), cnt(te))
    bgs = [x for _, x, y in tr if not ((y > 0) & (y < 255)).any()]
    n = cnt(tr); w = np.array([max([1.0] + [40 / max(n[C[c]], 1) for c in range(1, 7) if (y == c).sum() > 1500]) if ((y > 0) & (y < 255)).any() else .6 for _, _, y in tr]); w /= w.sum()
    net = Net().to(dev); say('매개변수 %.2fM' % (sum(p.numel() for p in net.parameters()) / 1e6))
    N, B = int(os.environ.get('N', 3000)), 16; opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-3); sch = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, N)
    from concurrent.futures import ThreadPoolExecutor
    cv2.setNumThreads(1); ex = ThreadPoolExecutor(12)
    def batch():
        q = [aug(tr[i][1], tr[i][2], bgs) for i in np.random.choice(len(tr), B, p=w)]
        return torch.stack([tens(x) for x, _ in q]), torch.from_numpy(np.stack([y for _, y in q]).astype(np.int64))
    fut = [ex.submit(batch) for _ in range(24)]; t = time.time()
    for i in range(N):
        x, y = fut.pop(0).result(); fut.append(ex.submit(batch)); net.train(); x, y = x.to(dev), y.to(dev)
        o = net(x); ce = F.cross_entropy(o, y, ignore_index=255); k = (y < 255)[:, None]; p = o.softmax(1) * k; g = F.one_hot(y.clamp(max=6), 7).permute(0, 3, 1, 2) * k
        a = (p * g).sum((0, 2, 3)); d = 1 - (2 * a + 50) / (p.sum((0, 2, 3)) + g.sum((0, 2, 3)) + 50); l = ce + .5 * d[1:].mean()
        opt.zero_grad(); l.backward(); opt.step(); sch.step()
        if (i + 1) % 500 == 0 and va:
            M, _ = cm(net, va, dev); q = [M[c, c] / max(M[c].sum() + M[:, c].sum() - M[c, c], 1) for c in range(1, 7)]; say(i + 1, '%.0f초 손실 %.3f 검증 IoU' % (time.time() - t, l.item()), np.round(q, 3).tolist())
    net.eval(); torch.save(net.state_dict(), H + name + '.pt'); net.cpu()
    torch.onnx.export(net, torch.zeros(1, 3, H0, W0), H + name + '.onnx', opset_version=12, input_names=['x'], output_names=['y'], dynamo=False); net.to(dev)
    if va: say('--- 검증 (학습에 안 쓴 장면)'); report(*cm(net, va, dev), out=say)
    say('--- 시험 (따로 남긴 한 바퀴)'); M, per = cm(net, te, dev); report(M, per, out=say)
    T = np.array([[0, 0, 0], [0, 0, 255], [0, 128, 255], [0, 255, 255], [0, 255, 0], [255, 80, 0], [255, 0, 200]], np.uint8); I = []
    for (n_, x, y), (_, m, o) in list(zip(te, per))[::3]:
        I.append(cv2.resize(np.hstack([x, np.where(cv2.resize(o.astype(np.uint8), (W0, H0), interpolation=0)[..., None] > 0, T[cv2.resize(o.astype(np.uint8), (W0, H0), interpolation=0)], x // 3)]), (400, 150)))
    while len(I) % 4: I.append(I[0] * 0)
    cv2.imwrite(H + name + '_test.jpg', np.vstack([np.hstack(I[i:i + 4]) for i in range(0, len(I), 4)]))
