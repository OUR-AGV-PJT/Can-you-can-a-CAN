# Jetson 소프트웨어

Jetson Nano(중앙 컴퓨터)에서 돌아가는 CAN 게이트웨이, 주행 명령 변환, 상태 표시, 주행 로그 저장입니다.
README F11·F12 1차(python-can), WBS #37·#38·#60~#65에 해당합니다.

| 폴더·파일 | 내용 | WBS |
|---|---|---|
| `gateway_py/agv_can/gateway.py` | 하트비트·DRIVE_CMD 20ms 송신, STOP_REQUEST, STM32 상태 수신 | #37 |
| `gateway_py/agv_can/state.py` | 수신 상태 보관, 값 유효성(나이), 롤링 카운터 손실·반복 집계 | #37, #63 |
| `gateway_py/agv_can/policy.py` | 선 위치 → 목표 출력·조향량, 정지 표지판 → STOP_REQUEST, 비상정지 해제 판단 | #60, #61 |
| `gateway_py/agv_can/robot.py` | `jetbot.Robot`과 같은 함수를 가진 CAN 로봇 (기존 PJT08·게임패드 코드 연결) | #60 |
| `gateway_py/agv_can/status.py` | 수신 상태 표시 (듣기만 함) | #63 |
| `gateway_py/example_autodrive.py` | 기존 인식 코드와 잇는 예시 (녹화 영상·카메라) | #60~#62 |
| `logger/agv_logger.py` | 별도 프로세스 로거, candump -L 형식, 파일 나누기·용량 상한 | #64, #65 |
| `logger/cycle_stats.py` | 로그의 메시지별 송신 주기 통계 | #65 |
| `tests/` | 단위 시험(pytest), 펌웨어 SIL 왕복 시험, 하트비트 주기 측정 | #38, #65 |
| `driver/`, `gateway_c/` | `/dev/agv` 커널 모듈(F14, 선택), 2차 C 데몬 — 아직 없음 | #16~#23 |

---

## 1. 설치

```bash
# Jetson Nano (JetPack 4.5, Python 3.6)
pip3 install -r jetson/requirements.txt      # python-can 3.3.4, cantools 37.2.0

# PC (Python 3.8 이상)
pip install python-can cantools pytest
```

- 코드는 Python 3.6 문법만 씁니다(CI에서 vermin으로 검사). python-can 3.3과 4.x 모두에서 시험했습니다.
- DBC는 저장소의 `can/control.dbc`를 자동으로 찾습니다. 다른 위치면 `AGV_DBC=경로`로 지정합니다.
- 명령은 모두 저장소 루트에서 실행하고, 게이트웨이 패키지를 쓰려면 `PYTHONPATH=jetson/gateway_py`를 붙입니다.

## 2. 구조

```mermaid
flowchart LR
    CAM["카메라 인식<br>(기존 코드)"] -- "Perception<br>선 위치·표지판" --> AD["AutoDriver<br>policy.py"]
    AD -- "set_drive()<br>request_stop()" --> GW["CanGateway<br>gateway.py"]
    GW -- "0x080 하트비트 20ms<br>0x100 DRIVE_CMD 20ms<br>0x110 STOP_REQUEST" --> BUS(["can0 / vcan0"])
    BUS -- "0x010 0x200 0x220 0x300 0x400" --> GW
    GW -- "state" --> AD
    BUS --> LOG["agv_logger.py<br>(별도 프로세스)"] --> FILE["~/agv_logs/*.log"]
    BUS --> ST["agv_can.status<br>(듣기만)"]
```

- 게이트웨이는 송신·수신 스레드를 따로 두고, 판단 로직은 `set_drive()`만 부릅니다. 송신 주기는 판단 속도와 무관하게 20ms입니다.
- 로거는 다른 프로세스라 디스크가 느려져도 하트비트가 밀리지 않습니다(측정: `docs/results/sil/2026-12-10_hb_jitter.md`).

## 3. 게이트웨이 사용

