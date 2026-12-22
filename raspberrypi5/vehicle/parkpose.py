"""후방 카메라 한 장에서 주차 칸의 위치·방향을 구함.
좌표: 카메라 바로 아래 바닥이 원점, x=화면 오른쪽, z=차 뒤쪽. 단위 = 칸 한 변 / 2.354 (예전 카메라 높이). th = 칸 한 변의 방향(도, 90도 주기).
값(F, PH, RO, K, CH)은 2026-12-22 14:43 이후 녹화 3바퀴의 여섯 색 칸 윤곽으로 구함. 카메라를 다시 달면 t_ba.py로 다시 구해야 함."""
import cv2, numpy as np

F, PH, RO, K, A = 522.6, 0.383, 0.089, 0.015, 1.177     # 초점, 숙인 각, 기운 각, 왜곡, 칸 반 변
CH = 1.177 / 1.857                                       # 카메라 높이
HSV_LO, HSV_HI = np.array([40, 50, 85], np.uint8), np.array([92, 255, 255], np.uint8)

CONT, ROADV = 1, 170      # 모델 마스크는 실제 경계에서 바로 바깥이 흰 매트인 점만 씀, 길로 보는 밝기 상한
W, H = 640, 480
G = np.stack(np.meshgrid(np.linspace(-.9, .9, 31), np.linspace(-.9, .9, 31)), -1).reshape(-1, 2) * A
EX = np.array([[1., 0], [0, 1.]])


def ground(uv):
    x = (np.asarray(uv, float) - [W / 2, H / 2]) / F
    x = x * (1 + K * (x ** 2).sum(-1, keepdims=True))
    c, s = np.cos(RO), np.sin(RO)
    a, b = c * x[..., 0] + s * x[..., 1], -s * x[..., 0] + c * x[..., 1]
    d = np.maximum(b * np.cos(PH) + np.sin(PH), 1e-3)
    return np.stack([a / d, (np.cos(PH) - b * np.sin(PH)) / d], -1) * CH


def project(P):
    X, Z = P[..., 0] / CH, P[..., 1] / CH
    zc = Z * np.cos(PH) + np.sin(PH)
    ok = zc > 0.3
    zc = np.where(ok, zc, 1)
    a, b = X / zc, (np.cos(PH) - Z * np.sin(PH)) / zc
    c, s = np.cos(RO), np.sin(RO)
    x = np.stack([c * a - s * b, s * a + c * b], -1)
    y = x.copy()
    for _ in range(8):
        y = x / (1 + K * np.minimum((y ** 2).sum(-1, keepdims=True), 4))
    uv = y * F + [W / 2, H / 2]
    uv[~ok] = -1e4
    return uv


def rot(t):
    c, s = np.cos(t), np.sin(t)
    return np.array([[c, s], [-s, c]])          # 칸 좌표(행벡터) @ rot -> 카메라 바닥 좌표


def masks(f):
    b = cv2.GaussianBlur(f, (5, 5), 0)
    h = cv2.cvtColor(b, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    t = cv2.blur(np.abs(g - cv2.GaussianBlur(g, (9, 9), 0)), (9, 9))
    m = cv2.inRange(h, HSV_LO, HSV_HI)
    m[t > 2.5] = 0                              # 결이 거친 녹색 카펫 제외
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return m, h[..., 2] < 100


def contour(m, road):
    """마스크의 실제 경계에서 바로 바깥이 길이 아닌 점만. 길로 번져 칠해진 부분은 바깥이 길이므로 빠짐"""
    E = []
    for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[-2]:
        c = c[:, 0].astype(float)
        if len(c) < 60:
            continue
        t = np.roll(c, -6, 0) - np.roll(c, 6, 0)
        v = np.stack([t[:, 1], -t[:, 0]], 1) / np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-6)[:, None]
        q = np.round(c + v * 4).astype(int)
        if (m[np.clip(q[:, 1], 0, H - 1), np.clip(q[:, 0], 0, W - 1)] > 0).mean() > .5:
            v = -v
        ok = np.ones(len(c), bool)
        for d in (6, 11, 16):
            q = np.round(c + v * d).astype(int)
            q[:, 0], q[:, 1] = np.clip(q[:, 0], 0, W - 1), np.clip(q[:, 1], 0, H - 1)
            ok &= ~road[q[:, 1], q[:, 0]]
            if d < 12:
                ok &= m[q[:, 1], q[:, 0]] == 0
        E.append(c[ok][::9])
    E = np.vstack(E) if E else np.zeros((0, 2))
    return E[(E[:, 0] > 6) & (E[:, 0] < W - 7) & (E[:, 1] < H - 8) & (E[:, 1] > 6)]


