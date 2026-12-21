# SayPark SIL 시험 결과 (2026-12-21 14:47) - 가짜 ECU

- 구성: `raspberrypi5/saypark_pi` SayParkNode → LocalBus → `jetson/saypark` SayParkBridge → `jetson/gateway_py` CanGateway + AutoDriver(20Hz) ↔ python-can virtual 버스 ↔ 가짜 ECU(`FakeEcu`)
- 주의: 가짜 ECU는 펌웨어 SafetyMgr 상태 전이만 흉내 냅니다. 로직 확인용이며 지연 값은 실제 펌웨어 값이 아닙니다. 실제 펌웨어(`ecu_sim`, vcan0) 결과는 SayPark CI의 `sil-saypark` 아티팩트로 확인합니다.
- 실행: `python jetson/saypark/tests/sil_saypark.py --virtual`
- 실행 환경: Windows-11-10.0.26300-SP0 / Python 3.12.10 / python-can 4.7.0 / virtual 버스
- Pi ↔ Jetson 구간은 MQTT 대신 같은 프로세스의 LocalBus라 Wi-Fi 지연이 들어가지 않습니다.
- 결과: 60/60 통과

| 시나리오 | 판정 항목 | 결과 | 측정값 |
|---|---|---|---|
| P0 준비 | ECU_STATUS 수신·NORMAL | PASS | 313ms |
| P0 준비 | 선 가운데 주행 → 모터 40/40 | PASS | 62ms |
| P0 준비 | 브리지가 Pi 하트비트 수신 (pi_link) | PASS | 0ms |
| P0 준비 | Pi 노드가 NAV_STATUS 수신 | PASS | 0ms |
| P1 주황 칸 후진 주차 | 음성 '주황색 칸에 주차해' → NAV_GOAL park color=orange → SEARCH | PASS | 0ms |
| P1 주황 칸 후진 주차 | Pi 안내 '주황색 칸을 찾아 주차합니다.' | PASS |  |
| P1 주황 칸 후진 주차 | 다른 색(파랑) 칸 → 무시, SEARCH·전진 유지 | PASS | SEARCH (40, 40) |
| P1 주황 칸 후진 주차 | 뒤 카메라에 주황 칸 → FOUND (2번 연속 확인) | PASS | 234ms |
| P1 주황 칸 후진 주차 | 발견 정지: CAN STOP_REQUEST 1 (OPERATOR) | PASS | 칸 인식부터 234ms |
| P1 주황 칸 후진 주차 | STM32 ESTOP 활성 (원인 STOP_REQUEST) | PASS | 16ms |
| P1 주황 칸 후진 주차 | 모터 0 | PASS | 0ms |
| P1 주황 칸 후진 주차 | Pi 안내 '주황색 칸을 찾았습니다...' | PASS |  |
| P1 주황 칸 후진 주차 | 정지 대기 뒤 REVERSING (설정 1.0초) | PASS | 1094ms |
| P1 주황 칸 후진 주차 | 후진 시작: CAN STOP_REQUEST 0 | PASS | 50ms |
| P1 주황 칸 후진 주차 | ESTOP 해제 (AutoDriver STOP 명령 → READY) | PASS | 16ms |
| P1 주황 칸 후진 주차 | CAN DRIVE_CMD TargetSpeed -20% · Steering 0 (음수 출력 송신) | PASS | REVERSING부터 191ms |
| P1 주황 칸 후진 주차 | ECU가 음수 출력을 받아 MOTOR_STATUS -20/-20 (후진) | PASS | 31ms (-20, -20) |
| P1 주황 칸 후진 주차 | Pi 안내 '후진을 시작합니다.' | PASS |  |
| P1 주황 칸 후진 주차 | 잠깐 놓침(0.15초) → 완료 아님, REVERSING·후진 유지 | PASS | REVERSING (-20, -20) |
| P1 주황 칸 후진 주차 | 칸이 안 보이고 0.3초 이상 → PARKED (허용 300~600ms) | PASS | 484ms |
| P1 주황 칸 후진 주차 | 주차 완료 정지: CAN STOP_REQUEST 1 (OPERATOR) | PASS | 안 보임부터 484ms |
| P1 주황 칸 후진 주차 | STM32 ESTOP 활성 (원인 STOP_REQUEST) | PASS | 0ms |
| P1 주황 칸 후진 주차 | 모터 0 (후진 멈춤) | PASS | 안 보임부터 484ms |
| P1 주황 칸 후진 주차 | Pi NAV_STATUS: PARKED, goal_color orange, estop | PASS | 94ms |
| P1 주황 칸 후진 주차 | Pi 안내 '주황색 칸에 주차했습니다.' | PASS |  |
| P1 주황 칸 후진 주차 | 주차 뒤 정지 유지 (0.5초) | PASS |  |
| P1 주황 칸 후진 주차 | 음성 '다시 출발' → CAN STOP_REQUEST 0 | PASS | 0ms |
| P1 주황 칸 후진 주차 | ESTOP 해제 | PASS | 0ms |
| P1 주황 칸 후진 주차 | 재출발 → 모터 40/40 (전진) | PASS | 78ms |
| P1 주황 칸 후진 주차 | Navigator 목표 비움 → IDLE, 덮어쓰기 없음 | PASS | IDLE |
| P2 Pi 하트비트 단절 | 목표 park green → SEARCH (전진 탐색) | PASS | 0ms |
| P2 Pi 하트비트 단절 | 하트비트 중단 → PI_LOST (기준 500ms, 허용 400~800ms) | PASS | 531ms (기준 500ms + 하트비트·판단 주기 100ms씩) |
| P2 Pi 하트비트 단절 | pi_link False·목표 취소 (goal_color 없음) | PASS |  |
| P2 Pi 하트비트 단절 | 정지 요청 없음 (CAN STOP_REQUEST 송신 0건, stop_requested False) | PASS | 0건 |
| P2 Pi 하트비트 단절 | ESTOP 비활성 유지 (단절 뒤 1초) | PASS | NORMAL |
| P2 Pi 하트비트 단절 | 선 따라가기 주행 계속 (모터 40/40) | PASS | (40, 40) |
| P2 Pi 하트비트 단절 | Pi NAV_STATUS: PI_LOST, pi_link false | PASS | 0ms |
| P2 Pi 하트비트 단절 | 하트비트 재개 → pi_link 복구 | PASS | 0ms |
| P2 Pi 하트비트 단절 | '선 따라서 그냥 가' → IDLE | PASS | 0ms |
| P3 Pi 음성 정지 | '멈춰' → 키워드 정지 (LLM 안 거침) | PASS | 해석 0.0ms |
| P3 Pi 음성 정지 | PI_STOP true → VOICE_STOP | PASS | VOICE_STOP |
| P3 Pi 음성 정지 | 1회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 16ms / 모터 0 16ms / 해제 15ms |
| P3 Pi 음성 정지 | 2회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 16ms / 모터 0 16ms / 해제 15ms |
| P3 Pi 음성 정지 | 3회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 15ms / 모터 0 15ms / 해제 16ms |
| P3 Pi 음성 정지 | 4회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 15ms / 모터 0 15ms / 해제 0ms |
| P3 Pi 음성 정지 | 5회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 16ms / 모터 0 16ms / 해제 16ms |
| P3 Pi 음성 정지 | 반복 뒤 정지 요청 남지 않음 | PASS |  |
| P4 후진 중 보호 장치 | 칸 정보 끊김: 후진 시작 (모터 -20/-20) | PASS | (-20, -20) |
| P4 후진 중 보호 장치 | SLOT_STATUS 끊김 → 즉시 PARK_FAILED (허용 200~600ms) | PASS | 281ms 이유=칸 정보 끊김 |
| P4 후진 중 보호 장치 | SLOT_STATUS 끊김 → CAN STOP_REQUEST 1 (OPERATOR) | PASS | 281ms |
| P4 후진 중 보호 장치 | SLOT_STATUS 끊김 → 모터 0 (후진 멈춤) | PASS | 끊김부터 297ms |
| P4 후진 중 보호 장치 | 하트비트는 살아 있음 (안 보임이 아니라 정보 끊김으로 판단) | PASS |  |
| P4 후진 중 보호 장치 | Pi NAV_STATUS: PARK_FAILED | PASS | 0ms |
| P4 후진 중 보호 장치 | '선 따라서 그냥 가' → IDLE·정지 해제·전진 복귀 | PASS | (40, 40) |
| P4 후진 중 보호 장치 | Pi 끊김: 후진 시작 (모터 -20/-20) | PASS | (-20, -20) |
| P4 후진 중 보호 장치 | PI_HEARTBEAT 끊김 → 즉시 PARK_FAILED (허용 400~800ms) | PASS | 515ms 이유=Pi 연결 끊김 |
| P4 후진 중 보호 장치 | PI_HEARTBEAT 끊김 → CAN STOP_REQUEST 1 (OPERATOR) | PASS | 515ms |
| P4 후진 중 보호 장치 | PI_HEARTBEAT 끊김 → 모터 0 (후진 멈춤) | PASS | 끊김부터 531ms |
| P4 후진 중 보호 장치 | 하트비트 재개 → pi_link 복구, 정지 유지 | PASS |  |
| P4 후진 중 보호 장치 | '선 따라서 그냥 가' → IDLE·정지 해제·전진 복귀 | PASS | (40, 40) |

