# Jetson 기존 SW 분석과 CAN 연결 방안

> 2026-12-10, jetbot(172.30.1.28)에서 가져온 코드(`~/Source_impl`, `~/JETANK`, `~/jetbot/jetbot`, `~/gamepad_drive.py`)를 읽고 정리했습니다.
> 실행해 본 것이 아니라 코드를 읽은 결과이므로, "확인 필요" 항목은 실기에서 확인합니다.

## 1. 환경

| 항목 | 값 |
|---|---|
| JetPack / L4T | 4.5 / R32.5.0, 커널 4.9.201-tegra |
| Python | 3.6.9 (호스트) |
| 실행 위치 | Docker 컨테이너 `jetbot_jupyter` 안. 호스트 `~`가 컨테이너 `/workspace`로 보임 (`pjt08-drive.service`의 `docker exec` 기준) |
| 네트워크 | `wlan0`만 연결. CAN 인터페이스 없음 (USB2CAN 연결 전) |
| 장치 | `/dev/i2c-0~8`, `/dev/ttyTHS1`(로봇팔·카메라 틸트 서보), `/dev/ttyTHS2`, `/dev/video0` |
| 자동 실행 | `pjt08-drive.service`는 템플릿만 있고 설치하지 않음. 그 밖의 서비스는 목록에서 안 보임 (아래 7절로 다시 확인) |

## 2. 폴더 구성

