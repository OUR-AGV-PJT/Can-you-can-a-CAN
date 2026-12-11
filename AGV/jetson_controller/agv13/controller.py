"""AGV 원격 제어 코어 (F1301~F1305).

스레드 구성 (F1302 비동기 제어)
- camera 콜백        : 최신 프레임과 수신 시각만 저장합니다.
- inference 스레드   : 프로그램 시작부터 계속 돌며 RoadNet·OpenCV로 예측합니다.
                       자동 모드일 때만 그 결과를 모터에 적용합니다.
                       → 모델은 시작할 때 한 번만 로드하고, 모드 전환은 '적용 여부'만 바꿉니다 (F1303).
- control 스레드     : 20Hz로 수동 명령 만료, 프레임·예측 끊김 감시(워치독), 계기판 계산, 로그 기록을 합니다.
- logger 스레드      : telemetry.py SessionLogger가 파일 쓰기를 전담합니다 (F1304).
GUI(ipywidgets)는 버튼 콜백에서 이 클래스의 메서드만 호출하므로, 추론이 도는 중에도 바로 모드를 바꿀 수 있습니다.
"""
import threading
import time

from .config import METHODS, load_config
from .hardware import JetankHardware, MockHardware
from .perception import stripe_position, try_load_model
from .pilot import Pilot
from .telemetry import CommandLog, Dashboard, SessionLogger, finite_or_blank, now_text

MANUAL, AUTO = "MANUAL", "AUTO"

# 수동 명령 → (좌, 우) 방향 부호. 속도 크기는 슬라이더 값을 곱합니다.
DIRECTIONS = {
    "go": (1, 1), "back": (-1, -1), "left": (-1, 1), "right": (1, -1),
    "go_left": (0.5, 1), "go_right": (1, 0.5),
}


