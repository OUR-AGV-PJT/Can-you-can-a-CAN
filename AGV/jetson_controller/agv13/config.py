"""설정 파일(config.json) 로드와 안전 한계 검사."""
import json
import math
import os

CODE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TILT_MIN, TILT_MAX = -40, 25          # JETANK 카메라 서보 안전 범위 (PJT08 실측)
METHODS = ("hybrid", "model", "opencv")


def load_config(path=None):
    path = path or os.path.join(CODE_DIR, "config.json")
    with open(path, encoding="utf-8") as handle:
        cfg = json.load(handle)
    for key, value in cfg.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(value) or value < 0:
                raise ValueError("잘못된 설정값: {}={}".format(key, value))
    if not TILT_MIN <= cfg["camera_angle"] <= TILT_MAX:
        raise ValueError("camera_angle은 {}~{} 범위여야 합니다.".format(TILT_MIN, TILT_MAX))
    if cfg["auto_method"] not in METHODS:
        raise ValueError("auto_method는 {} 중 하나여야 합니다.".format(METHODS))
    if cfg["motor_limit"] > 0.5:
        raise ValueError("motor_limit은 0.5를 넘을 수 없습니다 (PJT08 안전 기준).")
    if cfg["base_speed"] + cfg["steer_limit"] > cfg["motor_limit"]:
        raise ValueError("base_speed + steer_limit이 motor_limit을 넘습니다.")
    if cfg["frame_timeout"] > 0.4 or cfg["prediction_timeout"] > 0.4:
        raise ValueError("타임아웃은 0.4초를 넘을 수 없습니다 (PJT08 워치독 기준).")
    for key in ("checkpoint", "log_dir"):
        if not os.path.isabs(cfg[key]):
            cfg[key] = os.path.join(CODE_DIR, cfg[key])
    return cfg
