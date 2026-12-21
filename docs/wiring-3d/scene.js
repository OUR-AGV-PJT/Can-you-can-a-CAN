import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { modules, wires, groups, validate } from './wiring.js';

// 배선이 잘 보이도록 모듈 간격만 넓힙니다 (모듈 크기는 실제 비율 유지).
for (const m of Object.values(modules)) m.pos = [m.pos[0] * 1.15, m.pos[1] * 1.22];

const view = document.getElementById('view');
const $ = (id) => document.getElementById(id);
const errors = validate();
if (errors.length) { $('err').hidden = false; $('err').textContent = errors.join(' / '); }

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
view.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0xc9d2d6);
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.55;
const camera = new THREE.PerspectiveCamera(40, 1, 1, 3000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI * 0.49;
const sun = new THREE.DirectionalLight(0xffffff, 2);
sun.position.set(-120, 320, 160);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -320, right: 320, top: 260, bottom: -260, far: 900 });
sun.shadow.bias = -0.0008;
scene.add(sun);

const mat = (color, rough = 0.6, metal = 0) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
const M = { chip: mat(0x15181b, 0.5), metal: mat(0xc3c9cd, 0.3, 0.9), gold: mat(0xd9a93a, 0.35, 0.9), header: mat(0x1b1d20, 0.8), white: mat(0xf4f4f1), blue: mat(0x1f5fb5), tan: mat(0xd8b98a), copper: mat(0xb5703a, 0.4, 0.6) };

function box(g, sx, sy, sz, x, y, z, m) {
  const o = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), m);
  o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; g.add(o); return o;
}
function cyl(g, r, h, x, y, z, m, axis = 'y') {
  const o = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 28), m);
  if (axis === 'x') o.rotation.z = Math.PI / 2;
  if (axis === 'z') o.rotation.x = Math.PI / 2;
  o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; g.add(o); return o;
}

const desk = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1200), mat(0xb9c4c9, 0.95));
desk.rotation.x = -Math.PI / 2; desk.receiveShadow = true; scene.add(desk);