def outline(P, m=None, dark=None):
    h = cv2.convexHull(P.astype(np.int32))[:, 0].astype(float)
    n = np.roll(h, -1, 0)
    c = h.mean(0)
    E, D = [], []
    for a, b in zip(h, n):
        L = np.hypot(*(b - a))
        k = int(L / 12) + 1
        q = a + (b - a) * ((np.arange(k) + .5) / k)[:, None]
        if m is not None:
            # 안쪽은 초록, 바깥쪽은 길이 아닌 점만 칸의 실제 변으로 씀 (길에 잘린 자리 제외)
            v = np.array([b[1] - a[1], a[0] - b[0]]) / max(L, 1e-6)
            v = v if (a + b) / 2 @ v > c @ v else -v
            def at(M, d):
                p = np.round(q + v * d).astype(int)
                return M[np.clip(p[:, 1], 0, H - 1), np.clip(p[:, 0], 0, W - 1)] > 0
            good = (at(m, -5) | at(m, -8)) & ~at(dark, 6) & ~at(dark, 11)
            q = q[good]
            if not len(q):
                continue
        E.append(q)
        D.append((L, a, b))
    if not E:
        return np.zeros((0, 2)), []
    E = np.vstack(E)
    on = lambda q: (q[..., 0] > 6) & (q[..., 0] < W - 7) & (q[..., 1] < H - 8)
    D = [(L, a, b) for L, a, b in D if on(a) and on(b) or on((a + b) / 2)]
    return E[on(E)], sorted(D, key=lambda d: -d[0])


def fit(g, w, p):
    def r(p):
        d = np.abs((g - p[:2]) @ rot(p[2]).T) - A
        o = np.where((d <= 0).all(1), d.max(1), np.hypot(*np.maximum(d, 0).T))
        return np.clip(o, -.6, .6) * w
    p = np.array(p, float)
    lam, e = 1e-3, r(p)
    for _ in range(25):
        J = np.stack([(r(p + np.eye(3)[i] * 1e-4) - e) / 1e-4 for i in range(3)], 1)
        M = J.T @ J + 1e-9 * np.eye(3)
        s = None
        while lam < 1e6:
            q = p - np.linalg.solve(M + lam * np.diag(np.diag(M)), J.T @ e)
            s = r(q)
            if s @ s < e @ e:
                break
            lam *= 6
        else:
            break
        dn = e @ e - s @ s
        p, e, lam = q, s, lam / 4
        if dn < 1e-7:
            break
    return p, float(np.sqrt((e ** 2).mean()))


def check(p, m, dark):
    """칸이 있다고 본 자리의 화면 속 점이 실제로 초록(또는 검은 길)인 비율, 보이는 점 수, 길 방향"""
    uv = project(G @ rot(p[2]) + p[:2])
    ok = (uv[:, 0] > 5) & (uv[:, 0] < W - 6) & (uv[:, 1] > 5) & (uv[:, 1] < H - 6)
    if ok.sum() < 6:
        return 0., int(ok.sum()), 0., None
    q = uv[ok].astype(int)
    a, d = m[q[:, 1], q[:, 0]] > 0, dark[q[:, 1], q[:, 0]]
    road, k = None, G[ok][d & ~a]
    if len(k) > 14:
        c = np.cov(k.T)
        v, V = np.linalg.eigh(c)
        if v[1] > 5 * v[0] and v[1] > .12:
            t = np.degrees(np.arctan2(V[1, 1], V[0, 1])) % 180
            if abs((t + 45) % 90 - 45) < 32:
                road = 90. * (round(t / 90.) % 2)
    return float((a | d).mean()), int(ok.sum()), float(a.mean()), road


