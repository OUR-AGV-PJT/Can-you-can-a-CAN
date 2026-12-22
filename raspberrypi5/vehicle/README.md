# 실차 후방 카메라 노드 (Raspberry Pi 5)

`saypark_pi`를 그대로 쓰고, 카메라 입력과 주행 기록만 더한 실차용 노드입니다.

| 파일 | 내용 |
|---|---|
| `rear_node.py` | 후방 카메라 영상(8080 포트)을 180도 돌려 칸을 찾고 Jetson으로 전송. 웹 명령도 받음 |
| `parkpose.py` | 화면의 칸을 바닥 위치·각도로 변환 |
| `log_hook.py` | STM32·Jetson·Pi 5 주행 기록을 Firestore `vehicleLogs`, `vehicleRuns`에 저장 |

- 세 파일을 `saypark_pi` 폴더와 같은 위치에 두고 `python -u rear_node.py`로 실행합니다. 카메라 영상 서버와 MQTT 브로커가 먼저 켜져 있어야 합니다.
- 서비스 계정 키는 저장소에 올리지 않습니다.
- `log_hook.py`가 없으면 기록만 하지 않고 나머지는 그대로 동작합니다.
- 오래 켜 두면 Pi 5가 84°C까지 올라가 속도가 떨어졌습니다. 주행 전에 식혀야 합니다.