const TOP = { motor: 18, battery: 12, fuse: 9, db9t: 9 };
const details = {
  nucleo(g) {
    box(g, 38, 1, 22, 0, 2.2, -30, mat(0xe6e9ea)); box(g, 8, 4, 8, 0, 4, -38, M.metal);
    box(g, 7, 1.4, 7, -6, 2.6, -28, M.chip); box(g, 10, 1.6, 10, 0, 2.7, 10, M.chip);
    cyl(g, 3, 2.5, -12, 3, -10, M.blue); cyl(g, 3, 2.5, 12, 3, -10, M.chip);
    for (const x of [-30.5, 30.5]) box(g, 5.2, 5, 49, x, 4, 14.9, M.header);
    box(g, 2.6, 8, 20.5, -25, 5.5, 11.1, M.header); box(g, 2.6, 8, 15.3, -25, 5.5, 31.4, M.header);
    box(g, 2.6, 8, 25.5, 25, 5.5, 6, M.header); box(g, 2.6, 8, 20.5, 25, 5.5, 29, M.header);
  },
  jetson(g) {
    box(g, 69, 2, 45, -6, 4, -6, mat(0x1b5e3a)); box(g, 40, 14, 38, -12, 12, -6, mat(0x2d3236, 0.5, 0.4));
    cyl(g, 17, 6, -12, 22, -6, M.chip);
    for (const z of [-30, -14]) box(g, 14, 15, 13, 41, 9, z, M.metal);
    box(g, 14, 13, 15, 41, 8, 4, M.metal); box(g, 14, 5, 6, 42, 4, 34, M.white);
  },
  usb2can(g) {
    box(g, 8, 3, 8, -25, 3.4, 0, M.metal); box(g, 7, 1.6, 7, 2, 2.8, 2, M.chip);
    box(g, 10, 11, 31, 25, 7, 0, M.metal); box(g, 6, 8, 17, 32, 7, 0, M.metal); box(g, 5, 5, 3, -5, 4, -11, M.header);
  },
  db9t(g) { // DB9 암 커넥터(왼쪽)와 2단 나사 단자: 위 줄 9·8·7·6·GND, 아래 줄 1~5 (DB9 쪽부터)
    box(g, 7, 10, 22, -15.5, 6, 0, M.chip); box(g, 2, 7, 13, -19.5, 6, 0, M.metal);
    for (const z of [-11, 11]) box(g, 4, 3, 3, -15.5, 11.5, z, M.metal);
    box(g, 30, 7, 6.5, 5, 5, -6, mat(0x3fbf6a, 0.5)); box(g, 30, 5, 6.5, 5, 4, 6, mat(0x3fbf6a, 0.5));
    for (let k = 0; k < 5; k++) { cyl(g, 1.6, 1, -7 + k * 6, 8.8, -6, M.metal); cyl(g, 1.6, 1, -7 + k * 6, 6.8, 6, M.metal); }
  },
  canx(g) { box(g, 8, 9, 11, -10, 6, 0, M.blue); box(g, 5, 1.4, 4, 2, 2.6, 0, M.chip); box(g, 2.5, 3, 11, 11, 3.3, 0, M.header); },
  mpu(g) { box(g, 4, 1, 4, 0, 2.4, -2, M.chip); box(g, 14, 2.5, 2.5, -0.5, 3, 6, M.header); },
  sonar(g) { for (const x of [-13, 13]) { cyl(g, 8, 12, x, 8, -1, M.metal); cyl(g, 6.4, 0.6, x, 14.2, -1, M.chip); } box(g, 14, 2.5, 2.5, 0, 3, 8, M.header); },
  hm10(g) { box(g, 13, 2, 11, 6, 2.8, 0, mat(0x2167b8)); box(g, 2.5, 2.5, 12, -15, 3, 0, M.header); },
  tb(g) { box(g, 7, 1.6, 8, 0, 2.8, 0, M.chip); for (const x of [-10, 10]) box(g, 2.5, 2.5, 22, x, 3, 0, M.header); },
  rail(g, m) { box(g, m.size[0] - 8, 0.3, 0.8, 0, 1.9, -13, mat(0xd32f2f)); box(g, m.size[0] - 8, 0.3, 0.8, 0, 1.9, 13, mat(0x2674d9)); for (let x = -78; x <= 78; x += 3) for (const z of [-9, 9]) box(g, 0.9, 0.2, 0.9, x, 1.8, z, M.chip); },
  res(g) { for (const z of [-6, 0, 6]) resistor(g, 0, z); },
  res1(g) { resistor(g, 0, 0, 8); },
  pc(g) { box(g, 54, 0.6, 22, 0, 2, 4, M.chip); const s = box(g, 60, 40, 2, 0, 21, -20, M.chip); s.rotation.x = -0.18; },
  motor(g) { cyl(g, 18, 38, 8, 18, 0, M.metal, 'x'); cyl(g, 18, 22, -22, 18, 0, mat(0x8a9297, 0.35, 0.8), 'x'); cyl(g, 3, 16, -40, 18, 4, M.metal, 'x'); cyl(g, 5, 3, 29, 18, 0, M.white, 'x'); },
  battery(g) { for (const z of [-20, 0, 20]) { cyl(g, 9, 62, 0, 11, z, mat(0x2f6fc2, 0.45), 'x'); cyl(g, 3, 4, 32, 11, z, M.metal, 'x'); } },
  fuse(g) { box(g, 26, 9, 14, 0, 5, 0, M.header); box(g, 12, 8, 4, 0, 12, 0, new THREE.MeshStandardMaterial({ color: 0x8a52c9, transparent: true, opacity: 0.85, roughness: 0.2 })); },
};
function resistor(g, x, z, l = 10) { cyl(g, 1.5, l * 0.7, x, 3.6, z, M.tan, 'x'); cyl(g, 0.35, l * 2, x, 3.6, z, M.metal, 'x'); cyl(g, 1.56, 0.8, x - 1.6, 3.6, z, mat(0x8b4a1c), 'x'); cyl(g, 1.56, 0.8, x + 0.4, 3.6, z, M.chip, 'x'); }