| 경로 | 내용 | 마지막 수정 | 이번 프로젝트와의 관계 |
|---|---|---|---|
| `Source_impl/PJT08/` | **선 따라가기 (Road Following)**: 학습·추론·주행 | 11-15 | **연결 대상 1순위** |
| `Source_impl/PJT07/Collision_Avoidance/` | 장애물 분류기 (free/blocked, -14°, ResNet `best_model.pth` 218MB) | 11-13 | PJT08 `dual_view.py`에서 쓰다가 지금은 주석 처리 |
| `Source_impl/PJT07*/`, `PJT06/` | 이전 과제 노트북 (Road Following, Object Following, 수동 제어) | 10-30 ~ 11-06 | 참고용 |
| `JETANK/` | Waveshare 예제, `SCSCtrl`(시리얼 버스 서보 라이브러리) | 10-29 | 로봇팔·카메라 틸트 (#77) |
| `jetbot/jetbot/` | jetbot 라이브러리 (`Robot`, `Camera`) | 2021 | 모터 I2C 제어 위치 (#72) |
| `gamepad_drive.py` | 게임패드 수동 주행 | 10-30 | `MANUAL` 모드 연결 후보 |
| `Source_impl/core` | 151MB 코어 덤프 (root 소유) | — | 지워도 됨 |

## 3. PJT08 선 따라가기 구조

```mermaid
flowchart LR
    CAM["CSI 카메라<br>224×224, 틸트 +25°"] --> PRE["road.preprocess<br>96×96"]
    PRE --> NET["RoadNet (작은 CNN)<br>→ x, y, confidence"]
    CAM --> TAPE["line_check.tape_position<br>검은 테이프 x (영상처리)"]
    NET --> CTL["drive_core.Controller<br>상태 머신"]
    TAPE --> CTL
    CTL -- "(left, right) 0~0.45" --> ROBOT["jetbot.Robot.set_motors<br>I2C → PCA9685 0x60"]
```

- **실행**: `python3 main.py --drive [--recover] --seconds 60` (컨테이너 안, `/workspace/Source_impl/PJT08`)
- **모델 출력**: `x`, `y`는 화면 위 목표점(-1~1, x는 +가 오른쪽), `confidence`는 선이 보일 확률.
- **판단**: 모델 `x`와 영상처리 `tape_x`가 0.45 이내로 맞고 confidence ≥ 0.75일 때만 유효. 3프레임 연속 유효해야 출발.
- **명령 계산** (`motor_command`): 방위각 = atan2(x, max(0.45, 1-y)), 회전 = 0.19 × 방위각(±0.15 제한), 속도 = 0.30 - 0.06 × |방위각|, |x| ≥ 0.65이면 ×0.7 → `(속도+회전, 속도-회전)`
- **상태**: `WAITING → FOLLOW/SLOW → LOST → RECOVER(멈춤 0.3초·회전 0.3초 반복, 최대 10회) → STOPPED`
- **안전 장치**: 프레임 0.4초 이상 오래됨 또는 명령 0.4초 이상 없음 → `robot.stop()` 후 종료 (watchdog 스레드). 출력 합 0.5 이하, 복귀 회전 0.25 이하를 설정 검사로 강제.
- **로그**: `logs/headless-*/drive.csv`, 상태가 바뀔 때 사진

### 확인할 점

- **25° 모델이 있는지 확인해야 합니다.** `main.py`는 `model_current/road_best.pt`를 읽는데, 이번에는 `.pt`를 빼고 가져와서 있는지 모릅니다. 변경 기록상 25° 재수집·재학습 순서만 적혀 있습니다.
- **정지 표지판 인식은 없습니다.** #61은 표지판 검출기를 새로 만들어야 하고, 연결 부분(`StopSignHandler`)만 준비되어 있습니다.
- **장애물 분류기(PJT07)는 PJT08에서 꺼져 있습니다.** 이번 구조에서는 초음파 비상정지를 STM32가 하므로 꼭 필요하지는 않습니다.

## 4. 하드웨어를 건드리는 곳

| 대상 | 코드 | 버스 | CAN 구조에서 |
|---|---|---|---|
| 구동 모터 | `jetbot.Robot` → `Adafruit_MotorHAT(i2c_bus=1)` → PCA9685 0x60 | I2C-1 | **STM32로 넘김.** Jetson에서 `Robot()`을 만들면 안 됨 |
| 카메라 틸트 | `camera_settings.configure_camera()` → `TTLServo.servoAngleCtrl(5, 25, ...)` | `/dev/ttyTHS1` | 그대로 Jetson |
| 로봇팔 | `SCSCtrl.TTLServo` 서보 1~4 | `/dev/ttyTHS1` | 그대로 Jetson (#77) |
| OLED | jetbot 표시 서비스(있다면 `jetbot_display` 컨테이너) | I2C-1 | **꺼야 함** (#72) |
| 카메라 | `jetbot.Camera` (GStreamer, CSI) | — | 그대로 |

`Adafruit_MotorHAT`은 만들어질 때 PCA9685를 리셋하고 PWM 주파수를 다시 씁니다. STM32가 모터를 제어하는 중에 Jetson 쪽 코드가 `Robot()`을 한 번이라도 만들면 출력이 꼬입니다. PJT08의 `main.py`·`drive.py`·`dual_view.py`·`capture_course.py`, PJT07 노트북, `gamepad_drive.py`가 모두 `Robot()`을 만듭니다.

## 5. 연결 방안

### 5.1 모터 명령: `Robot()` → `CanRobot()` 교체 (권장)

PJT08 `Controller`는 이미 실기에서 조정한 값이 있으므로 그대로 두고, 모터를 움직이는 객체만 바꿉니다. `jetson/gateway_py/agv_can/robot.py`의 `CanRobot`은 `jetbot.Robot`과 같은 함수(`set_motors`, `stop`, `forward`, `left_motor.value` …)를 가지고, 값을 DRIVE_CMD로 바꿔 보냅니다.

```python
# main.py 변경 (두 줄)
from agv_can.robot import CanRobot          # 기존: from jetbot import Camera, Robot  → Camera만 남김
robot = CanRobot(channel="can0")            # 기존: robot = Robot()
...
robot.close()                               # finally 블록 끝
```

| jetbot 값 | DRIVE_CMD | STM32 출력 (왼/오) |
|---|---|---|
| `set_motors(0.30, 0.30)` 직진 | 출력 30, 조향 0 | 30 / 30 % |
| `set_motors(0.38, 0.22)` 오른쪽 | 출력 30, 조향 16 | 38 / 22 % |
| `set_motors(0.25, -0.25)` 복귀 회전 | 출력 0, 조향 50 | 25 / -25 % |
| `stop()` | 출력 0, 조향 0, **모드 유지** | 0 / 0 |

- 변환: 출력 = (왼+오)/2×100, 조향 = (왼-오)×100. 펌웨어 `DriveCtrl`(왼 = 출력+조향/2)과 정확히 맞습니다.
- 제한: 조향이 ±100에서 잘리므로 제자리 회전은 바퀴당 ±50%까지입니다. 펌웨어는 바퀴 출력을 80%로 제한합니다. PJT08 값(최대 0.45)은 모두 범위 안입니다.
- `stop()`은 STOP 모드를 보내지 않습니다. STOP은 STM32 비상정지 해제 명령이라, 장애물로 멈춘 뒤 PJT08이 선을 놓쳐 `stop()`을 불렀을 때 저절로 풀리면 안 되기 때문입니다. 해제는 `robot.release_estop()`으로 따로 합니다.
- 하트비트는 `CanRobot`이 만들 때부터 20ms마다 보냅니다. `main.py` 프로세스가 죽으면 하트비트가 끊겨 STM32가 200ms 안에 정지합니다.

### 5.2 STM32 상태를 PJT08에 알려 주기

지금 PJT08은 STM32가 비상정지한 것을 모르고 계속 명령을 냅니다. 모터는 STM32가 막으므로 위험하지는 않지만, 그동안 `Controller`가 `LOST → RECOVER → STOPPED`로 넘어가 버릴 수 있습니다. `main.py` 주행 루프에 다음 한 줄을 넣어, 비상정지 중에는 판단을 멈추게 합니다.

```python
if robot.blocked:            # STM32 비상정지 중이거나 응답 없음
    robot.stop()             # 출력 0, 모드 유지 (비상정지가 저절로 풀리지 않게)
    continue                 # Controller를 진행시키지 않음
```

### 5.3 그 밖의 기능

| 기능 | 기존 코드 | 연결 방법 |
|---|---|---|
| 선 따라가기 (#60) | PJT08 `main.py` + `Controller` | 5.1 그대로. 모드 `LANE_KEEP` |
| 게임패드 (#60 수동) | `gamepad_drive.py` | `Robot()` → `CanRobot(mode=DriveMode.MANUAL)`. `left_motor.value` 방식도 지원 |
| 표지판 정지 (#61) | 없음 | 검출기를 새로 만들고 `gw.request_stop()` 연결 (`StopSignHandler`) |
| 녹화 영상 시험 (#62) | `main.py`는 카메라 전용 | `--video` 입력을 추가하거나 `example_autodrive.py` 사용 |
| 로봇팔 (#77) | `SCSCtrl` | 그대로. 비상정지 시 팔 정지는 `gw.on_estop` 콜백에서 처리 |
| 주행 로그 (#64) | `logs/headless-*/drive.csv` (판단 기록) | CAN 로그는 `agv_logger.py`를 따로 실행. 두 로그를 시각으로 맞춰 봄 |

`agv_can.policy.AutoDriver`(제가 만든 판단 루프)는 PJT08 `Controller`와 역할이 겹칩니다. 실차에서는 조정이 끝난 PJT08 `Controller`를 쓰고, AutoDriver는 SIL 시험과 표지판·비상정지 해제 판단에만 씁니다.

## 6. 발견한 문제

| # | 문제 | 영향 | 담당 |
|---|---|---|---|
| 1 | **PCA9685 채널이 다를 가능성이 큽니다.** jetbot `motor.py`는 "Waveshare JetBot 보드에만 필요"하다며 **채널 0~3**(왼쪽 IN: 1·0, 오른쪽 IN: 2·3)에 PWM을 직접 씁니다. 펌웨어 `IoHwAb_Cfg.h`는 Adafruit 표준 **채널 8~13**(PWM 핀 + IN1/IN2)을 씁니다. | STM32에서 모터가 안 돌 수 있음 (#73) | moonsyu, 확인 필요 |
| 2 | jetbot은 앞으로 갈 때 IN 한쪽에 PWM, 다른 쪽에 0을 넣는 방식이고(`speed×16`, 최대 4080), 펌웨어는 방향 핀을 켜고 PWM 핀으로 속도를 냅니다. 1이 맞다면 펌웨어 구동 방식도 "IN 핀 PWM"으로 바꿔야 합니다. | #48, #73 | moonsyu |
| 3 | 여러 코드가 `Robot()`을 만들어 PCA9685를 리셋함 | STM32 출력 방해 | CAN 연결 후 `CanRobot`으로 교체 |
| 4 | 코드가 Docker 안에서 돎. `can0`이 컨테이너에서 보이려면 컨테이너가 호스트 네트워크를 써야 하고, 컨테이너에 `python-can`·`cantools`를 설치해야 함 | 게이트웨이 실행 위치 | jiminw00, 7절로 확인 |
| 5 | OLED 표시가 같은 I2C-1을 씀 | STM32의 I2C와 충돌 (#72) | 표시 서비스 중지 |
| 6 | `main.py`는 시작 후 3초 동안 모터 명령을 안 냄 → 그동안 게이트웨이가 출력 0을 송신 | 시작 직후 모터 0 (안전 쪽, 문제 아님) | — |

1번 근거: `jetbot/jetbot/motor.py`의 `_write_value()`에서 `self._driver._pwm.setPWM(self._ina, 0, speed*16)`과 주석 "The two lines below are required for the Waveshare JetBot Board only". 실기에서 궤도를 띄우고 채널 0~3과 8~13에 각각 PWM을 넣어 어느 쪽이 도는지 확인합니다.

## 7. 추가로 확인할 명령

```powershell
ssh jetbot@172.30.1.28 "docker ps -a --format '{{.Names}} {{.Status}} {{.Image}}'; docker inspect jetbot_jupyter --format 'net={{.HostConfig.NetworkMode}} privileged={{.HostConfig.Privileged}} restart={{.HostConfig.RestartPolicy.Name}} mounts={{range .Mounts}}{{.Source}}:{{.Destination}} {{end}}'; ls -la ~/Source_impl/PJT08/model_current 2>&1; docker exec jetbot_jupyter python3 -c 'import torch,cv2;print(torch.__version__,cv2.__version__)'; docker exec jetbot_jupyter python3 -m pip list 2>/dev/null | grep -iE 'can|jetbot|adafruit|traitlets'; lsmod | grep -iE 'can|gs_usb'" | Out-File -Encoding utf8 "D:\SSAFY\CAN통신프로젝트\jetbot_info4.txt"
```

| 확인 | 기대값 | 다르면 |
|---|---|---|
| `jetbot_jupyter` 네트워크 | `net=host` | 컨테이너에서 `can0`이 안 보임 → 게이트웨이를 호스트에서 돌리고 Unix 소켓으로 연결(README F12 2차 구조) |
| `model_current/road_best.pt` | 있음 | 25° 데이터 수집·학습부터 |
| 컨테이너 `python-can` | 없음 (설치 필요) | `docker exec jetbot_jupyter pip3 install python-can==3.3.4 cantools==37.2.0` |
| `gs_usb`·`can` 커널 모듈 | USB2CAN 꽂은 뒤 보여야 함 | #30 |
