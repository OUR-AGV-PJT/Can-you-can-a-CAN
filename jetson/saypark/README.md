# Jetson SayPark 브리지 (Pi 5 ↔ CAN)

Raspberry Pi 5([raspberrypi5/](../../raspberrypi5/README.md))와 Wi-Fi(MQTT)로 주고받고, Pi 5의 정지 요청과 **뒤 카메라 후진 주차** 판단을 기존 CAN 게이트웨이(`agv_can.CanGateway`, PR #90)와 주행 루프에 넘기는 코드입니다. CAN 버스·DBC·STM32 펌웨어는 바꾸지 않습니다.

> 2026-12-21 설계 변경: Pi 카메라를 차량 뒤에 달아 뒤쪽 바닥을 봅니다. "주황색 칸에 주차해" → 선 따라 전진 탐색 → 뒤 카메라에 주황 칸이 잡히면 정지 → 잠깐 멈춘 뒤 조향 없이 천천히 후진 → 후진 중 보이던 칸이 차체 밑으로 들어가 더 이상 보이지 않으면 주차 완료.

| 파일 | 내용 | WBS |
|---|---|---|
| `saypark_bridge/bridge.py` | MQTT 수신 → Navigator → `request_stop`/`release_stop`, 주행 루프용 `poll_drive_override()`, Pi 하트비트 감시, NAV_STATUS 100ms 송신 | #106, #119 |
| `saypark_bridge/navigator.py` | 후진 주차 상태기계(SEARCH → FOUND → REVERSING → PARKED / PARK_FAILED)와 보호 장치, 피할 칸 정지, 탐색 제한 시간, 오래된 칸 정보 무시 | #110, #115 |
| `saypark_bridge/protocol.py` | 메시지 정의. `raspberrypi5/saypark_pi/protocol.py`와 같은 파일 | |
| `saypark_bridge/mqtt_link.py` | MQTT 연결. `raspberrypi5/saypark_pi/mqtt_link.py`와 같은 파일 | |
| `saypark_bridge/__main__.py` | 단독 실행 (`--dry-run`, `--can`) | |
| `tests/` | Navigator·브리지 단위 시험, Pi 5 노드와 이은 시나리오 시험 (34개), SIL 하네스 `sil_saypark.py` | #123 일부 |

---

## 1. 동작

```mermaid
flowchart LR
    PI["Pi 5<br>saypark_pi<br>(뒤 카메라)"] -- "PI_STOP · NAV_GOAL<br>SLOT_STATUS · PI_HEARTBEAT" --> MQ(["mosquitto<br>(Jetson)"])
    MQ --> BR["SayParkBridge"]
    BR --> NAV["Navigator<br>후진 주차 상태기계"]
    NAV --> BR
    BR -- "request_stop(OPERATOR)<br>release_stop()" --> GW["CanGateway<br>(PR #90)"]
    GW -- "STOP_REQUEST 0x110" --> STM["STM32"]
    GW -- "state.estop()" --> BR
    BR -- "NAV_STATUS 100ms" --> MQ --> PI
    BR -. "poll_drive_override()<br>speed_scale" .-> DRV["주행 루프<br>(AutoDriver, 협의 필요)"]
    DRV -- "set_drive(-20, 0)<br>DRIVE_CMD 0x100" --> GW
```

### 1.1 후진 주차 상태기계

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> SEARCH: NAV_GOAL park (color 또는 slot)
    SEARCH --> FOUND: 뒤 카메라에 목표 칸 2번 연속 (|offset| ≤ 0.5)
    SEARCH --> PI_LOST: Pi 하트비트 500ms 끊김 (목표 취소, 정지 없음)
    SEARCH --> FAILED: 180초 안에 못 찾음
    FOUND --> REVERSING: 1.0초 정지 뒤, 주행 루프 연결됨
    FOUND --> PARK_FAILED: 주행 루프 없음 / 칸 정보 끊김 / Pi 끊김
    REVERSING --> PARKED: 후진 뒤 본 적 있음 + 0.3초 이상 계속 안 보임
    REVERSING --> PARK_FAILED: 칸 정보 300ms 끊김 / Pi 끊김 / 8초 초과 / 1.5초 안에 한 번도 못 봄 / 주행 루프 끊김
    PARKED --> IDLE: "다시 출발"
    PARK_FAILED --> SEARCH: "다시 출발" (처음부터 다시 찾음)
```

| 상태 | 정지 요청(CAN STOP_REQUEST) | `drive_override` | `speed_scale` | Pi 안내 |
|---|---|---|---|---|
| IDLE·SEARCH | 없음 | `None` (선 따라가기) | 1.0 | "주황색 칸을 찾아 주차합니다." |
| FOUND | **1** (OPERATOR) | `(0, 0)` | 0 | "주황색 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다." |
| REVERSING | 0 (해제) | `(-20, 0)` 조향 없이 후진 | 0 | "후진을 시작합니다." |
| PARKED | **1** | `(0, 0)` | 0 | "주황색 칸에 주차했습니다." |
| PARK_FAILED | **1** | `(0, 0)` | 0 | "주차하지 못하고 멈췄습니다. 원인은 …입니다." |
| VOICE_STOP·AVOID_STOP·FAILED | **1** | `(0, 0)` | 0 | 기존 안내 |
| PI_LOST | 없음 | `None` | 1.0 | "통신이 끊겨 목표를 취소했습니다." |

- **목표 칸 판단**: 색 목표면 `SLOT_STATUS.color`, 칸 번호 목표(하위 호환)면 `SLOT_STATUS.slot`으로 비교합니다. 다른 색 칸은 무시합니다(피할 색만 따로 처리). 신뢰도 0.3 미만은 무시합니다.
- **완료 기준**: 후진을 시작한 뒤 목표 칸을 한 번 이상 봤고, 그 뒤 "안 보임" SLOT_STATUS가 이어진 시간이 0.3초 이상이면 PARKED입니다. 시간은 처음 "안 보임"을 받은 시각부터 재므로, 100ms 주기면 4번째 "안 보임"에서 완료합니다. 중간에 한 번이라도 다시 보이면 처음부터 다시 셉니다.
- **보호 장치** (`Navigator(...)` 인자로 조정)

| 번호 | 내용 | 인자 (기본값) |
|---|---|---|
| (1) | "안 보임"이 연속으로 이어질 때만 완료 | `lost_confirm_s` (0.3초) |
| (2) | 후진 시작 뒤 목표 칸을 실제로 본 적이 있어야 완료, 이 시간 안에 한 번도 못 보면 실패 | `first_seen_timeout_s` (1.5초) |
| (3) | 칸 정보 끊김(SLOT_STATUS 300ms 지남)은 "안 보임"이 아니라 즉시 실패·정지. Pi 하트비트 끊김도 후진 주차 중이면 즉시 실패·정지 | `slot_stale_s` (0.3초), 하트비트 500ms |
| (4) | 후진 시간 상한, 넘으면 실패·정지 | `reverse_timeout_s` (8초) |
| (5) | 후진 출력 고정, 조향 0 (-50~-1만 허용) | `reverse_speed` (-20%) |
| (6) | 발견 뒤 정지했다가 후진 시작 | `pause_s` (1.0초) |
| (+) | 주행 루프가 `poll_drive_override()`를 0.3초 안에 부르고 있어야 후진. 아니면 정지 유지 후 1초 뒤 실패 | `SayParkBridge(loop_timeout=0.3)`, `loop_wait_s` (1.0초) |
| (+) | 발견은 목표 칸이 2번 연속, 화면 가운데(선 위)에 보일 때만 | `found_confirm` (2), `max_offset` (0.5) |

- 칸 정보는 받은 지 300ms가 지나면 쓰지 않습니다. 값은 Pi 카메라 장착 각도(#108)·칸 크기(#104)를 정한 뒤 실측으로 조정합니다.
- 피할 색(`avoid`) 정지(near ≥ 0.85면 AVOID_STOP)는 그대로 두었지만, 카메라가 뒤를 보므로 이 정지는 피할 칸을 **지난 뒤**에 일어납니다. 의미가 달라졌으므로 팀 재검토가 필요합니다.
- 비상정지(장애물·하트비트·기울기·충돌)는 STM32가 CAN만으로 처리하므로 Wi-Fi 지연과 상관없습니다. NAV_STATUS의 `estop`, `estop_cause`는 CAN `ESTOP_STATUS`를 그대로 전해 Pi 5가 음성으로 안내하게 합니다.
- `StopReason` OPERATOR는 DBC에 이미 있는 값이라 STM32는 기존 STOP_REQUEST 처리(`EstopCause` STOP_REQUEST)를 그대로 씁니다. AutoDriver는 STOP_REQUEST 원인의 비상정지를 요청 해제 뒤 자동으로 풉니다(FOUND → REVERSING에서 이 해제를 씁니다).

## 2. 주행 코드에 붙이기 (담당자 협의 필요)

CanGateway는 하트비트·DRIVE_CMD를 20ms마다 보내므로 **한 프로세스에 하나만** 띄웁니다. 브리지는 주행 코드가 만든 게이트웨이를 받아 씁니다.

후진에는 음수 출력 DRIVE_CMD가 필요합니다. DRIVE_CMD는 지금처럼 **주행 루프 한 곳만** 보내고, 브리지는 "덮어쓸 출력"만 내놓습니다. 주행 루프(AutoDriver, `jetson/gateway_py`, 게이트웨이 담당자 코드)에는 아직 이 연결이 없으며, 이 폴더에서는 고치지 않았습니다. 아래 연결을 넣을지 주행 루프 담당자와 협의가 필요합니다.

```python
from agv_can import AutoDriver, CanGateway, DriveMode   # PR #90
from saypark_bridge import SayParkBridge, MqttLink

gw = CanGateway(channel="can0").start()
driver = AutoDriver(gw, ...)
bridge = SayParkBridge(gw, MqttLink("jetson", host="127.0.0.1")).start()   # 브로커가 Jetson 자신

# 주행 루프 한 주기 (20Hz)
override = bridge.poll_drive_override()      # 매 주기 꼭 부름 (부르지 않으면 브리지가 후진을 시작하지 않음)
if override is not None and gw.state.ready_to_drive():
    speed, steer = override                  # 후진 중 (-20, 0), 주차 정지·실패 중 (0, 0)
    gw.set_drive(speed, steer, DriveMode.LANE_KEEP)
else:
    # 평소 주행. 비상정지 중(주차 정지 포함)에도 여기로 와서 AutoDriver가 출력 0·STOP_REQUEST 원인 자동 해제를 맡음
    driver.policy.base_speed = int(base_speed * bridge.speed_scale) or base_speed
    driver.step(perception)
```

| 협의할 것 | 내용 |
|---|---|
| 덮어쓰기 연결 | 위처럼 `poll_drive_override()`가 값을 주면 선 따라가기 대신 그 값을 `set_drive()`로 보낼지. AutoDriver 안에 넣을지, 바깥 루프에 둘지 |
| 비상정지 처리 순서 | 비상정지 중에는 덮어쓰기보다 AutoDriver의 출력 0·STOP 해제 처리가 먼저여야 함(위 `ready_to_drive()` 조건). FOUND → REVERSING에서 STOP_REQUEST 원인 자동 해제(`auto_release`)를 그대로 씀 |
| 후진 출력 크기 | 기본 -20%. 펌웨어 출력 상한·램프, 뒤쪽 장애물 센서 없음(앞 초음파만)을 고려해 정함 |
| 표지판 정지와 공존 | StopSignHandler가 `release_stop()`을 부르면 브리지의 정지 요청도 같이 풀림(게이트웨이 정지 요청이 하나). 주차 정지 중에는 덮어쓰기 `(0, 0)`이 한 번 더 막지만, 요청자별 정지는 게이트웨이 수정이 필요 |

- 연결이 없을 때(예: `python3 -m saypark_bridge --dry-run`·`--can` 단독 실행): 발견하면 정지 요청을 내고, 1초 정지 뒤 1초 더 주행 루프를 기다리다 `PARK_FAILED`("주행 루프가 후진 요청을 받지 않음")로 정지한 채 끝납니다. 후진하지 않습니다.
- SIL 하네스(`tests/sil_saypark.py`의 `DecisionLoop`)가 위 연결을 그대로 구현한 시험용 예시입니다.
- `PYTHONPATH=jetson/gateway_py:jetson/saypark`로 두 패키지를 함께 씁니다.

## 3. 설치·실행

```bash
# Jetson Nano
sudo apt install -y mosquitto mosquitto-clients
pip3 install -r jetson/saypark/requirements.txt
# 같은 Wi-Fi의 Pi 5가 붙을 수 있게 리스너 열기 (기본은 localhost만)
printf 'listener 1883 0.0.0.0\nallow_anonymous true\n' | sudo tee /etc/mosquitto/conf.d/saypark.conf
sudo systemctl restart mosquitto

export PYTHONPATH=jetson/saypark
python3 -m saypark_bridge --dry-run                       # CAN 없이: 정지 요청을 화면에 출력
PYTHONPATH=jetson/gateway_py:jetson/saypark python3 -m saypark_bridge --can vcan0   # 벤치 시험 (주행 코드 없을 때만)
mosquitto_sub -h 127.0.0.1 -t 'saypark/#' -v              # 오가는 메시지 보기
```

- `allow_anonymous true`는 실습실 같은 닫힌 망에서만 씁니다. 공유 망이면 `password_file`로 계정을 만듭니다.
- Jetson의 Wi-Fi 주소를 고정해 Pi 5의 `config.json` `broker.host`에 적습니다.

## 4. 시험

```bash
python3 -m pytest -q jetson/saypark/tests
```

| 시험 | 내용 |
|---|---|
| `test_navigator.py` | 후진 주차 상태기계(시간은 `now`로 주입): 정상 주차, 잠깐 놓침은 완료 아님, 처음부터 안 보이면 실패, 칸 정보 끊김 즉시 정지, Pi 끊김(abort_park), 후진 시간 초과, 후진 출력 고정·검사, 다른 색 무시, 발견 조건(가운데·신뢰도·오래된 정보), 주행 루프 없으면 후진 안 함, 실패 뒤 재탐색, 주차 중 출발 무시, 칸 번호 목표 하위 호환, 피할 칸, 탐색 시간 초과, 음성 정지 |
| `test_bridge.py` | 주황 칸 후진 주차의 STOP_REQUEST 1 → 0 → 1 순서와 덮어쓰기 값, 후진 중 Pi 하트비트 끊김·SLOT_STATUS만 끊김 → 즉시 정지, 주행 루프 없으면 정지 유지, 칸 번호 목표, 탐색 중 Pi 끊김은 목표 취소(정지 없음), 음성 정지, 비상정지 전달, 잘못된 메시지 무시, Pi 5와 공용 파일 일치 |
| `test_end_to_end.py` | Pi 5 노드 + 브리지: "주황색 칸에 주차해" → 발견·후진·주차 완료 안내 → "다시 출발", "2번 칸에 주차해"(하위 호환), "멈춰" → CAN, 장애물 비상정지 안내 |
| `sil_saypark.py` | SIL(pytest 대상 아님): Pi 5 노드 → 브리지 → 실제 `CanGateway` → vcan0 → 펌웨어 `ecu_sim`. P1 주황 칸 후진 주차(발견 STOP_REQUEST → 1초 → 해제 → DRIVE_CMD -20% → 잠깐 놓침 → PARKED → 재출발), P2 탐색 중 Pi 하트비트 단절(PI_LOST, 정지 없음), P3 음성 정지 지연(5회), P4 후진 중 SLOT_STATUS 끊김·Pi 하트비트 끊김 → 즉시 정지. `--virtual`은 vcan·ecu_sim 없이 가짜 ECU로 로직만 확인. 결과는 `docs/results/sil/<날짜>_saypark.md`, CI `sil-saypark` 작업 아티팩트 |

- 코드는 Python 3.6 문법만 씁니다(CI에서 vermin으로 검사).
- paho-mqtt 2.x(PC)와 실제 mosquitto로 확인했습니다. Jetson의 paho-mqtt 1.x에서는 실기 확인이 남았습니다.