FIX_N, FIX_L, FIX_E = 4, 0.22, 0.07     # 한 변이 보인다고 보는 조건: 점 수, 이어진 길이(칸 한 변 = 2.354), 변에서 벗어난 거리


def seen_sides(g, p):
    """경계 점 g(바닥 좌표)가 칸의 어느 방향 변에 있는지. 반환 (칸 좌표 x가 정해짐, y가 정해짐)"""
    q = (g - p[:2]) @ rot(p[2]).T
    d = np.abs(np.abs(q) - A)
    out = []
    for i in (0, 1):
        k = (d[:, i] < FIX_E) & (d[:, i] < d[:, 1 - i]) & (np.abs(q[:, 1 - i]) < A + FIX_E)
        ok = False
        for s in (-1, 1):
            u = q[k & (q[:, i] * s > 0), 1 - i]
            ok |= len(u) >= FIX_N and np.ptp(u) >= FIX_L
        out.append(bool(ok))
    return out


def find(f, last=None, m=None):
    """f: 흰 바닥 색 보정을 마친 화면, m: 목표 색 칸의 마스크(AI 모델, 0/255). m이 없으면 예전 초록 색 범위로 찾음.
    반환 None 또는 dict(x, z, th, err, fill, n, road, fix, free)
    fix: 직각인 두 변이 보여 위치가 정해짐. 한 변만 보이면 False이고 free = 위치를 알 수 없는 방향(도, 바닥 좌표). 이때 x, z는 그 방향으로 틀릴 수 있음"""
    top, far = (.3, 3.8) if m is None else (.1, 6.)       # 모델 마스크는 카펫을 칸으로 보지 않으므로 화면 위쪽·먼 칸도 받음
    global WHY
    model = m is not None
    WHY = None
    if m is None:
        m, dark = masks(f)
        road_m = dark
    else:
        v = cv2.cvtColor(cv2.GaussianBlur(f, (5, 5), 0), cv2.COLOR_BGR2HSV)[..., 2]
        dark, road_m = (v < 100) & (m == 0), (v < ROADV) & (m == 0)       # road_m: 빛이 비친 길까지. 칸 안쪽을 볼 때만 씀
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, l, s, c = cv2.connectedComponentsWithStats(m)
    k = [i for i in range(1, n) if s[i, 4] > 300 and s[i, 1] > top * H]
    if not k:
        return None
    k.sort(key=lambda i: -s[i, 4])
    k = k[:4]
    pts = {i: np.argwhere(l == i)[:, ::-1] for i in k}
    al = np.vstack([pts[i][::11] for i in k])
    al = al[al[:, 1] < H - 8]
    ga = ground(al)
    sets, best = [k] + ([[i] for i in k[:2]] if len(k) > 1 else []), None
    for q in sets:
        sel = np.isin(l, q).astype(np.uint8) * 255
        edge = [c[:, 0] for c in cv2.findContours(sel, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]]
        E, D = outline(np.vstack(edge), m, dark)       # 볼록 껍질은 테두리 점만으로 같음 (모든 점을 쓰면 느림)
        if model and CONT:
            c = contour(sel, road_m)
            E = c if len(c) >= 8 else E
        if len(E) < 5:
            continue
        g = ground(E)
        w = 1 / np.maximum(g[:, 1], .5) ** 1.5
        st = [last] if last is not None else []
        ts = []
        for L, a, b in D[:4]:
            d = ground(b) - ground(a)
            t = np.arctan2(d[1], d[0]) % (np.pi / 2)
            if all(abs((t - u + np.pi / 4) % (np.pi / 2) - np.pi / 4) > .15 for u in ts):
                ts.append(t)
        for t in ts[:2]:
            r = g @ rot(t).T
            lo, hi = r.min(0), r.max(0)
            for u in (lo[0] + A, hi[0] - A):
                for v in (lo[1] + A, hi[1] - A):
                    o = np.array([u, v]) @ rot(t)
                    st.append([o[0], o[1], t])
        for p0 in st:
            p, e = fit(g, w, p0)
            fill, cnt, green, road = check(p, m, road_m)
            inn = (np.abs((ga - p[:2]) @ rot(p[2]).T).max(1) < A + .12).mean() if len(ga) else 1.
            sc = e + .15 * (1 - fill) + .1 * (1 - inn)
            if cnt >= 6 and (best is None or sc < best[0]):
                best = (sc, p, e, fill, cnt, green, road, g)
            if p0 is last and e < .015 and fill > .95:
                break
        if best and best[0] < .02:
            break
    if best is None:
        return None
    sc, p, e, fill, cnt, green, road, g = best
    WHY = (round(e, 3), round(fill, 2), round(green, 2), cnt, np.round(p, 2).tolist())
    if e > .03 or fill < .86 or green < .4 or cnt < 9 or not -1.5 < p[1] < far:
        return None
    th = np.degrees(p[2])
    a, b = seen_sides(g, p)
    if not (a or b):
        return None
    free = None if a and b else round(float((th + (90 if a else 0)) % 180), 2)
    return dict(fix=bool(a and b), free=free, x=round(float(p[0]), 3), z=round(float(p[1]), 3), th=round(float(th % 90), 2), err=round(e, 4), fill=round(fill, 3), n=cnt,
                road=None if road is None else round(float((th + road) % 180), 2), p=p)


