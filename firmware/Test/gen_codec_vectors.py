"""DBC 시험 벡터 생성: Python cantools로 인코딩한 결과를 C 헤더로 저장 (#46)

사용: python firmware/Test/gen_codec_vectors.py
결과: firmware/Test/codec_vectors.h (test_codec.c가 C 생성 코드 결과와 비교)
"""
from pathlib import Path

import cantools

ROOT = Path(__file__).resolve().parents[2]
DBC = ROOT / "can" / "control.dbc"
OUT = Path(__file__).resolve().parent / "codec_vectors.h"

# 메시지별 시험 값 (경계값 포함)
CASES = {
    "ESTOP_STATUS": [
        {"EstopActive": 0, "EstopCause": 0, "EstopCounter": 0},
        {"EstopActive": 1, "EstopCause": 5, "EstopCounter": 15},
    ],
    "JETSON_HEARTBEAT": [
        {"HbCounter": 0, "JetsonState": 0},
        {"HbCounter": 15, "JetsonState": 3},
    ],
    "DRIVE_CMD": [
        {"TargetSpeed": 50, "Steering": -20, "DriveMode": 2, "DriveCounter": 7},
        {"TargetSpeed": -100, "Steering": 100, "DriveMode": 3, "DriveCounter": 15},
    ],
    "STOP_REQUEST": [
        {"StopRequest": 1, "StopReason": 3, "StopCounter": 9},
    ],
    "MOTOR_STATUS": [
        {"MotorLeft": -100, "MotorRight": 100, "MotorCounter": 15},
    ],
    "SENSOR_STATUS": [
        {"FrontDistance": 4000, "Roll": -180.0, "Pitch": 180.0, "SensorCounter": 1},
        {"FrontDistance": 123, "Roll": 12.3, "Pitch": -0.1, "SensorCounter": 0},
    ],
    "ECU_STATUS": [
        {"EcuState": 3, "EcuCounter": 15, "ActiveDtcCount": 255},
    ],
    "LOG_DATA": [
        {"LogSeq": 255, "LogAge": 65535, "LogMotorLeft": -100, "LogMotorRight": 100,
         "LogFrontDistance": 4000, "LogEstopActive": 1, "LogHbLost": 1, "LogLast": 1},
    ],
}


def main():
    db = cantools.database.load_file(DBC, strict=True)
    lines = [
        "/* 자동 생성 파일: gen_codec_vectors.py (Python cantools 인코딩 결과) — 직접 수정 금지 */",
        "#ifndef CODEC_VECTORS_H",
        "#define CODEC_VECTORS_H",
        "",
    ]
    for name, cases in CASES.items():
        msg = db.get_message_by_name(name)
        for i, signals in enumerate(cases):
            raw = msg.encode(signals, scaling=True, strict=True)
            data = ", ".join(f"0x{b:02X}u" for b in raw)
            lines.append(f"// {name} #{i}: {signals}")
            lines.append(f"#define VEC_{name}_{i} {{ {data} }}")
    lines += ["", "#endif /* CODEC_VECTORS_H */", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"generated {OUT}")


if __name__ == "__main__":
    main()
