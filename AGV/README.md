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