def mat_edge(f):
    """후방 화면에서 흰 매트와 거친 카펫의 경계선. 반환 None 또는 (ang, d, 점 수): 바닥 좌표에서 cos(ang)x+sin(ang)z=d (ang은 도, d>0)"""
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    t = cv2.blur(np.abs(g - cv2.GaussianBlur(g, (9, 9), 0)), (13, 13)) > 4.0
    s = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    P = []
    for x in range(12, W - 8, 14):
        c = t[:, x]
        # 거친 면이 25픽셀 이상 이어지는 가장 아래 위치
        k = np.convolve(c[::-1].astype(int), np.ones(26, int), 'valid') >= 25
        if not k.any():
            continue
        y = H - 1 - int(k.argmax())
        if y < 60 or y > H - 12:
            continue
        w = s[min(y + 12, H - 12):min(y + 26, H - 2), x]
        if len(w) and np.median(w[:, 2]) > 120 and np.median(w[:, 1]) < 60:     # 바로 아래가 흰 매트
            P.append((x, y + 6))
    if len(P) < 14:
        return None
    G2 = ground(np.array(P, float))
    G2 = G2[G2[:, 1] < 9]
    best = None
    for i in range(0, len(G2) - 5, 2):
        for j in range(i + 5, len(G2), 3):
            v = G2[j] - G2[i]
            n = np.array([-v[1], v[0]]) / max(np.hypot(*v), 1e-6)
            r = np.abs((G2 - G2[i]) @ n) < 0.035 * G2[:, 1]
            if best is None or r.sum() > best.sum():
                best = r
    if best is None or best.sum() < 12 or best.mean() < .5:
        return None
    q = G2[best]
    w = 1 / q[:, 1] ** 2
    m = (q * w[:, None]).sum(0) / w.sum()
    c = ((q - m) * w[:, None]).T @ (q - m)
    n = np.linalg.eigh(c)[1][:, 0]
    d = float(n @ m)
    if d < 0:
        n, d = -n, -d
    return round(float(np.degrees(np.arctan2(n[1], n[0]))), 1), round(d, 3), int(best.sum())