## 후진 주차 측정 (P1·P4)

| 구간 | 측정값 |
|---|---|
| 칸 인식 → STOP_REQUEST 1 | 234ms |
| 발견 정지 대기 (FOUND → REVERSING) | 1094ms |
| REVERSING → DRIVE_CMD -20% 첫 송신 | 191ms |
| 안 보임 시작 → PARKED | 484ms |
| 안 보임 시작 → MOTOR_STATUS 0/0 | 484ms |
| SLOT_STATUS 끊김 → MOTOR_STATUS 0/0 | 297ms |
| PI_HEARTBEAT 끊김 → MOTOR_STATUS 0/0 | 531ms |

- 버스에 나간 음수 DRIVE_CMD: 156개, TargetSpeed [-20] / Steering [0] / DriveMode ['LANE_KEEP']
- 후진 판단 기준(Navigator 기본값): 발견 2번 연속, 정지 대기 1.0초, 후진 -20%·조향 0, 안 보임 0.3초 이상이면 완료, 후진 1.5초 안에 한 번은 보여야 함, 후진 상한 8초, 칸 정보 300ms

## P3 음성 정지 지연 (5회)

기준 시각: Pi 노드가 "멈춰"를 받은 때(해석 포함). 해제는 PI_STOP false를 보낸 때부터 잽니다.

