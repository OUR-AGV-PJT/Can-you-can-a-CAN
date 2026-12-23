## 1. 프로젝트 명

**AGV Boost / SayPark (말하는 대로)**

- **AGV Boost**: 실제 차량처럼 판단(Jetson)과 구동 제어(STM32)를 나누고 CAN으로 연결한 소형 자율주행 차량
- **SayPark**: "초록색 칸에 주차해"처럼 말로 지시하면 그 색 칸을 찾아 후진 주차하는 확장 기능
- 대상 하드웨어: Waveshare JETANK AI Kit(Jetson Nano), STM32 NUCLEO-F103RB, Raspberry Pi 5

## 2. 대표 이미지

> (대표 이미지 추가 예정)

## 3. 기획 이유

### Jetson 하나가 모든 일을 맡는 구조의 한계

- 기존 JETANK는 카메라 인식, 판단, 모터 구동, 로봇팔 제어를 Jetson Nano 하나가 처리합니다.
- Linux는 실시간 OS가 아니어서 AI 추론 부하가 크면 모터 제어 주기가 흔들릴 수 있습니다.
- Jetson이 멈추면 마지막 명령대로 계속 달릴 위험이 있습니다.
- 장애물, 통신, 자세 이상을 따로 감시하고 기록하는 경로가 없습니다.

→ 실제 차량처럼 구동 제어를 별도 제어기로 나누고, 안전에 중요한 정지는 STM32가 직접 판단하게 했습니다.

### 목적지를 지시할 방법이 없음

- 기존 AGV는 바닥 선만 따라가므로 어느 칸에 세울지 지시할 수 없습니다.
- 버튼이나 게임패드로 지시하면 손이 묶이고 조작을 익혀야 합니다.

→ 소규모 창고·공장의 작업자가 말로 목적지를 지시하도록 음성 명령과 색 칸 인식을 추가했습니다.

## 4. 기획 과정