```python
from agv_can import CanGateway, DriveMode, StopReason

gw = CanGateway(channel="can0")                 # SIL은 vcan0
gw.start()
gw.set_drive(30, -10, DriveMode.LANE_KEEP)      # 출력 30%, 왼쪽 10%. 판단 주기마다 호출
gw.request_stop(StopReason.STOP_SIGN)           # 정지 요청 (바뀔 때만 송신)
gw.release_stop()
gw.stop_drive()                                 # STOP = 비상정지 해제 명령

gw.state.motor()            # (왼쪽, 오른쪽) %, 없거나 오래되면 None
gw.state.estop()            # (활성, 원인)
gw.state.front_distance_mm()  # 0(측정 실패)이면 None
gw.state.ecu_state()        # EcuState, ECU_STATUS가 300ms 끊기면 None
gw.state.ready_to_drive()   # NORMAL이고 비상정지 아님
gw.tx_stats.as_dict()       # 송신 주기, 시간 초과·값 잘림 횟수, 판단 호출 간격 최댓값(cmd_gap_max_ms)
gw.stop()
```

### 안전 동작

| 상황 | 게이트웨이 동작 | STM32 동작 |
|---|---|---|
| 판단 로직이 0.3초 동안 `set_drive()`를 안 부름 | DRIVE_CMD 출력·조향 0, JetsonState DEGRADED (모드는 유지) | 모터 0. 비상정지 중이었다면 그대로 유지 |
| 게이트웨이 프로세스가 멈춤 | 하트비트 끊김 | 200ms 뒤 ESTOP(HEARTBEAT_TIMEOUT) |
| ECU_STATUS가 300ms 끊김 | `on_stm32_link(False)` 콜백, AutoDriver는 STOP 송신 | (응답 없음) |
| 명령 값이 ±100을 넘음 | ±100으로 잘라 송신, `tx_stats.clamped`에 세고 5초마다 경고 | — |
| 같은 프로세스에서 `jetbot.Robot()`·`Adafruit_MotorHAT` 생성 | `CanRobot`이 막아 `MotorHatBlocked` 오류 | PCA9685 리셋 방지 |
| 다른 프로세스가 `/dev/i2c-1`을 열고 있음 | `CanRobot` 시작 때 경고 (pid, 명령줄) | I2C 충돌 위험 (#72) |
| `gw.stop()` | STOP 3번 보내고 송신 중단 | 하트비트 끊김으로 정지 유지 |

### AI 쪽을 바꿀 때 확인할 것

- 모델이 느려져 판단 간격이 길어지면 `gw.tx_stats.cmd_gap_max_ms`가 커집니다. 0.3초(CanRobot은 0.4초)를 넘으면 게이트웨이가 출력 0을 보내 차가 가다 서다 합니다. `CanRobot(cmd_timeout=...)`으로 늘리되 STM32 하트비트 기준 200ms와는 별개입니다.
- 새 제어기가 더 큰 출력·급회전을 내면 `tx_stats.clamped`가 늘어납니다. 제자리 회전은 바퀴당 ±50%, 바퀴 출력은 펌웨어에서 80%가 한계입니다.
- 무거운 모델로 바꾼 뒤에는 `jetson/tests/hb_jitter.py`를 실제 인식과 함께 다시 돌려 하트비트 주기를 확인합니다.

### 비상정지 뒤 재출발 (AutoDriver)

STM32는 원인이 해소되고 **STOP 명령**이 와야 비상정지를 풉니다(README 5.3). AutoDriver는 원인에 따라 해제 명령을 보낼지 정합니다.

| 원인 | 기본 동작 |
|---|---|
| `STOP_REQUEST` (Jetson 자신의 표지판 정지) | 요청을 풀면 스스로 STOP을 보내 해제하고 재출발 |
| `OBSTACLE`, `HEARTBEAT_TIMEOUT`, `TILT`, `COLLISION` | 출력 0으로 비상정지를 유지. 운용자가 `driver.release()`를 불러야 재출발 |

자동 해제할 원인은 `AutoDriver(..., auto_release=(EstopCause.STOP_REQUEST, EstopCause.OBSTACLE))`처럼 바꿀 수 있습니다.

### 인식 결과 연결 (#60, #61)

```python
from agv_can import AutoDriver, Perception, offset_from_pixel

driver = AutoDriver(gw)                         # LineFollowPolicy + StopSignHandler 기본값
p = Perception(line_found=cx is not None, line_offset=offset_from_pixel(cx, width), stop_sign=sign)
speed, steer, mode = driver.step(p)             # 프레임마다
```

| 항목 | 기본값 | 의미 |
|---|---|---|
| `base_speed` / `min_speed` | 40 / 15 % | 직선 출력 / 곡선에서 줄일 수 있는 하한 |
| `kp`, `kd`, `ka` | 70, 8, 0.8 | 조향 = kp·선 위치 + kd·변화율 + ka·선 기울기(도) |
| `max_steer` | 80 % | 조향 상한 |
| `lost_hold_s` / `lost_speed` | 0.3초 / 15 % | 선을 잠깐 놓치면 마지막 조향으로 천천히, 넘으면 정지 |
| `slow_dist_mm` / `stop_dist_mm` | 500 / 200 mm | 앞 물체가 가까우면 미리 감속 (STM32 비상정지 150mm보다 먼저) |
| `confirm_frames` / `hold_s` / `cooldown_s` | 3프레임 / 3초 / 5초 | 표지판 연속 인식 수 / 정지 시간 / 지나가는 동안 무시 |

값은 실차 시험(#76)에서 조정합니다. 기존 인식 코드는 `example_autodrive.py`의 `detect_line()`, `detect_stop_sign()`만 바꾸면 됩니다.

실차에서는 이미 조정된 PJT08 `Controller`를 그대로 쓰고 `jetbot.Robot()`만 `CanRobot()`으로 바꾸는 방법을 권장합니다. 분석과 변경 방법은 [docs/JETSON-EXISTING-SW.md](../docs/JETSON-EXISTING-SW.md)에 있습니다.

## 4. 명령줄 도구

```bash
export PYTHONPATH=jetson/gateway_py

# 수동 주행 명령 (Ctrl+C까지, 1초마다 상태 출력)
python3 -m agv_can drive --speed 30 --steer 0 --mode LANE_KEEP
python3 -m agv_can drive --speed 30 --stop-after 2 --release-after 5 --duration 8   # 정지 요청 → 해제

# 수신 상태 표시 (송신 안 함, 게이트웨이와 함께 실행 가능)
python3 -m agv_can.status -c can0
python3 -m agv_can.status --once

# 주행 로그 저장 (별도 프로세스)
python3 jetson/logger/agv_logger.py -c can0 --dir ~/agv_logs --max-file-mb 10 --max-total-mb 500
python3 jetson/logger/cycle_stats.py ~/agv_logs/agv_*.log --markdown
python3 -m cantools decode can/control.dbc < ~/agv_logs/agv_20261210_101500_001.log
```

## 5. 시험

```bash
# 단위 시험 (vcan·하드웨어 불필요, python-can virtual 버스)
python3 -m pytest -q jetson/tests

# 펌웨어 SIL과 왕복 시험 (vcan0 + ecu_sim 필요)
firmware/Test/sil/setup_vcan.sh
(cd firmware && cmake --preset sil && cmake --build --preset sil)
python3 jetson/tests/sil_gateway.py                      # → docs/results/sil/<날짜>_gateway.md

# 하트비트 주기 측정 (#65)
python3 jetson/tests/hb_jitter.py --seconds 10 --fsync --flush-sec 0.05 --cpu 4 --disk
```

| 시험 | 내용 | 결과 |
|---|---|---|
| 단위 시험 36개 | 송신 주기·카운터, 값 자르기, 명령 시간 초과, 정지 요청, 상태 해석, 링크 끊김, LOG_DATA, 선 따라가기, 표지판, 해제 판단, 로거 | 통과 (python-can 4.6 / 3.3.4) |
| SIL G1~G6 | 정상 주행, 표지판 정지·자동 재출발, 장애물, 판단 멈춤(+그 사이 장애물), 하트비트 끊김, STM32 재시작 | 결과: `docs/results/sil/*_gateway.md` |
| 하트비트 주기 | 로거 fsync + CPU 전체 + 디스크 부하에서 최대 28ms (기준 200ms) | `docs/results/sil/2026-12-10_hb_jitter.md` |

CI: `.github/workflows/jetson-ci.yml` (단위 시험 2종, Python 3.6 문법, SIL 왕복, 주기 측정)

## 6. 남은 일

- #62: 녹화 영상으로 `example_autodrive.py --video` 실행, 기존 인식 코드 연결
- #30·#41: 실물에서는 `-c can0`만 바꾸면 됩니다. `ip link set can0 up type can bitrate 500000` 먼저
- #65: Jetson Nano 실기에서 `hb_jitter.py`를 실제 인식 코드와 함께 다시 측정
- LOG_DATA(0x400): 게이트웨이 수신·묶음 처리는 준비됨. 펌웨어 LogMgr이 생기면 `on_log_batch`로 받아 파일로 남기면 됩니다
- F14 `/dev/agv`(선택), 2차 C 데몬
