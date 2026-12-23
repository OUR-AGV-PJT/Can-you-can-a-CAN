# 실차 후방 카메라 노드 (Raspberry Pi 5)

`saypark_pi`를 그대로 쓰고, 카메라 입력과 주행 기록만 더한 실차용 노드입니다.

| 파일 | 내용 |
|---|---|
| `rear_node.py` | 후방 카메라 영상(8080 포트)을 180도 돌려 칸을 찾고 Jetson으로 전송. 웹 명령도 받음 |
| `parkpose.py` | 화면의 칸을 바닥 위치·각도로 변환 |
| `web_hook.py` | Firestore의 웹 명령을 받아 차에 전달. 이 파일이 없으면 웹 명령이 동작하지 않음 |
| `log_hook.py` | STM32·Jetson·Pi 5 주행 기록을 Firestore `vehicleLogs`, `vehicleRuns`에 저장 |
| `start_node.sh` | 노드를 뒤에서 켜고 연결 상태와 Pi 온도를 표시. 이미 켜져 있으면 다시 켜지 않음 |
| `rec.py`, `rec.sh` | 학습용 후방 사진 녹화 (`rec.sh start 이름`, `rec.sh stop`) |

- 이 폴더의 파일을 `saypark_pi` 폴더와 함께 Pi 5의 `~/saypark_test`에 두고 `bash start_node.sh`로 실행합니다. 파이썬 환경은 `~/saypark-venv`를 씁니다.
- MQTT 브로커와 후방 카메라 영상 서버(`http://127.0.0.1:8080/stream.mjpg`)가 먼저 켜져 있어야 합니다. 영상 서버는 이 저장소에 없으며, 실차에서는 이전 실습의 `camera_server.py`를 썼습니다.
- Firebase 서비스 계정 키는 Pi 5의 `~/firebase-key.json`에 둡니다. 저장소에 올리지 않습니다.
- 규칙으로 이해하지 못한 문장은 Pi 5의 Ollama(`agv-qwen3`)가 해석합니다. 모델은 `ollama create agv-qwen3 -f llm/Modelfile`로 만듭니다. Ollama가 꺼져 있으면 규칙으로만 해석합니다. 실차에서는 아직 시험하지 않았습니다.
- `log_hook.py`가 없으면 기록만 하지 않고 나머지는 그대로 동작합니다.
- 오래 켜 두면 Pi 5가 84°C까지 올라가 속도가 떨어졌습니다. 주행 전에 식혀야 합니다.