| 구간 | 평균(ms) | 최소(ms) | 최대(ms) |
|---|---|---|---|
| CAN STOP_REQUEST 1 송신 | 0.0 | 0.0 | 0.0 |
| ESTOP_STATUS 활성 수신 | 15.6 | 15.0 | 16.0 |
| MOTOR_STATUS 0/0 수신 | 15.6 | 15.0 | 16.0 |
| 해제: ESTOP 비활성 수신 | 12.4 | 0.0 | 16.0 |
| 해제: 모터 40/40 복귀 | 118.8 | 63.0 | 187.0 |

## CAN STOP_REQUEST(0x110) 기록

| 시각(s) | StopRequest | StopReason |
|---|---|---|
| 0.000 | 1 | OPERATOR |
| 1.094 | 0 | NONE |
| 2.797 | 1 | OPERATOR |
| 3.391 | 0 | NONE |
| 5.594 | 1 | OPERATOR |
| 5.907 | 0 | NONE |
| 6.391 | 1 | OPERATOR |
| 6.704 | 0 | NONE |
| 7.079 | 1 | OPERATOR |
| 7.391 | 0 | NONE |
| 7.829 | 1 | OPERATOR |
| 8.141 | 0 | NONE |
| 8.563 | 1 | OPERATOR |
| 8.875 | 0 | NONE |
| 9.094 | 1 | OPERATOR |
| 10.094 | 0 | NONE |
| 10.797 | 1 | OPERATOR |
| 10.813 | 0 | NONE |
| 11.079 | 1 | OPERATOR |
| 12.094 | 0 | NONE |
| 13.000 | 1 | OPERATOR |
| 13.094 | 0 | NONE |

## 미해결

- 주행 루프 연결: 이 시험의 DecisionLoop(하네스)가 `bridge.poll_drive_override()`를 읽어 `CanGateway.set_drive()`로 후진 출력을 보냅니다. 실제 주행 루프(AutoDriver, `jetson/gateway_py`)에는 이 연결이 없으므로 담당자 협의가 필요합니다. 연결이 없으면 브리지는 후진하지 않고 정지 요청을 유지한 채 PARK_FAILED로 끝납니다.
- 가짜 ECU는 펌웨어 DriveCtrl의 램프(10ms당 5%)·출력 상한·조향/2를 흉내 내지 않습니다. 음수 출력 처리는 실제 펌웨어(ecu_sim) 결과로 다시 확인해야 합니다.
- 표지판 정지와 음성 정지 공존: 게이트웨이의 정지 요청은 하나(`request_stop`/`release_stop`)라, 표지판 처리(StopSignHandler)가 hold 뒤 `release_stop()`을 부르면 음성 정지·목표 칸 정지 요청도 같이 풀립니다. 요청자별로 정지를 따로 들고 있으려면 게이트웨이 수정이 필요해 이번 시험 범위 밖입니다. 미해결, 게이트웨이 담당자 협의 필요(#110).