const pickables = [], pinWorld = {}, moduleObjs = {}, labels = [];
function addLabel(text, pos, cls = '') {
  const el = document.createElement('div'); el.className = `lbl ${cls}`; el.textContent = text; view.append(el);
  const l = { el, pos }; labels.push(l); return l;
}
for (const [id, m] of Object.entries(modules)) {
  const g = new THREE.Group(); g.position.set(m.pos[0], 0, m.pos[1]);
  const noBoard = ['motor', 'res1', 'fuse'].includes(m.kind);
  if (!noBoard) box(g, m.size[0], 1.6, m.size[1], 0, 1, 0, mat(m.color, 0.55));
  details[m.kind]?.(g, m);
  const py = TOP[m.kind] ?? (m.kind === 'nucleo' ? 9 : m.kind === 'usb2can' ? 7 : 4.5);
  for (const [p, [x, z]] of Object.entries(m.pins)) {
    const pin = new THREE.Vector3(x, py, z);
    if (m.kind !== 'pc') cyl(g, 0.5, 5, x, py - 2, z, M.gold);
    pinWorld[`${id}.${p}`] = pin.add(g.position);
  }
  if (m.planned) g.traverse((o) => { if (o.isMesh) { o.material = o.material.clone(); o.material.transparent = true; o.material.opacity = 0.5; } }); // 계획 노드는 반투명
  g.traverse((o) => { if (o.isMesh) { o.userData.module = id; pickables.push(o); } });
  scene.add(g); moduleObjs[id] = g;
  const h = { motor: 42, battery: 28, jetson: 34, pc: 46 }[m.kind] ?? 18;
  addLabel(m.name, new THREE.Vector3(m.pos[0], h, m.pos[1] - m.size[1] / 2 - 2), 'mod');
}

// 같은 두 모듈 사이의 선은 높이와 옆 간격을 달리해 서로 겹치지 않게 합니다.
const count = {};
function basePath(a, b, i) {
  const d = a.distanceTo(b), lift = 7 + Math.min(d * 0.05, 9) + (i % 5) * 2.4;
  const side = new THREE.Vector3(b.z - a.z, 0, a.x - b.x).normalize().multiplyScalar(((i % 5) - 2) * 2.2);
  const p = (t, y) => a.clone().lerp(b, t).add(side).setY(Math.max(a.y, b.y) + y);
  return new THREE.CatmullRomCurve3([a, a.clone().setY(a.y + 7), p(0.28, lift), p(0.72, lift), b.clone().setY(b.y + 7), b], false, 'centripetal');
}
function twistPath(aH, aL, bH, bL, sign) {
  const mid = basePath(aH.clone().lerp(aL, 0.5), bH.clone().lerp(bL, 0.5), 2), pts = [];
  for (let i = 0; i <= 160; i++) {
    const t = i / 160, c = mid.getPointAt(t), an = t * Math.PI * 24, r = 1.5;
    const helix = c.clone().add(new THREE.Vector3(0, Math.cos(an) * r * sign, Math.sin(an) * r * sign));
    const k = Math.min(1, Math.min(t, 1 - t) / 0.12);
    const end = t < 0.5 ? (sign > 0 ? aH : aL) : (sign > 0 ? bH : bL);
    const off = end.clone().sub(t < 0.5 ? aH.clone().lerp(aL, 0.5) : bH.clone().lerp(bL, 0.5));
    pts.push(c.clone().add(off).lerp(helix, k));
  }
  return new THREE.CatmullRomCurve3(pts);
}
const wireObjs = wires.map((x) => {
  const a = x.fromCenter ? new THREE.Vector3(modules.HM10.pos[0] + 14, 8, modules.HM10.pos[1]) : pinWorld[x.from];
  const b = pinWorld[x.to];
  const key = [x.from.split('.')[0], x.to.split('.')[0]].sort().join('|');
  const i = (count[key] = (count[key] ?? -1) + 1);
  const g = new THREE.Group();
  if (x.wireless) {
    for (let k = 1; k <= 4; k++) {
      const o = new THREE.Mesh(new THREE.TorusGeometry(4 + k * 3, 0.6, 8, 32, Math.PI * 0.7), new THREE.MeshStandardMaterial({ color: x.planned ? x.color : 0x2674d9, transparent: true }));
      o.position.set(a.x + 2 + k * 5, 10, a.z); o.rotation.set(-Math.PI / 2, 0, -Math.PI * 0.35); g.add(o);
    }
  } else {
    const path = x.twist
      ? twistPath(pinWorld['DB9T.7 CANH'], pinWorld['DB9T.2 CANL'], pinWorld['CANX.CANH'], pinWorld['CANX.CANL'], x.twist)
      : x.direct ? new THREE.LineCurve3(a, b) : basePath(a, b, i);
    const m = new THREE.MeshStandardMaterial({ color: x.color, roughness: 0.5, transparent: true });
    g.add(new THREE.Mesh(new THREE.TubeGeometry(path, x.twist ? 320 : 64, x.thick ?? 0.95, 10), m));
    for (const e of [a, b]) { // 듀폰 커넥터
      const c = new THREE.Mesh(new THREE.BoxGeometry(2.3, 7, 2.3), new THREE.MeshStandardMaterial({ color: 0x17191b, roughness: 0.8, transparent: true }));
      if (!x.thick) { c.position.copy(e).y += 2; g.add(c); }
    }
  }
  const obj = { data: x, group: g, pos: [a, b] };
  g.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.userData.wire = obj; pickables.push(o); } });
  scene.add(g); return obj;
});

