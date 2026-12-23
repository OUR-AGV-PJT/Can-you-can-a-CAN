# -*- coding: utf-8 -*-
"""저녁 조명용 길 모델 재학습 (PC). 처음 학습 방법에 가까운 쪽 뿌연 반사, 대비 저하, 그림자, 색·밝기 변화를 더함."""
import argparse, csv, json, os, random, sys
import cv2, numpy as np, torch
import torch.nn.functional as F
H = os.path.dirname(os.path.abspath(__file__)); D = H + '/data/'
sys.path.insert(0, H); from road_seg import RoadSeg, SIZE
ap = argparse.ArgumentParser()
ap.add_argument('--out'); ap.add_argument('--init', default=''); ap.add_argument('--epochs', type=int, default=80)
ap.add_argument('--lr', type=float, default=2e-3); ap.add_argument('--seed', type=int, default=7)
ap.add_argument('--extra', default='extra.csv'); ap.add_argument('--steps', type=int, default=30); ap.add_argument('--aug', type=float, default=1.0)
A = ap.parse_args()
random.seed(A.seed); np.random.seed(A.seed); torch.manual_seed(A.seed)
dev = torch.device('cuda')
rows = [(D + r['image'], D + 'masks/' + r['image'].replace('.jpg', '.png'), r['run'])
        for r in csv.DictReader(open(D + 'labels.csv', encoding='utf-8'))]
if A.extra and os.path.exists(H + '/' + A.extra):       # image,mask,run (run: train 또는 val2)
    rows += [(H + '/' + r['image'], H + '/' + r['mask'], r['run']) for r in csv.DictReader(open(H + '/' + A.extra, encoding='utf-8'))]