class AgvController(object):
    def __init__(self, cfg=None, hardware="auto", load_model=True):
        self.cfg = cfg or load_config()
        self.hw = self._make_hardware(hardware)
        self.lock = threading.RLock()          # 모터·상태 공유 자원 보호
        self.closed = threading.Event()

        # 공유 상태
        self.mode = MANUAL
        self.method = self.cfg["auto_method"]
        self.estop = False
        self.manual_speed = self.cfg["manual_speed"]
        self.manual_turn = self.cfg["manual_turn"]
        self.pulse = self.cfg["manual_pulse"]
        self.manual_cmd = (0.0, 0.0)
        self.manual_until = 0.0
        self.motors = (0.0, 0.0)
        self.frame = None
        self.frame_time = 0.0
        self.pred = None                       # (x, y, conf)
        self.tape_x = None
        self.pred_time = 0.0
        self.infer_ms = 0.0
        self.fps = 0.0
        self.message = "준비"
        self.dash_values = {"speed_mps": 0.0, "steer": 0.0, "steer_deg": 0.0, "distance_m": 0.0}

        # 모델 사전 로드 (F1303): 자동 모드 전환 시 로드 지연이 없도록 생성자에서 끝냅니다.
        self.model, self.model_msg = (try_load_model(self.cfg["checkpoint"]) if load_model
                                      else (None, "모델 로드 생략"))
        if self.model is None and self.method != "opencv":
            self.method = "opencv"
        self.pilot = Pilot(self.cfg)
        self.dashboard = Dashboard(self.cfg)
        self.commands = CommandLog(self.cfg["history_size"])
        self.logger = SessionLogger(self.cfg["log_dir"])
        self.logger.event("start", hardware=self.hw.name, model=self.model_msg, method=self.method)

        self.hw.stop()
        self.hw.start_camera(self._on_frame)
        self.threads = [threading.Thread(target=self._inference_loop, name="inference", daemon=True),
                        threading.Thread(target=self._control_loop, name="control", daemon=True)]
        for thread in self.threads:
            thread.start()

    # ------------------------------------------------------------------ 생성
    def _make_hardware(self, hardware):
        if hardware not in ("auto", "mock", "jetank"):
            raise ValueError(hardware)
        if hardware == "mock":
            return MockHardware(self.cfg)
        if hardware == "jetank":
            return JetankHardware(self.cfg)
        try:
            return JetankHardware(self.cfg)
        except ImportError:
            print("jetbot 라이브러리가 없어 모의 하드웨어로 실행합니다.")
            return MockHardware(self.cfg)

    # ------------------------------------------------------------------ 카메라
    def _on_frame(self, frame):
        with self.lock:
            self.frame = frame
            self.frame_time = time.monotonic()

    def latest_frame(self):
        with self.lock:
            return self.frame

    # ------------------------------------------------------------------ 모터
    def _apply(self, left, right):
        limit = self.cfg["motor_limit"]
        left = max(-limit, min(limit, left))
        right = max(-limit, min(limit, right))
        with self.lock:
            if self.estop:
                left = right = 0.0
            if (left, right) != self.motors:
                if left == 0.0 and right == 0.0:
                    self.hw.stop()
                else:
                    self.hw.set_motors(left, right)
                self.motors = (left, right)

    # ------------------------------------------------------------------ GUI에서 호출하는 명령
    def set_mode(self, mode):
        """모드 전환. 추론 스레드는 멈추지 않고, 결과 적용 여부만 바뀝니다."""
        if mode not in (MANUAL, AUTO):
            raise ValueError(mode)
        with self.lock:
            if mode == self.mode:
                return
            self.mode = mode
            self.manual_until = 0.0
            self.pilot.reset()
        self._apply(0.0, 0.0)
        data = self.commands.add("mode_" + mode.lower(), self.method)
        self.logger.event("mode", mode=mode, method=self.method)
        self.message = "{} 모드".format("자동" if mode == AUTO else "수동")
        self.commands.finish(data)

    def set_method(self, method):
        if method not in METHODS:
            raise ValueError(method)
        if method != "opencv" and self.model is None:
            self.message = "모델이 없어 OpenCV 방식만 쓸 수 있습니다."
            return False
        with self.lock:
            self.method = method
            self.pilot.reset()
        self.logger.event("method", method=method)
        return True

    def manual(self, direction):
        """수동 명령: pulse초 동안만 움직이고 control 스레드가 자동으로 멈춥니다 (안전)."""
        if direction == "stop":
            return self.stop_motion()
        sign = DIRECTIONS[direction]
        with self.lock:
            if self.mode != MANUAL:
                self.message = "자동 모드에서는 수동 버튼이 무시됩니다."
                return None
            if self.estop:
                self.message = "비상정지 상태입니다. 해제 후 조작하세요."
                return None
            mag = self.manual_turn if direction in ("left", "right") else self.manual_speed
            self.manual_cmd = (sign[0] * mag, sign[1] * mag)
            self.manual_until = time.monotonic() + self.pulse
        data = self.commands.add(direction, int(round(mag * 100)))
        self.logger.event("command", **data)
        self._apply(*self.manual_cmd)
        self.message = "수동: {}".format(direction)
        return data

    def stop_motion(self):
        with self.lock:
            self.manual_until = 0.0
        self._apply(0.0, 0.0)
        data = self.commands.add("stop", 0, 0)
        self.logger.event("command", **data)
        self.message = "정지"
        return data

    def emergency(self, on=True):
        with self.lock:
            self.estop = on
            self.manual_until = 0.0
        if on:
            self.hw.stop()
            with self.lock:
                self.motors = (0.0, 0.0)
        self.commands.add("estop_on" if on else "estop_off", 0, 0)
        self.logger.event("estop", on=on)
        self.message = "비상정지" if on else "비상정지 해제"

    def set_speed(self, value):
        self.manual_speed = min(float(value), self.cfg["motor_limit"])

    def set_turn(self, value):
        self.manual_turn = min(float(value), self.cfg["motor_limit"])

    def set_pulse(self, value):
        self.pulse = max(0.1, min(float(value), 3.0))

    # ------------------------------------------------------------------ 스레드
    def _inference_loop(self):
        processed = 0.0
        count, window = 0, time.monotonic()
        while not self.closed.wait(0.005):
            with self.lock:
                frame, captured = self.frame, self.frame_time
            if frame is None or captured == processed:
                continue
            processed = captured
            start = time.monotonic()
            pred = None
            if self.model is not None:   # 수동 모드에서도 예측값을 계속 계산·기록합니다.
                try:
                    pred = self.model.predict(frame)
                except Exception as error:
                    self.logger.event("error", where="model", detail=str(error))
            tape_x = stripe_position(frame)
            done = time.monotonic()
            count += 1
            if done - window >= 1.0:
                self.fps, count, window = count / (done - window), 0, done
            with self.lock:
                self.pred, self.tape_x, self.pred_time = pred, tape_x, done
                self.infer_ms = (done - start) * 1000
                auto = self.mode == AUTO and not self.estop
                method = self.method
            if auto:
                left, right, _source = self.pilot.decide(method, pred, tape_x)
                self._apply(left, right)

    def _control_loop(self):
        period = 1.0 / self.cfg["control_hz"]
        while not self.closed.wait(period):
            now = time.monotonic()
            with self.lock:
                mode, motors = self.mode, self.motors
                stale_frame = now - self.frame_time > self.cfg["frame_timeout"]
                stale_pred = now - self.pred_time > self.cfg["prediction_timeout"]
                manual_expired = mode == MANUAL and self.manual_until and now >= self.manual_until
            # 워치독: 자동 모드에서 영상·예측이 끊기면 즉시 정지
            if mode == AUTO and any(motors) and (stale_frame or stale_pred):
                self._apply(0.0, 0.0)
                self.pilot.reset()
                self.message = "영상/예측 끊김으로 정지"
                self.logger.event("watchdog", frame=stale_frame, prediction=stale_pred)
            # 수동 명령은 pulse 시간이 지나면 자동 정지
            if manual_expired:
                with self.lock:
                    self.manual_until = 0.0
                self._apply(0.0, 0.0)
            self._record(now)

    def _record(self, now):
        with self.lock:
            left, right = self.motors
            pred, tape_x = self.pred, self.tape_x
            row = {"mode": self.mode, "method": self.method, "source": self.pilot.source,
                   "state": self.pilot.state if self.mode == AUTO else "MANUAL",
                   "infer_ms": round(self.infer_ms, 1), "fps": round(self.fps, 1)}
        self.dash_values = self.dashboard.update(left, right, now)
        row.update(self.dash_values)
        row.update({"time": now_text(), "left": round(left, 3), "right": round(right, 3),
                    "pred_x": finite_or_blank(pred[0]) if pred else "",
                    "pred_y": finite_or_blank(pred[1]) if pred else "",
                    "pred_conf": finite_or_blank(pred[2]) if pred else "",
                    "tape_x": finite_or_blank(tape_x)})
        self.last_row = row
        self.logger.telemetry(row)

    # ------------------------------------------------------------------ 상태·종료
    def snapshot(self):
        """GUI 표시용 상태 사본."""
        row = getattr(self, "last_row", {})
        return dict(row, message=self.message, estop=self.estop, model=self.model_msg,
                    log_dir=self.logger.folder, history=self.commands.lines())

    def close(self):
        if self.closed.is_set():
            return None
        self.closed.set()
        for thread in self.threads:
            thread.join(1.0)
        try:
            self.hw.stop()
        finally:
            self.hw.stop_camera()
        folder = self.logger.close({"hardware": self.hw.name, "model": self.model_msg,
                                    "distance_m": self.dash_values["distance_m"]})
        return folder