let active = 'all', selected = null, selectedModule = null, showNames = true, pinLabels = [];
const pretty = (e) => { const i = e.indexOf('.'); const [m, p] = [e.slice(0, i), e.slice(i + 1)]; return m === 'HM10' && p === 'VCC' ? 'HM-10 VCC' : `${modules[m].name} ${p}`; };
const ends = (x) => x.wireless ? (x.from === 'HM10.VCC' ? '블루투스 HM-10 ↔ 진단 PC' : `${pretty(x.from)} ↔ ${pretty(x.to)} (Wi-Fi)`) : `${pretty(x.from)} → ${pretty(x.to)}`;
const inGroup = (x) => active === 'all' || x.group === active;
const touches = (x) => x.from.split('.')[0] === selectedModule || x.to.split('.')[0] === selectedModule;
const isOn = (o) => selected ? o === selected : selectedModule ? touches(o.data) : inGroup(o.data);

function refresh() {
  pinLabels.forEach((l) => { l.el.remove(); labels.splice(labels.indexOf(l), 1); }); pinLabels = [];
  const seen = new Set();
  for (const o of wireObjs) {
    const on = isOn(o);
    const full = o.data.planned ? 0.45 : 1; // 계획 배선은 반투명
    o.group.traverse((c) => { if (c.isMesh) { c.material.opacity = on ? full : 0.07; c.material.depthWrite = on; c.castShadow = on; } });
    if (on && (selected || selectedModule || active !== 'all') && !o.data.wireless) {
      [o.data.from, o.data.to].forEach((e, k) => {
        if (seen.has(e)) return; seen.add(e);
        pinLabels.push(addLabel(e.slice(e.indexOf('.') + 1), o.pos[k].clone().setY(o.pos[k].y + 8), 'pin'));
      });
    }
  }
  document.querySelectorAll('#groups button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.g === active)));
  const info = $('info'); info.replaceChildren();
  const b = document.createElement('b'), p = document.createElement('p');
  if (selected) { b.textContent = ends(selected.data); p.textContent = selected.data.note; }
  else if (selectedModule) { b.textContent = modules[selectedModule].name; p.textContent = modules[selectedModule].note ?? '이 모듈에 연결된 선만 표시합니다.'; }
  else { b.textContent = active === 'all' ? '전체 배선' : groups[active]; p.textContent = '선이나 모듈을 선택하면 핀 이름과 주의점을 표시합니다.'; }
  info.append(b, p);
  const shown = wireObjs.filter((o) => selected ? inGroup(o.data) : isOn(o));
  $('list').replaceChildren(...shown.map((o) => {
    const el = document.createElement('button'); el.className = 'w' + (o === selected ? ' sel' : '');
    const dot = document.createElement('i'); dot.style.background = '#' + o.data.color.toString(16).padStart(6, '0');
    const t = document.createElement('span'); t.textContent = ends(o.data);
    const s = document.createElement('small'); s.textContent = o.data.note; t.append(s); el.append(dot, t);
    el.onclick = () => { selected = selected === o ? null : o; selectedModule = null; refresh(); if (selected) focus(); };
    return el;
  }));
  $('list').querySelector('.sel')?.scrollIntoView({ block: 'nearest' });
}
for (const [g, n] of [['all', '전체'], ...Object.entries(groups)]) {
  const b = document.createElement('button'); b.textContent = n; b.dataset.g = g;
  b.onclick = () => { active = g; selected = selectedModule = null; refresh(); g === 'all' ? setView() : focus(); }; $('groups').append(b);
}
$('count').textContent = `모듈 ${Object.keys(modules).length}개, 배선 ${wires.filter((x) => !x.wireless && !x.planned).length}개, 무선 연결 ${wires.filter((x) => x.wireless).length}개, SayPark 계획 연결 ${wires.filter((x) => x.planned).length}개(반투명)`;

function setView(kind) {
  const asp = camera.aspect, k = Math.max(1, 1.55 / asp);
  controls.target.set(-38, 0, 0);
  camera.position.set(-38, kind === 'top' ? 580 * k : 455 * k, kind === 'top' ? 0.1 : 340 * k);
  controls.update();
}
$('top').onclick = () => setView('top');
$('reset').onclick = () => { active = 'all'; selected = selectedModule = null; setView(); refresh(); };
$('labels').onclick = (e) => { showNames = !showNames; e.target.setAttribute('aria-pressed', String(showNames)); };

// 선택한 선이나 모듈이 화면에 크게 보이도록 시점을 맞춥니다.
function focus() {
  const bb = new THREE.Box3();
  for (const o of wireObjs) if (isOn(o)) o.pos.forEach((q) => bb.expandByPoint(q));
  if (selectedModule) bb.expandByObject(moduleObjs[selectedModule]);
  if (bb.isEmpty()) return;
  const c = bb.getCenter(new THREE.Vector3()), size = bb.getSize(new THREE.Vector3());
  const d = Math.max(size.z, size.x / camera.aspect, 45) * 1.75;
  controls.target.set(c.x, 0, c.z);
  camera.position.set(c.x, d * 0.88, c.z + d * 0.48);
}
const ray = new THREE.Raycaster(); let down = null;
renderer.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener('pointerup', (e) => {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  const r = renderer.domElement.getBoundingClientRect();
  ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
  const hit = ray.intersectObjects(pickables).find((h) => !h.object.userData.wire || isOn(h.object.userData.wire));
  selected = hit?.object.userData.wire ?? null;
  selectedModule = selected ? null : hit?.object.userData.module ?? null;
  if (selected || selectedModule) active = 'all';
  refresh();
});

function resize() {
  const { clientWidth: W, clientHeight: H } = view; if (!W || !H) return;
  renderer.setSize(W, H); camera.aspect = W / H; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(view);
resize(); setView(); refresh();
const v = new THREE.Vector3();
renderer.setAnimationLoop(() => {
  controls.update(); renderer.render(scene, camera);
  const placed = [];
  const list = labels.map((l) => {
    v.copy(l.pos).project(camera);
    const pin = l.el.classList.contains('pin');
    const vis = v.z < 1 && Math.abs(v.x) < 1 && Math.abs(v.y) < 1 && (pin || showNames);
    l.el.style.display = vis ? '' : 'none';
    return { l, pin, vis, x: ((v.x + 1) / 2) * view.clientWidth, y: ((1 - v.y) / 2) * view.clientHeight };
  }).filter((q) => q.vis).sort((a, b) => a.pin === b.pin ? a.y - b.y : a.pin ? -1 : 1);
  for (const q of list) { // 이름표가 겹치면 아래로 밀어냅니다.
    const W = (q.l.w ??= q.l.el.offsetWidth), H = (q.l.h ??= q.l.el.offsetHeight);
    let y = q.y;
    for (let n = 0; n < 30; n++) {
      const hit = placed.find((o) => Math.abs(o.x - q.x) < (o.W + W) / 2 + 2 && Math.abs(o.y - y) < (o.H + H) / 2 + 1);
      if (!hit) break;
      y = hit.y + (hit.H + H) / 2 + 1.5;
    }
    placed.push({ x: q.x, y, W, H });
    q.l.el.style.transform = `translate(${q.x}px, ${y}px) translate(-50%, -50%)`;
  }
});
