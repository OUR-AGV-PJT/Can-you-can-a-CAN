# 02. 구현 과정

## AGV Boost 펌웨어 구현 흐름 (main 커밋 기준)

| 날짜 | 커밋 | 내용 |
|---|---|---|
| 12-03 ~ 12-07 | 70744e7, 62a446c, 34493b4 | WBS 자동화: 작업 목록 → 하위 Issue, 커밋 번호 → 상태 갱신 |
| 12-08 | 796e712, ea06e2a, b4cca0d | CAN DBC 초안, 한글 주석, CAN ID 대역 지도 |
| 12-08 | 37893ab, 850b5ba, 0d310b6 | 펌웨어 개발 규칙(FIRMWARE-RULES.md)과 폴더 구조, 계층별 구조 그림 |
| 12-09 | 5038840, 549b045 | 대상 보드 NUCLEO-F103RB 확정, CubeMX 프로젝트(CAN·I2C1·SWD) |
| 12-09 | 05c75e2, c7f71e5, 8ec4848 | 계층별 인터페이스 헤더(Platform_Types·Compiler·Std_Types, Mcal, Bsw, Rte) |
| 12-09 | c9a4749, 9a4403e | Os 주기 스케줄러(1·10·100ms)와 Gpt, PC 빌드와 Unity 단위 시험 |
| 12-09 | 8372d7d, c4fe1fc, 98fb030 | DBC C 코드 생성, Com·Can·Rte, PC용 SocketCAN과 ecu_sim, vcan 양방향 SIL 통과 |
| 12-09 | df53d9c | CubeMX: 초음파(TIM3 입력 캡처, PB4 Trig), USART1(HM-10), IWDG |
| 12-09 | 9811ea0, 0feebfe | W2 기능: IoHwAb(PCA9685·MPU6050·초음파), Dem, Dcm, SafetyMgr, DriveCtrl, Monitor와 단위 시험 |
| 12-09 | b8530b1, 6f04b4c | SIL 시나리오 시험·PC 진단 도구, GitHub Actions 펌웨어 CI |
| 12-09 | 0fafe47, 2cdf355 | 주행 속도 추정과 안전 기준 시간 검증 문서 |
| 12-10 | 53ef722 | 모터 구동을 Jetson(JETANK Waveshare) 채널 방식으로 변경 |
| 12-10 | 1045dab, e6e2db8 | SayPark 확장 기획 반영, W4 Issue #91~#95 |

- 계층 구조: App → Rte → Bsw → Mcal → HAL. Rte만 App을 부르고, Os는 Bsw MainFunction과 `Rte_Run10ms`만 부릅니다.
- 계층별 구조 그림: [App](../../../firmware/App/STRUCTURE.svg), [Rte](../../../firmware/Rte/STRUCTURE.svg), [Bsw](../../../firmware/Bsw/STRUCTURE.svg), [Mcal](../../../firmware/Mcal/STRUCTURE.svg), [Config](../../../firmware/Config/STRUCTURE.svg), [Test](../../../firmware/Test/STRUCTURE.svg)

## 배선도 (NUCLEO-F103RB)

| 3D 배선도 | 가상 배선도 | 실제 배선도 |
|---|---|---|
| ![3D](wiring/wiring_3d_F103RB.png) | ![가상](wiring/wiring_diagram_F103RB.png) | ![실제](wiring/wiring_real_layout_F103RB.png) |

- I2C1: SCL = D10(PB6), SDA = PB7(왼쪽 CN7 21번). CAN PB8·PB9, 초음파 PB4·PC7, HM-10 PA9·PA10
- 3D 배선도는 `docs/wiring-3d/index.html`을 Edge 헤드리스로 실행해 찍었습니다.

## Jetson 실기 조사 (12-10)

![Jetson 조사](jetson_survey/jetson_survey.png)

- 모터 채널: `~/jetbot/jetbot/motor.py`에서 왼쪽 1·0, 오른쪽 2·3 채널에 PWM을 직접 넣는 Waveshare 방식 확인 → IoHwAb에 반영
- I2C 버스 1: 0x60 PCA9685, 0x41 INA219, 0x3C OLED
- PJT08·PJT13 주행 코드가 `Robot()`으로 PCA9685에 직접 쓰므로 `CanRobot` 교체 필요(#86)
- 원문 기록: [jetson_survey.txt](jetson_survey/logs/jetson_survey.txt)

## 기존 관통 PJT13 원격 제어기 (`AGV/`)

- 코드: [AGV/README.md](../../../AGV/README.md). JupyterLab 제어기(`AGV/jetson_controller`)와 Qt GUI 제어기(`AGV/qt_controller`)
- 아래 화면은 PC(Windows, PySide6 6.12.1)에서 `mainwindow.py`를 실행해 찍었습니다. LLM은 PC의 Ollama `agv-qwen3`를 사용했고, Firebase 키는 저장소에 없어 업로드는 꺼진 상태입니다.

| 단계 | 화면 |
|---|---|
| 초기 화면 | ![](qt_controller/qt_01_initial.png) |
| START (UpdateThread·UploadData 시작) | ![](qt_controller/qt_02_start.png) |
| 주행 버튼 6회 → commandTable 기록 | ![](qt_controller/qt_03_drive_buttons.png) |
| LLM 요청 중 (LlmThread, 화면 멈춤 없음) | ![](qt_controller/qt_04_llm_request.png) |
| LLM 결과: "A구역 상자를 B구역으로 옮겨줘" → `llm_deliver A>B` | ![](qt_controller/qt_05_llm_result.png) |
| STOP | ![](qt_controller/qt_06_stop.png) |
| PJT13 당시 실행 화면 (Firebase 연결) | ![](qt_controller/qt_00_pjt13_original.png) |
