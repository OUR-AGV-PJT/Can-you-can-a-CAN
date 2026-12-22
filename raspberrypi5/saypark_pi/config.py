"""설정 읽기 (config.json, 환경변수)

우선순위: 명령줄 > 환경변수(SAYPARK_BROKER, OLLAMA_HOST, LLM_MODEL, LLM_REMOTE_HOST) > config.json > 기본값
config.example.json을 config.json으로 복사해 Pi 5에 맞게 고칩니다.
"""
import copy
import json
import os

DEFAULTS = {
    "broker": {"host": "192.168.0.10", "port": 1883},       # Jetson의 Wi-Fi 주소 (mosquitto)
    "llm": {"enabled": True, "host": "http://127.0.0.1:11434", "model": "agv-qwen3",
            "timeout_s": 15, "num_predict": 64,
            # 원격 LLM 서버 (#128). remote_host가 null·""이면 원격을 쓰지 않고 로컬만 부릅니다.
            "remote_host": None, "remote_model": None,     # remote_model이 null이면 model과 같은 이름
            "remote_timeout_s": 3,                         # 이 시간 안에 답이 없으면 로컬로 전환
            "remote_fail_threshold": 2, "remote_cooldown_s": 30},   # 연속 2번 실패하면 30초 동안 원격 건너뜀
    "stt": {"engine": "whisper.cpp", "binary": "whisper-cli", "model": "~/whisper.cpp/models/ggml-base.bin",
            "language": "ko", "threads": 4},
    "audio": {"mic_device": "default", "speaker_device": "default", "max_record_s": 8},
    "tts": {"engine": "espeak-ng", "voice": "ko", "speed": 165},
    # Pi 카메라는 차량 뒤에 달아 뒤쪽 바닥을 봄. 칸은 색 6종으로 구분(목표도 색).
    # slot_colors는 하위 호환용 칸 번호 → 색 (SLOT_STATUS.slot, "3번 칸에 주차해")
    "vision": {"enabled": True, "source": "picamera2", "width": 640, "height": 480,
               "roi_top": 0.3, "min_area_ratio": 0.01, "full_area_ratio": 0.08,
               "slot_colors": {"1": "red", "2": "blue", "3": "green", "4": "yellow", "5": "orange", "6": "purple"},
               "detector": "model",     # "model"(AI 모델, 6색) 또는 "hsv"(예전 색 범위, 보라 없음)
               "rotate180": False,      # 카메라를 거꾸로 달았으면 True
               "hsv_ranges": None},
    "ptt": {"gpio_pin": None},      # 버튼 GPIO 번호 (BCM). None이면 Enter 키
    # 웹 연결 (run --web). 서비스 계정 키는 저장소 밖에 둡니다.
    "web": {"key_path": "~/firebase-key.json", "project": None, "max_age_s": 5},
}


def merge(base, extra):
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path=None, env=None):
    env = os.environ if env is None else env
    cfg = copy.deepcopy(DEFAULTS)
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            cfg = merge(cfg, json.load(f))
    if env.get("SAYPARK_BROKER"):
        host, _, port = env["SAYPARK_BROKER"].partition(":")
        cfg["broker"]["host"] = host
        if port:
            cfg["broker"]["port"] = int(port)
    if env.get("OLLAMA_HOST"):
        cfg["llm"]["host"] = env["OLLAMA_HOST"]
    if env.get("LLM_MODEL"):
        cfg["llm"]["model"] = env["LLM_MODEL"]
    if env.get("LLM_REMOTE_HOST"):
        cfg["llm"]["remote_host"] = env["LLM_REMOTE_HOST"]
    cfg["stt"]["model"] = os.path.expanduser(cfg["stt"]["model"])
    return cfg
