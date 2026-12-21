# AGV: 기존 관통 PJT 원격 제어기 (PJT13)

SayPark 기획서 1장의 "데모 기반 서비스"에 해당하는 기존 AGV 프로젝트 코드입니다. 임베디드 관통 PJT13(Project 구현 1, 서울 20반)의 결과물을 가져왔고, 앞으로 이 폴더에서 이어서 개발합니다.

| 폴더 | 실행 장치 | 내용 |
|---|---|---|
| [jetson_controller/](jetson_controller) | Jetson Nano (JupyterLab) | 수동·자동 주행 전환, RoadNet + OpenCV 교차검증 자동 주행, 0.4초 워치독, CSV·JSON 로그, 계기판 (명세 F1301~F1305) |
| [qt_controller/](qt_controller) | Raspberry Pi 5 (PySide6) | 원격 제어 화면, commandData, QThread, Firestore 업로드, agv-qwen3 LLM 명령 입력 |

- 원본: SSAFY GitLab `s16/a20/261211-pjt13` (2026-12-11 가져옴)
- 실행 화면과 시험 결과: [docs/record](../docs/record/README.md)

## 실행

```powershell
py AGV\qt_controller\mainwindow.py
```

```powershell
py AGV\jetson_controller\tests\test_controller.py
```

```powershell
py AGV\qt_controller\tests\test_gui.py
```

- Pi 5: `qt_controller` 폴더를 복사한 뒤 `bash run_on_pi.sh` (시간대, 한글 글꼴, 가상환경, 실행)
- Jetson: `jetson_controller` 폴더를 JupyterLab 작업 폴더로 복사하고 `PJT13_GUI_Controller.ipynb` 실행
- LLM: Ollama `agv-qwen3`. 주소는 `OLLAMA_HOST`, 모델은 `LLM_MODEL` 환경변수로 바꿉니다.

## PJT13 명세 (채점 대상: JupyterLab 제어기)

| ID | 구분 | 내용 | 구현 위치 |
|---|---|---|---|
| F1301 | 필수 | 수동 제어 (카메라 화면, 모드 전환 버튼 필수) | `agv13/gui.py`, `controller.py` |
| F1302 | 필수 | Threading 비동기 제어 (추론·제어 20Hz·로그·화면 5Hz 스레드) | `controller.py` |
| F1303 | 필수 | 자동 제어 Road Following. 모델은 시작 시 로드, 모드 전환은 추론 적용 여부만 바꿈 | `perception.py`, `pilot.py` |
| F1304 | 심화 | 로그 저장 (`telemetry.csv`, `events.jsonl`, `summary.json`) | `telemetry.py` |
| F1305 | 심화 | 계기판 (속도, 조향각, 누적 거리) | `telemetry.py`, `gui.py` |

- Qt 제어기와 AGV를 MQTT로 연결하는 것은 PJT13 범위가 아니며 이후 단계입니다.
- RoadNet은 카메라 50°에서 학습했고 실주행 각도는 25°라서, 기본 자동 방식을 교차검증(모델 + OpenCV 테이프)으로 둡니다.

## 실기 확인 현황 (2026-12-11)

| 장치 | 확인한 것 | 남은 것 |
|---|---|---|
| Jetson 키트 (Python 3.6.9, Docker 안 JupyterLab, 작업 폴더 `/workspace/Source_impl/PJT13`) | 모의 하드웨어 시험 26/26 (터미널은 `PYTHONIOENCODING=utf-8` 필요), 노트북 1번 셀 JETANK 인식·RoadNet CUDA 로드, 2번 셀 GUI·카메라 실시간 영상, 추론 약 21ms·30fps | 모터 시험(궤도를 띄운 수동 버튼, 트랙 위 자동 주행), 트랙 위 최종 GUI 캡처, 로그 파일 확인 |
| Raspberry Pi 5 (8GB, 64비트 Debian 13) | `~/qt_controller` venv, PySide6 6.12.1, `fonts-noto-cjk`, 바탕화면 실행, Firebase ON, 한글 정상, Ollama(`~/ollama`, sudo 없이 설치)로 agv-qwen3 실행 | Pi에서 버튼 업로드·LLM 명령 직접 확인 |

- Jetson JupyterLab 접속: SSH 터널(`-L 8888:localhost:8888`)을 연 뒤 브라우저에서 `http://localhost:8888`. 공인 주소로 8888 직접 접속은 막혀 있습니다.
- 노트북을 끝낼 때는 4번 셀(`panel.close()`)로 모터를 멈추고 로그를 마감합니다.
- 키트 모터 시험은 키트 옆 사람과 안전을 확인한 뒤 진행합니다.
- Pi 5 LLM 실측(PJT12): agv-qwen3 평균 6.15초, 완전 일치 75%

## Firebase 키

- `qt_controller/ssafy_embedded.json`(Firebase 서비스 계정 비공개 키)은 **저장소에 올리지 않습니다**. `.gitignore`로 막혀 있습니다.
- 키가 없으면 Firestore 업로드만 꺼지고 나머지는 동작합니다.

## AGV Boost와 합칠 때 바꿀 점

| # | 내용 | 관련 |
|---|---|---|
| 1 | `jetson_controller/agv13/hardware.py`가 `jetbot.Robot()`으로 PCA9685에 직접 씁니다. STM32가 모터를 맡으면 충돌하므로 `set_motors(left, right)`를 CAN `DRIVE_CMD` 송신(`CanRobot`)으로 바꿔야 합니다. | #86 |
| 2 | `config.json`의 `max_speed_mps` 0.35는 실측 전 값입니다. 모터(35RPM)·스프로킷(54.5mm) 기준 최대 약 0.10 m/s라 계기판 속도·거리가 크게 나옵니다. | [SPEED-AND-SAFETY-TIMING.md](../docs/SPEED-AND-SAFETY-TIMING.md) |
| 3 | Qt 제어기의 LLM 호출(`LlmThread`)은 SayPark 음성 파이프라인의 출발점입니다. 앞에 STT, 뒤에 CAN `NAV_GOAL` 송신을 붙입니다. | #93 |
| 4 | Jetson 워치독(영상 0.4초)과 STM32 하트비트(200ms)는 별개의 정지 장치라 둘 다 유지합니다. | - |
