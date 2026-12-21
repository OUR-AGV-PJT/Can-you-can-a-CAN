# Jetson SayPark 브리지 (Pi 5 ↔ CAN)

Raspberry Pi 5([raspberrypi5/](../../raspberrypi5/README.md))와 Wi-Fi(MQTT)로 주고받고, Pi 5의 정지 요청과 목표 칸 도착 판단을 기존 CAN 게이트웨이(`agv_can.CanGateway`, PR #90)에 넘기는 코드입니다. CAN 버스·DBC·STM32 펌웨어는 바꾸지 않습니다.

| 파일 | 내용 | WBS |
|---|---|---|
| `saypark_bridge/bridge.py` | MQTT 수신 → Navigator → `request_stop`/`release_stop`, Pi 하트비트 감시, NAV_STATUS 100ms 송신 | #106, #119 |
| `saypark_bridge/navigator.py` | 목표 칸 도착·감속, 피할 칸 앞 정지, 제한 시간, 오래된 칸 정보 무시 | #110, #115 |
| `saypark_bridge/protocol.py` | 메시지 정의. `raspberrypi5/saypark_pi/protocol.py`와 같은 파일 | |
| `saypark_bridge/mqtt_link.py` | MQTT 연결. `raspberrypi5/saypark_pi/mqtt_link.py`와 같은 파일 | |
| `saypark_bridge/__main__.py` | 단독 실행 (`--dry-run`, `--can`) | |
| `tests/` | Navigator·브리지 단위 시험, Pi 5 노드와 이은 시나리오 시험 (21개) | #123 일부 |

---

## 1. 동작

```mermaid
flowchart LR
    PI["Pi 5<br>saypark_pi"] -- "PI_STOP · NAV_GOAL<br>SLOT_STATUS · PI_HEARTBEAT" --> MQ(["mosquitto<br>(Jetson)"])
    MQ --> BR["SayParkBridge"]
    BR --> NAV["Navigator<br>도착·피할 칸·시간 초과"]
    NAV --> BR
    BR -- "request_stop(OPERATOR)<br>release_stop()" --> GW["CanGateway<br>(PR #90)"]
    GW -- "STOP_REQUEST 0x110" --> STM["STM32"]
    GW -- "state.estop()" --> BR
    BR -- "NAV_STATUS 100ms" --> MQ --> PI
    BR -. "speed_scale" .-> DRV["주행 코드<br>(PJT08 + CanRobot)"]
```

| Pi 5에서 온 것 | 브리지 동작 | CAN |
|---|---|---|
| `PI_STOP` true (음성 "멈춰") | 상태 VOICE_STOP, 정지 요청 | `STOP_REQUEST` 1, `StopReason`=OPERATOR(3) |
| `PI_STOP` false / `NAV_GOAL` resume | 브리지가 낸 정지 요청만 해제, 도착 상태면 목표 비움 | `STOP_REQUEST` 0 |
| `NAV_GOAL` park N | 상태 MOVING, 목표 칸 N | - |
| `SLOT_STATUS` 목표 칸, near ≥ 0.5 | 상태 APPROACH, `speed_scale` 0.5 | - |
| `SLOT_STATUS` 목표 칸, near ≥ 0.85, \|offset\| ≤ 0.5 | 상태 ARRIVED, 정지 요청 | `STOP_REQUEST` 1 |
| `SLOT_STATUS` 피할 색, near ≥ 0.85 | 상태 AVOID_STOP, 정지 요청 ("출발"하면 그 칸은 지나감) | `STOP_REQUEST` 1 |
| 목표 후 180초 안에 도착 못 함 | 상태 FAILED, 정지 요청 | `STOP_REQUEST` 1 |
| `PI_HEARTBEAT` 500ms 끊김 | 목표 취소(PI_LOST), 선 따라가기로 복귀. 이미 멈춰 있으면 그대로 정지 유지 | - |

- 칸 정보는 받은 지 300ms가 지나면 쓰지 않습니다. 기준값은 `Navigator(stop_near=..., slow_near=..., max_offset=...)`로 바꾸고, Pi 카메라 장착 각도(#108)를 정한 뒤 실측으로 조정합니다.
- 비상정지(장애물·하트비트·기울기·충돌)는 STM32가 CAN만으로 처리하므로 Wi-Fi 지연과 상관없습니다. NAV_STATUS의 `estop`, `estop_cause`는 CAN `ESTOP_STATUS`를 그대로 전해 Pi 5가 음성으로 안내하게 합니다.
- `StopReason` OPERATOR는 DBC에 이미 있는 값이라 STM32는 기존 STOP_REQUEST 처리(`EstopCause` STOP_REQUEST)를 그대로 씁니다. AutoDriver는 STOP_REQUEST 원인의 비상정지를 요청 해제 뒤 자동으로 풉니다.

## 2. 주행 코드에 붙이기

CanGateway는 하트비트·DRIVE_CMD를 20ms마다 보내므로 **한 프로세스에 하나만** 띄웁니다. 브리지는 주행 코드가 만든 게이트웨이를 받아 씁니다.

```python
from agv_can import CanGateway, CanRobot          # PR #90
from saypark_bridge import SayParkBridge, MqttLink

gw = CanGateway(channel="can0").start()
bridge = SayParkBridge(gw, MqttLink("jetson", host="127.0.0.1")).start()   # 브로커가 Jetson 자신

# 주행 루프 안에서: 목표 칸에 다가가면 속도를 줄임
speed = base_speed * bridge.speed_scale
```

- 같은 게이트웨이의 정지 요청을 표지판 정지(StopSignHandler)와 함께 씁니다. 표지판 정지가 요청을 풀 때 음성 정지가 같이 풀리지 않도록, 실차 통합(#110) 때 두 요청을 묶는 처리를 넣어야 합니다.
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
| `test_navigator.py` | 접근·도착, 가운데 정렬 조건, 다른 칸·오래된 정보·낮은 신뢰도 무시, 피할 칸 정지와 지나가기, 목표 색 우선, 시간 초과, 음성 정지·재출발·취소 |
| `test_bridge.py` | 음성 정지 → STOP_REQUEST(OPERATOR), 도착 정지·재출발, Pi 끊김 시 목표 취소(정지 요청 없음), 음성 정지 중 끊김이면 정지 유지, 비상정지 전달, 잘못된 메시지 무시, Pi 5와 공용 파일 일치 |
| `test_end_to_end.py` | Pi 5 노드 + 브리지: "2번 칸에 주차해" → 도착 정지 → 안내 → "다시 출발", "멈춰" → CAN, 장애물 비상정지 안내 |
| `sil_saypark.py` | SIL(pytest 대상 아님): Pi 5 노드 → 브리지 → 실제 `CanGateway` → vcan0 → 펌웨어 `ecu_sim`. P1 목표 칸 정지(APPROACH 감속 → ARRIVED → STOP_REQUEST → ESTOP(STOP_REQUEST) → 해제), P2 Pi 하트비트 단절(약 500ms 뒤 PI_LOST, 정지 요청 없음), P3 음성 정지 지연(5회). `--virtual`은 vcan·ecu_sim 없이 가짜 ECU로 로직만 확인. 결과는 `docs/results/sil/<날짜>_saypark.md`, CI `sil-saypark` 작업 아티팩트 |

- 코드는 Python 3.6 문법만 씁니다(CI에서 vermin으로 검사).
- paho-mqtt 2.x(PC)와 실제 mosquitto로 확인했습니다. Jetson의 paho-mqtt 1.x에서는 실기 확인이 남았습니다.
