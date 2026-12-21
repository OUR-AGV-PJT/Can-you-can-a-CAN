"""JupyterLab 위젯 GUI (F1301 수동 제어 · F1305 계기판).

화면 구성
- 왼쪽: 카메라 화면(예측 화살표·테이프 위치 표시), 모드 전환, 비상정지
- 가운데: 방향 패드, 속도·회전·지속시간 슬라이더, 자동 추론 방식 선택
- 오른쪽: 계기판(속도·조향각·거리), 예측값, 상태 메시지, 최근 15개 명령 이력
화면 갱신은 UiUpdater 스레드가 ui_hz 주기로 하므로, 버튼 콜백은 명령만 전달하고 바로 반환합니다.
"""
import math
import threading

import ipywidgets as w
from IPython.display import display

from .controller import AUTO, MANUAL

try:
    import cv2
except ImportError:
    cv2 = None

METHOD_LABELS = [("교차검증 (모델+OpenCV)", "hybrid"), ("RoadNet 모델", "model"), ("OpenCV 테이프", "opencv")]


def to_jpeg(frame, pred, tape_x):
    """BGR 프레임에 예측점(초록)·테이프 위치(노랑)를 그려 JPEG 바이트로 바꿉니다."""
    if cv2 is None or frame is None:
        return b""
    img = frame.copy()
    h, w_ = img.shape[:2]
    base = (w_ // 2, h - 1)
    if pred is not None and all(math.isfinite(v) for v in pred):
        tip = (int((pred[0] + 1) * w_ / 2), int((pred[1] + 1) * h / 2))
        cv2.arrowedLine(img, base, tip, (0, 255, 0), 2)
    if tape_x is not None:
        x = int((tape_x + 1) * w_ / 2)
        cv2.line(img, (x, int(h * 0.7)), (x, h - 1), (0, 220, 255), 2)
    ok, buf = cv2.imencode(".jpg", img)
    return bytes(buf) if ok else b""


def gauge_svg(speed, max_speed, steer_deg, max_deg, distance):
    """속도 반원 게이지와 조향각 막대를 그린 SVG."""
    ratio = max(-1.0, min(1.0, speed / max_speed if max_speed else 0.0))
    angle = math.pi * (1 - (ratio + 1) / 2)          # -max → 왼쪽, +max → 오른쪽
    nx, ny = 90 + 62 * math.cos(angle), 85 - 62 * math.sin(angle)
    steer = max(-1.0, min(1.0, steer_deg / max_deg if max_deg else 0.0))
    bar_x = 90 + steer * 70
    color = "#2E7D32" if speed >= 0 else "#C62828"
    return (
        '<svg width="180" height="170" viewBox="0 0 180 170">'
        '<path d="M20 85 A70 70 0 0 1 160 85" fill="none" stroke="#DDD" stroke-width="12"/>'
        '<line x1="90" y1="85" x2="{nx:.1f}" y2="{ny:.1f}" stroke="{c}" stroke-width="4"/>'
        '<circle cx="90" cy="85" r="5" fill="#333"/>'
        '<text x="90" y="110" font-size="16" text-anchor="middle" font-weight="bold">{v:+.2f} m/s</text>'
        '<text x="20" y="100" font-size="9">후진</text><text x="150" y="100" font-size="9">전진</text>'
        '<rect x="20" y="125" width="140" height="10" fill="#EEE" rx="5"/>'
        '<line x1="90" y1="121" x2="90" y2="139" stroke="#999"/>'
        '<circle cx="{bx:.1f}" cy="130" r="7" fill="#1565C0"/>'
        '<text x="90" y="158" font-size="12" text-anchor="middle">조향 {d:+.1f}° · 거리 {m:.2f} m</text>'
        "</svg>"
    ).format(nx=nx, ny=ny, c=color, v=speed, bx=bar_x, d=steer_deg, m=distance)


class ControlPanel(object):
    def __init__(self, agv):
        self.agv = agv
        cfg = agv.cfg
        lay = w.Layout(width="60px", height="44px")

        # --- 카메라·모드 (필수: 카메라 정보, 모드 전환 버튼)
        self.image = w.Image(format="jpeg", width=cfg["camera_width"], height=cfg["camera_height"])
        self.mode = w.ToggleButtons(options=[("수동", MANUAL), ("자동", AUTO)], value=MANUAL,
                                    description="모드", style={"button_width": "70px"})
        self.estop = w.ToggleButton(value=False, description="비상정지", button_style="danger",
                                    icon="stop", layout=w.Layout(width="150px"))
        self.mode.observe(lambda c: self.agv.set_mode(c["new"]), names="value")
        self.estop.observe(self._on_estop, names="value")

        # --- 방향 패드
        def button(label, cmd, style=""):
            b = w.Button(description=label, layout=lay, button_style=style)
            b.on_click(lambda _b: self.agv.manual(cmd))
            return b
        blank = w.Label(layout=lay)
        self.pad = w.GridBox(
            [button("↖", "go_left"), button("▲", "go", "primary"), button("↗", "go_right"),
             button("◀", "left", "primary"), button("■", "stop", "warning"), button("▶", "right", "primary"),
             blank, button("▼", "back", "primary"), w.Label(layout=lay)],
            layout=w.Layout(grid_template_columns="repeat(3, 64px)", grid_gap="4px"))

        # --- 슬라이더
        limit = cfg["motor_limit"]
        self.speed = w.FloatSlider(value=agv.manual_speed, min=0.1, max=limit, step=0.05, description="속도")
        self.turn = w.FloatSlider(value=agv.manual_turn, min=0.1, max=limit, step=0.05, description="회전")
        self.pulse = w.FloatSlider(value=agv.pulse, min=0.2, max=2.0, step=0.1, description="지속(s)")
        self.speed.observe(lambda c: agv.set_speed(c["new"]), names="value")
        self.turn.observe(lambda c: agv.set_turn(c["new"]), names="value")
        self.pulse.observe(lambda c: agv.set_pulse(c["new"]), names="value")
        self.method = w.Dropdown(options=METHOD_LABELS, value=agv.method, description="자동 방식")
        self.method.observe(self._on_method, names="value")

        # --- 계기판·상태
        self.gauge = w.HTML()
        self.status = w.HTML()
        self.history = w.Textarea(layout=w.Layout(width="100%", height="230px"),
                                  description="", placeholder="최근 명령 15개")
        self.close_btn = w.Button(description="종료·로그 저장", button_style="info", icon="save")
        self.close_btn.on_click(lambda _b: self.close())

        left = w.VBox([w.HTML("<b>카메라</b>"), self.image, self.mode, self.estop])
        middle = w.VBox([w.HTML("<b>수동 제어</b>"), self.pad, self.speed, self.turn, self.pulse,
                         w.HTML("<b>자동 제어</b>"), self.method, self.close_btn])
        right = w.VBox([w.HTML("<b>AGV 계기판</b>"), self.gauge, self.status,
                        w.HTML("<b>명령 이력 (commandData)</b>"), self.history],
                       layout=w.Layout(width="420px"))
        self.root = w.HBox([left, middle, right])

        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._update_loop, name="ui", daemon=True)
        self._thread.start()

    def _on_estop(self, change):
        self.agv.emergency(change["new"])
        self.estop.description = "비상정지 해제" if change["new"] else "비상정지"

    def _on_method(self, change):
        if not self.agv.set_method(change["new"]):
            self.method.value = self.agv.method

    def _update_loop(self):
        period = 1.0 / self.agv.cfg["ui_hz"]
        while not self._stop.wait(period):
            try:
                self.refresh()
            except Exception as error:   # 화면 갱신 실패가 제어를 멈추지 않도록 합니다.
                self.status.value = "화면 갱신 오류: {}".format(error)

    def refresh(self):
        agv = self.agv
        snap = agv.snapshot()
        with agv.lock:
            frame, pred, tape_x = agv.frame, agv.pred, agv.tape_x
        jpeg = to_jpeg(frame, pred, tape_x)
        if jpeg:
            self.image.value = jpeg
        cfg = agv.cfg
        self.gauge.value = gauge_svg(snap.get("speed_mps", 0.0), cfg["max_speed_mps"],
                                     snap.get("steer_deg", 0.0), cfg["max_steer_deg"],
                                     snap.get("distance_m", 0.0))
        self.status.value = (
            "<table style='font-size:12px'>"
            "<tr><td>모드</td><td><b>{mode}</b> / {method} ({source})</td></tr>"
            "<tr><td>상태</td><td>{state} · {message}</td></tr>"
            "<tr><td>모터 L/R</td><td>{left} / {right}</td></tr>"
            "<tr><td>예측 x,y,확신</td><td>{pred_x}, {pred_y}, {pred_conf}</td></tr>"
            "<tr><td>테이프 x</td><td>{tape_x}</td></tr>"
            "<tr><td>추론</td><td>{infer_ms} ms · {fps} fps</td></tr>"
            "<tr><td>모델</td><td>{model}</td></tr>"
            "<tr><td>로그</td><td style='font-size:10px'>{log_dir}</td></tr></table>"
        ).format(**dict({k: "-" for k in ("mode", "method", "source", "state", "left", "right",
                                           "pred_x", "pred_y", "pred_conf", "tape_x", "infer_ms", "fps")},
                        **snap))
        self.history.value = "\n".join(snap["history"])

    def show(self):
        display(self.root)

    def close(self):
        self._stop.set()
        folder = self.agv.close()
        self.status.value = "종료되었습니다. 로그: {}".format(folder)
        return folder