| 시기 | 정한 내용 | 자료 |
|---|---|---|
| 11-28 ~ 12-02 | 판단과 구동 제어 분리, CAN 연결, 부품과 배선 | [초기 기획서](docs/INITIAL-PLAN.md) |
| 12-03 ~ 12-07 | 이슈 기반 일정. 부품이 오기 전에 가상 CAN으로 소프트웨어를 먼저 완성 | [WBS](docs/WBS.md) |
| 12-08 ~ 12-09 | CAN 메시지 정의, 펌웨어 계층 규칙, 보드를 NUCLEO-F103RB로 변경 | [DBC](docs/DBC.md), [펌웨어 규칙](docs/FIRMWARE-RULES.md) |
| 12-10 | SayPark 확장: Pi 5를 추가해 음성으로 목적지 칸 지시 | [SAYPARK](docs/SAYPARK.md) |
| 12-21 | Pi 5와 Jetson은 CAN 대신 Wi-Fi(MQTT)로 연결, 칸은 뒤 카메라로 찾아 후진 주차 | [SAYPARK 3장](docs/SAYPARK.md#3-시스템-구성) |
| 12-22 | 칸 색은 후방 카메라로만 판단, 색 규칙 대신 AI 학습으로 칸 인식 | [실차 기록](docs/record/05_vehicle/README.md) |

- 기획 자료 원본: [docs/record/01_planning](docs/record/01_planning/README.md)
- 초기 기획서와 지금 구현이 다른 부분은 이 문서와 실차 기록이 최신입니다.

## 5. 구현 과정

| 단계 | 구현한 내용 | 확인한 결과 |
|---|---|---|
| 1. 펌웨어 기반 | 계층 구조, 1·10·100ms 스케줄러, CAN 송수신 | PC 단위 시험, 가상 CAN 시험 |
| 2. 제어·안전·진단 | 모터 출력, 비상정지, 하트비트 감시, 기울기·충격 감지, 고장코드 | 12-11 기준 단위 시험 77/77, 라인 커버리지 91.8% |
| 3. Jetson 연결 | CAN 게이트웨이, 주행 로그 | 가상 CAN 시험 |
| 4. 원격 제어기 | Jetson JupyterLab 제어기, Pi 5 Qt 리모컨(버튼 명령을 Firestore에 기록) | Jetson 26/26, Qt 15/15 |
| 5. SayPark | Pi 5 명령 해석·칸 인식·음성, Jetson 후진 주차 판단 | 가상 환경 시험 60/60 |
| 6. 실차 연결 | CAN·I2C 배선, STM32를 거친 모터 구동, 길 영역 인식 AI | 150초 동안 두 바퀴 가까이 주행, 방지턱 4회 통과 |
| 7. 주차·웹 | 후방 카메라로 칸 찾기, 웹 명령 연결 | 웹 명령으로 빨간 칸, 직접 보낸 명령으로 보라 칸 가운데 주차 성공 |

### 실차에서 고친 주요 문제

- **차가 움직이지 않음**: 펌웨어가 모터 드라이버 채널 일부만 사용 → 8~13번 채널 추가
- **상태 메시지 0x300이 나오지 않음**: CAN 송신 자리가 차면 버림 → 다음 주기에 다시 전송
- **커브와 카펫에서 길을 잘못 봄**: 점 하나로 학습 → 길 영역 전체를 라벨링해 위치 오차 0.143 → 0.030
- **비스듬한 주차**: 칸 위치·각도 계산으로 해결하지 못함 → 방향을 맞춘 뒤 색이 안 보일 때까지 후진하는 방식으로 변경, 보라·빨간 칸에서 성공
- **저녁 조명에서 길을 놓침**: 밝기·그림자를 바꾼 사진을 더해 길 인식 모델을 다시 학습
- **주행 중 갑자기 멈춤**: 초음파 센서 신호가 끊겨 STM32가 잠김 → 선을 고치고, 멈춘 이유를 웹에 표시

### 현재 상태 (2026-12-22)

| 기능 | 상태 | main 브랜치 |
|---|---|---|
| 모터 채널, CAN 재전송, IMU 각도 보정 | 실차 확인 | 있음 |
| 장애물 10cm 감속·5cm 정지 | 실차 1회 확인 | 있음 |
| 모터 드라이버 3회 연속 실패 시 고장 판정 | 단위 시험, 보드 확인 | 있음 |
| 길 영역 인식 AI, 방지턱 재시도 | 실차 확인 | 있음 |
| 색 칸 후진 주차 | 빨강·보라 실차 성공. 주황·노랑은 시험 전, 초록·파랑은 수정 필요 | 있음 |
| 여섯 색 칸 인식 AI | 빨강·보라 칸으로 실차 확인 | 있음 |
| 웹 명령으로 주행·주차 | 빨간 칸 실차 1회 성공 | 있음. 웹은 별도 저장소 |
| 주행 기록을 Firebase에 저장하고 웹에 표시 | 실차 확인 | 있음. 웹은 별도 저장소 |
| Qt 버튼으로 차 움직이기 | 구현 전 | 없음 |

### 자세한 자료

- 구현과 결과: [구현 과정](docs/record/02_implementation/README.md), [기능 개선](docs/record/03_improvement/README.md), [시험 결과](docs/record/04_results/README.md)
- 실차: [실차 주행·주차 과정](docs/record/05_vehicle/README.md), [대화 순서](docs/record/05_vehicle/conversation.md), [통신 구간별 증거](docs/record/06_evidence/README.md)
- 코드별 실행 방법: [실차 Jetson](jetson/vehicle/README.md), [실차 Pi 5](raspberrypi5/vehicle/README.md), [jetson](jetson/README.md), [jetson/saypark](jetson/saypark/README.md), [raspberrypi5](raspberrypi5/README.md), [AGV](AGV/README.md)

## 6. 아키텍처

### 6.1 시스템 아키텍처

![시스템 아키텍처](docs/architecture/system_architecture.png)

화살표 옆 글자는 주고받는 데이터, 파란 표시는 통신 방식입니다.

- **웹**: 명령 입력과 상태 표시. Firestore를 거쳐 Pi 5와 주고받음
- **Raspberry Pi 5**: 명령 해석(규칙 + LLM), 후방 카메라로 칸 인식
- **Jetson Nano**: 앞 카메라로 길 따라 주행, 주차 순서 관리
- **STM32**: 모터 구동. 장애물이나 통신 끊김이 있으면 스스로 정지
- **통신**: Pi 5 ↔ Jetson은 Wi-Fi(MQTT), Jetson ↔ STM32는 CAN 500kbit/s
- MQTT 브로커는 Pi 5에 있고, Pi 5와 Jetson의 프로그램이 각각 클라이언트로 접속합니다.
- 그림은 12-23 기준입니다. 차와 연결되지 않은 Qt 리모컨은 넣지 않았습니다.
- 확대용: [SVG](docs/architecture/system_architecture.svg)
- AI 학습 과정, Qt 리모컨, 주차 명령 처리 순서까지 담은 그림: [상세 구성](docs/architecture/agv_architecture.png)

### 6.2 애플리케이션 아키텍처

장치마다 한 장씩 나눠 그렸습니다. 상자는 프로그램 구성 요소, 화살표 옆 글자는 주고받는 데이터입니다. 그림은 12-23 코드 기준입니다.

#### Web

![Web 애플리케이션 아키텍처](docs/architecture/app_web.png)

- 화면(View) → 상태 관리(Pinia Store) → 서비스(Service) 순서로 연결
- 명령은 Firestore에 저장하고, 차량 상태와 주행 로그는 실시간으로 구독
- 날씨·장소 요청은 Express 서버가 외부 API로 전달
- 확대용: [SVG](docs/architecture/app_web.svg)

#### Firebase

![Firebase 애플리케이션 아키텍처](docs/architecture/app_firebase.png)

- `commandTable`: 명령과 처리 결과, `sensingTable`: 실시간 차량 상태
- `vehicleLogs`: 사건 기록, `vehicleRuns`: 주행별 결과와 센서 값
- 보안 규칙: 주행 명령은 관리자만, 정지 명령은 모든 회원이 보낼 수 있음
- 확대용: [SVG](docs/architecture/app_firebase.svg)

#### Raspberry Pi 5

![Raspberry Pi 5 애플리케이션 아키텍처](docs/architecture/app_raspberrypi5.png)

- `web_bridge`(웹 명령 수신, 상태 저장), `command`(명령 해석), `app`(명령·칸 정보 전달)
- `rear_node`·`slotnet`: 후방 카메라 영상에서 AI로 주차 칸 인식
- `log_hook`: 주행 로그를 정리해 Firestore에 저장. MQTT 브로커(mosquitto)도 Pi 5에서 실행
- 명령은 먼저 규칙으로 해석하고, "보라색 하네 주하해"처럼 규칙으로 이해하지 못한 문장은 LLM(`llm_client`, agv-qwen3)이 처리합니다. LLM 연결은 12-23에 넣었으며 단위 시험까지 했습니다. 12-22 ~ 12-23 실차 주행은 규칙으로 해석했습니다.
- 확대용: [SVG](docs/architecture/app_raspberrypi5.svg)

#### Jetson Nano

![Jetson Nano 애플리케이션 아키텍처](docs/architecture/app_jetson.png)

- `agv13`(`segment`, `controller`, `pilot`): 앞 카메라로 길을 인식하고 조향 계산
- `saypark_bridge`(`bridge`, `navigator`): MQTT 송수신, 주차 단계 판단
- `web_go`·`bump_drive`: 명령 실행과 길 주행, `rear_park`·`color_park`: 방향 맞춤과 후진 주차
- `pjt13_can`: STM32와 CAN 송수신, `drive_log`: 주행 기록 전송
- 확대용: [SVG](docs/architecture/app_jetson.svg)

#### STM32

![STM32 애플리케이션 아키텍처](docs/architecture/app_stm32.png)

- AUTOSAR Classic을 참고해 App / RTE / BSW / MCAL로 나눈 구조입니다. 인증받은 AUTOSAR 스택은 아닙니다.
- App: `Monitor`, `SafetyMgr`, `DriveCtrl`
- BSW: `Com`, `IoHwAb`, `Dem`, `Dcm`, `Os`, `EcuM`. `NvM`은 구현 전
- 확대용: [SVG](docs/architecture/app_stm32.svg)

#### 그림에 넣지 않은 부분

- Qt 리모컨은 버튼 명령을 Firestore에 기록하지만, 차로 보내는 기능은 구현 전입니다.
- BLE는 이번 프로젝트에서 쓰지 않습니다. Pi 5의 마이크·스피커는 실제 동작을 확인하기 전입니다.
- 웹의 AI 채팅은 현재 Firebase 프로젝트에서 동작하지 않습니다.
- 모든 장치를 한 장에 담은 12-22 그림: [전체 구성](docs/architecture/app_architecture.png)

### 6.3 주차 동작 순서

![주차 동작 순서 Flow Chart](docs/architecture/parking_flowchart.png)

웹 명령을 받아 주차를 마칠 때까지의 순서입니다. 그림의 숫자와 조건은 12-23 코드 기준입니다.

1. **명령 확인**: 규칙으로 목표 색을 알아내고, 모르는 문장은 LLM이 해석. 명령을 이해하지 못했거나 장애물·센서·통신 문제로 출발할 수 없으면 웹에 이유를 표시
2. **길 주행, 칸 찾기**: 앞 카메라로 길을 따라가며 후방 카메라로 목표 색 칸을 찾음. 180초 안에 못 찾으면 정지
3. **방향 맞추기**: 1초 정지한 뒤 칸 방향을 재고, 오차가 3.5° 이내가 될 때까지 조금씩 회전
4. **후진, 정지**: 칸 색이 안 보일 때까지 후진하고, 약 5cm 더 후진한 뒤 정지

- 회전 한도에 닿거나 더 돌면 매트를 벗어날 때는 오차가 남아 있어도 후진합니다. 이 예외는 그림에 넣지 않았습니다.
- 실차에서 주차에 성공한 색은 빨간색과 보라색입니다. 초록색과 파란색은 아직 해결하지 못했습니다.
- 확대용: [SVG](docs/architecture/parking_flowchart.svg)

## 7. 추후 개선 사항

아래 세 가지는 모두 **계획**이며 아직 구현하지 않았습니다. 지금 Jetson과 Pi 5 코드는 AUTOSAR Adaptive를 따르지 않습니다.

### 7.1 Jetson 코드의 AUTOSAR Adaptive 방식 적용

- **현재**: Python 모듈이 서로를 직접 불러 씁니다. 길 인식, 주행, 주차가 한 프로그램에서 돌고, 시작 순서와 상태 감시도 각 코드가 따로 맡습니다.
- **바꿀 점**
  - 길 인식, 주행 판단, 주차, CAN 게이트웨이를 각각 독립된 프로세스로 분리
  - 프로세스 사이는 `ara::com`과 같은 서비스 인터페이스로 연결
  - 실행 순서와 상태 감시는 실행 관리(`ara::exec`), 상태 감시(`ara::phm`) 역할로 분리
  - 제어와 통신은 C++로 옮기고, AI 추론은 별도 프로세스로 유지
- **이유**: 한 기능이 멈춰도 다른 기능에 주는 영향을 줄이고, 모델이나 카메라를 바꿀 때 해당 프로세스만 교체하기 위해서입니다.
- STM32의 비상정지와 하트비트 감시는 그대로 둡니다.

### 7.2 Raspberry Pi 5의 AUTOSAR Adaptive 방식 적용

- **현재**: `app.py` 하나가 음성, 칸 인식, 하트비트를 스레드로 실행하고, Jetson과는 정해 둔 MQTT 메시지로 주고받습니다.
- **바꿀 점**
  - 명령 해석, 칸 인식, 음성 안내, 웹 연결을 서비스 단위로 분리
  - `saypark/...` 메시지를 서비스 인터페이스로 다시 정의해 Jetson과 같은 방식으로 사용
  - 로그와 상태 보고 형식을 Jetson과 통일
- **이유**: 두 보드가 같은 규칙으로 통신하면 기능을 옮기거나 추가하기 쉽고, 오래 걸리는 LLM이나 음성 처리가 칸 인식에 주는 영향도 줄일 수 있습니다.
- 순서는 Jetson에서 서비스 인터페이스를 먼저 정한 뒤 Pi 5에 적용합니다.

### 7.3 BLE 모듈을 통한 진단 PC로 통신 로그 전송

- **현재 있는 것**
  - STM32 `Dcm`이 UART(HM-10, 9600bps)로 UDS 일부 요청을 처리합니다: 고장코드 읽기·지우기, 최근 고장 기록 16줄 읽기
  - 진단 PC 도구 [agv_diag.py](tools/diag/agv_diag.py)는 고장 기록을 txt로 저장합니다. 가상 직렬 포트로만 시험했습니다.
  - CAN 통신 로그는 Jetson의 `agv_logger`가 파일로 저장합니다.
- **아직 없는 것**: PC 도구의 BLE 접속(#71), 실물 BLE 조회 확인(#75), BLE로 통신 로그 보내기
- **바꿀 점**
  - PC 도구에 BLE 접속을 추가하고 실물에서 고장코드 조회부터 확인
  - STM32에 최근 CAN 송수신 기록을 보관하고, 진단 요청으로 읽는 기능 추가
  - 평상시 CAN은 초당 약 13~15.5kbit로 BLE 모듈의 9600bps보다 많으므로, 전체가 아닌 메시지별 횟수·누락·마지막 시각과 고장 전후 기록을 전송
- **이유**: Jetson이 멈추거나 CAN이 끊겨도 STM32 쪽 통신 상태를 확인할 수 있고, 실차에서 나온 CAN 메시지 누락의 원인을 찾는 데 쓸 수 있습니다.
- 주행 명령은 지금처럼 BLE로 받지 않습니다.