X, Y, dup, prev, group = [], [], np.ones(len(rows)), None, []
for i, (fi, mi, run) in enumerate(rows):
    f = cv2.imread(fi); m = cv2.imread(mi, 0)
    X.append(cv2.cvtColor(cv2.resize(f, (SIZE, SIZE), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).transpose(2, 0, 1))
    Y.append(cv2.resize(m, (56, 56), interpolation=cv2.INTER_NEAREST))
    s = cv2.resize(f, (28, 28), interpolation=cv2.INTER_AREA)[9:].astype(np.float32)
    if prev is not None and np.abs(s - prev).mean() < 4: group.append(i)
    else:
        for g in group: dup[g] = len(group)
        group = [i]; prev = s
for g in group: dup[g] = len(group)
run = np.array([r[2] for r in rows]); val = np.flatnonzero(run == 'r3a'); val2 = np.flatnonzero(run == 'val2')
tr = np.flatnonzero(~np.isin(run, ('r3a', 'r2b', 'val2'))); w = torch.tensor(1 / dup[tr] ** 0.8)
X = torch.from_numpy(np.stack(X)).to(dev); Y = torch.from_numpy(np.stack(Y)).to(dev); tr = torch.tensor(tr)
print('train %d (effective %.0f) val %d val2 %d' % (len(tr), (1 / dup[tr.numpy()]).sum(), len(val), len(val2)), flush=True)
g = torch.linspace(0, 1, SIZE, device=dev)
R = lambda n, *s: torch.rand(n, *s, device=dev)


def smooth(n, k):                       # 부드러운 무작위 얼룩 0~1
    return F.interpolate(R(n, 1, k, k), size=(SIZE, SIZE), mode='bicubic', align_corners=False).clamp(0, 1)


def light(x, a):
    """정답은 그대로 두고 조명만 바꿈."""
    n = x.shape[0]
    on = lambda p: (R(n, 1, 1, 1) < p * a).float()
    # 1) 화면 아래(차 바로 앞)가 뿌옇게 밝아지고 대비가 낮아짐: x -> x(1-h) + 회색 h
    top = R(n, 1, 1, 1) * 0.5 + 0.4; soft = R(n, 1, 1, 1) * 0.25 + 0.05
    ramp = ((g[None, None, :, None] - top) / soft).clamp(0, 1)
    side = 0.6 + 0.4 * torch.cos((g[None, None, None, :] - R(n, 1, 1, 1)) * 3.0)
    h = ramp * side * (R(n, 1, 1, 1) * 0.6 + 0.1) * on(0.5) * (0.7 + 0.3 * smooth(n, 5))
    grey = (R(n, 1, 1, 1) * 0.45 + 0.35) * (R(n, 3, 1, 1) * 0.16 + 0.92)
    x = x * (1 - h) + grey * h
    # 2) 넓은 얼룩 모양 뿌연 빛
    h = (smooth(n, 4) - 0.45).clamp(0, 1) * R(n, 1, 1, 1) * 1.2 * on(0.35)
    x = x * (1 - h) + (R(n, 1, 1, 1) * 0.4 + 0.45) * h
    # 3) 그림자: 비스듬한 직선 경계 또는 얼룩
    th = R(n, 1, 1, 1) * 6.283; d = (g[None, None, None, :] - R(n, 1, 1, 1)) * torch.cos(th) + (g[None, None, :, None] - R(n, 1, 1, 1)) * torch.sin(th)
    x = x * (1 - (d / (R(n, 1, 1, 1) * 0.08 + 0.01)).sigmoid() * R(n, 1, 1, 1) * 0.55 * on(0.35))
    # 4) 전체 대비, 색 온도, 채도
    m = x.mean((2, 3), keepdim=True); x = m + (x - m) * (1 - R(n, 1, 1, 1) * 0.45 * on(0.4))
    t = (R(n, 1, 1, 1) - 0.5) * 0.3 * on(0.5); x = x * torch.cat((1 + t, torch.ones_like(t), 1 - t), 1)
    gr = x.mean(1, keepdim=True); return gr + (x - gr) * (1 - (R(n, 1, 1, 1) - 0.3) * 0.7 * on(0.4))


def augment(x, y):
    n = x.shape[0]
    ang = (R(n) - 0.5) * 0.28; sc = 1 + (R(n) - 0.5) * 0.3; sx = torch.where(R(n) < 0.5, -1.0, 1.0)
    c, s = torch.cos(ang) * sc, torch.sin(ang) * sc
    th = torch.stack([torch.stack([c * sx, -s, (R(n) - 0.5) * 0.5], 1), torch.stack([s * sx, c, (R(n) - 0.5) * 0.24], 1)], 1)
    x = F.grid_sample(x, F.affine_grid(th, x.shape, align_corners=False), padding_mode='border', align_corners=False)
    lab = torch.stack([(y == 255).float(), (y == 128).float()], 1)
    lab = F.grid_sample(lab, F.affine_grid(th, lab.shape, align_corners=False), padding_mode='border', align_corners=False)
    x = ((x + 1) / 2).clamp(0.001, 1) ** (R(n, 1, 1, 1) * 0.9 + 0.6)
    x = x * (R(n, 1, 1, 1) * 0.5 + 0.75) * (R(n, 3, 1, 1) * 0.2 + 0.9)
    x = light(x, A.aug)
    for _ in range(2):
        cx, cy = R(n, 1, 1), R(n, 1, 1) * 0.6 + 0.4; rx, ry = R(n, 1, 1) * 0.12 + 0.03, R(n, 1, 1) * 0.10 + 0.02
        b = torch.exp(-((g[None, None] - cx) / rx) ** 2 - ((g[None, :, None] - cy) / ry) ** 2)
        x = x + (b * R(n, 1, 1) * 0.55 * (R(n, 1, 1) < 0.5).float())[:, None] * (1 - x.clamp(0, 1))
    return (x + torch.randn_like(x) * 0.02).clamp(0, 1) * 2 - 1, lab


def loss_fn(o, lab):
    o = o[:, 0]; t = (lab[:, 0] > 0.5).float(); k = (lab[:, 1] < 0.3).float()
    bce = F.binary_cross_entropy_with_logits(o, t, reduction='none', pos_weight=torch.tensor(2.0, device=dev))
    p = o.sigmoid() * k
    return (bce * k).sum() / k.sum() + 1 - (2 * (p * t).sum() + 20) / (p.sum() + (t * k).sum() + 20)


def evaluate(net, idx, a=0.0):
    """IoU, 없는 길, 놓친 길. a>0이면 고정된 조명 변화를 준 화면으로 평가"""
    net.eval(); I = U = fp = neg = miss = pos = 0; st = torch.random.get_rng_state(), torch.cuda.get_rng_state(); torch.manual_seed(1)
    with torch.no_grad():
        for q in range(0, len(idx), 32):
            b = idx[q:q + 32]; x = X[b].float() / 255
            if a: x = light(x, a).clamp(0, 1)
            p = net(x * 2 - 1)[:, 0] > 0; y = Y[b]; k = y != 128; t = y == 255
            I += int((p & t & k).sum()); U += int(((p | t) & k).sum()); ar = t.sum((1, 2))
            f = (p & k).sum((1, 2)); hit = (p & t).sum((1, 2))
            neg += int((ar == 0).sum()); fp += int(((ar == 0) & (f > 25)).sum())
            pos += int((ar > 60).sum()); miss += int(((ar > 60) & (hit < 0.5 * ar)).sum())
    torch.random.set_rng_state(st[0]); torch.cuda.set_rng_state(st[1])
    return dict(iou=round(I / max(1, U), 4), false_road=fp, no_road=neg, missed=miss, road=pos)


net = RoadSeg().to(dev)
if A.init: net.load_state_dict(torch.load(A.init, map_location='cpu')['weights'])
opt = torch.optim.Adam(net.parameters(), A.lr, weight_decay=1e-5)
sch = torch.optim.lr_scheduler.LambdaLR(opt, lambda e: 0.5 * (1 + np.cos(np.pi * e / A.epochs)) + 0.01)
sc = lambda v: v['iou'] - 0.02 * v['false_road'] - 0.01 * v['missed']
best = -1
for e in range(A.epochs):
    net.train(); tl = 0
    for _ in range(A.steps):
        b = tr[torch.multinomial(w, 24, replacement=True)]
        l = loss_fn(net((z := augment(X[b].float() / 127.5 - 1, Y[b]))[0]), z[1]); opt.zero_grad(); l.backward(); opt.step(); tl += l.item()
    sch.step(); v = [evaluate(net, val), evaluate(net, val, 1.0)] + ([evaluate(net, val2)] if len(val2) else [])
    s = float(np.mean([sc(q) for q in v]))
    if s > best:
        best, be = s, e + 1
        torch.save(dict(weights={k: t.cpu() for k, t in net.state_dict().items()}, angle=25, kind='seg', size=SIZE), H + '/' + A.out, _use_new_zipfile_serialization=False)
    if e % 5 == 4 or be == e + 1 and e > 30: print('Epoch %02d loss %.4f %s%s' % (e + 1, tl / A.steps, json.dumps(v), ' *' if be == e + 1 else ''), flush=True)
print('Best', be, round(best, 4))
