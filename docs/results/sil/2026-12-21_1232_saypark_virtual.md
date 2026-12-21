# SayPark SIL 시험 결과 (2026-12-21 12:32) - 가짜 ECU

- 구성: `raspberrypi5/saypark_pi` SayParkNode → LocalBus → `jetson/saypark` SayParkBridge → `jetson/gateway_py` CanGateway + AutoDriver(20Hz) ↔ python-can virtual 버스 ↔ 가짜 ECU(`FakeEcu`)
- 주의: 가짜 ECU는 펌웨어 SafetyMgr 상태 전이만 흉내 냅니다. 로직 확인용이며 지연 값은 실제 펌웨어 값이 아닙니다. 실제 펌웨어(`ecu_sim`, vcan0) 결과는 SayPark CI의 `sil-saypark` 아티팩트로 확인합니다.
- 실행: `python jetson/saypark/tests/sil_saypark.py --virtual`
- 실행 환경: Windows-11-10.0.26300-SP0 / Python 3.12.10 / python-can 4.7.0 / virtual 버스
- Pi ↔ Jetson 구간은 MQTT 대신 같은 프로세스의 LocalBus라 Wi-Fi 지연이 들어가지 않습니다.
- 결과: 37/37 통과

| 시나리오 | 판정 항목 | 결과 | 측정값 |
|---|---|---|---|
| P0 준비 | ECU_STATUS 수신·NORMAL | PASS | 422ms |
| P0 준비 | 선 가운데 주행 → 모터 40/40 | PASS | 78ms |
| P0 준비 | 브리지가 Pi 하트비트 수신 (pi_link) | PASS | 0ms |
| P0 준비 | Pi 노드가 NAV_STATUS 수신 | PASS | 0ms |
| P1 목표 칸 정지 | 음성 '2번 칸에 주차해' → NAV_GOAL park 2 → MOVING | PASS | 0ms |
| P1 목표 칸 정지 | 멀리 보임(near 0.2) → MOVING 유지 | PASS | MOVING |
| P1 목표 칸 정지 | near 0.6 → APPROACH | PASS | 109ms |
| P1 목표 칸 정지 | APPROACH 감속 (speed_scale 0.5) → 모터 20/20 | PASS | 47ms (20, 20) |
| P1 목표 칸 정지 | APPROACH 중에는 정지 요청 없음 | PASS |  |
| P1 목표 칸 정지 | near 0.92 → ARRIVED | PASS | 156ms |
| P1 목표 칸 정지 | CAN STOP_REQUEST 1 (StopReason OPERATOR) | PASS | 156ms 이유=OPERATOR |
| P1 목표 칸 정지 | STM32 ESTOP_STATUS 활성 (원인 STOP_REQUEST) | PASS | 칸 인식부터 172ms |
| P1 목표 칸 정지 | 모터 0 | PASS | 16ms |
| P1 목표 칸 정지 | Pi NAV_STATUS: ARRIVED, estop STOP_REQUEST | PASS | 62ms |
| P1 목표 칸 정지 | Pi 안내 '2번 칸에 도착했습니다.' | PASS |  |
| P1 목표 칸 정지 | 도착 뒤 정지 유지 (0.5초) | PASS |  |
| P1 목표 칸 정지 | 음성 '다시 출발' → PI_STOP false → CAN STOP_REQUEST 0 | PASS | 0ms |
| P1 목표 칸 정지 | ESTOP 해제 (AutoDriver STOP 명령 → READY) | PASS | 31ms 원인=NONE |
| P1 목표 칸 정지 | 재출발 → 모터 40/40 | PASS | 해제 요청부터 94ms |
| P1 목표 칸 정지 | Navigator 목표 비움 → IDLE | PASS | IDLE |
| P2 Pi 하트비트 단절 | 목표 park 3 → MOVING | PASS | 0ms |
| P2 Pi 하트비트 단절 | 하트비트 중단 → PI_LOST (기준 500ms, 허용 400~800ms) | PASS | 422ms (기준 500ms + 하트비트·판단 주기 100ms씩) |
| P2 Pi 하트비트 단절 | pi_link False·목표 취소 (goal_slot 없음) | PASS |  |
| P2 Pi 하트비트 단절 | 정지 요청 없음 (CAN STOP_REQUEST 송신 0건, stop_requested False) | PASS | 0건 |
| P2 Pi 하트비트 단절 | ESTOP 비활성 유지 (단절 뒤 1초) | PASS | NORMAL |
| P2 Pi 하트비트 단절 | 선 따라가기 주행 계속 (모터 40/40) | PASS | (40, 40) |
| P2 Pi 하트비트 단절 | Pi NAV_STATUS: PI_LOST, pi_link false | PASS | 0ms |
| P2 Pi 하트비트 단절 | 하트비트 재개 → pi_link 복구 | PASS | 0ms |
| P2 Pi 하트비트 단절 | '선 따라서 그냥 가' → IDLE | PASS | 0ms |
| P3 Pi 음성 정지 | '멈춰' → 키워드 정지 (LLM 안 거침) | PASS | 해석 0.0ms |
| P3 Pi 음성 정지 | PI_STOP true → VOICE_STOP | PASS | VOICE_STOP |
| P3 Pi 음성 정지 | 1회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 15ms / 모터 0 15ms / 해제 16ms |
| P3 Pi 음성 정지 | 2회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 16ms / 모터 0 16ms / 해제 15ms |
| P3 Pi 음성 정지 | 3회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 16ms / 모터 0 16ms / 해제 16ms |
| P3 Pi 음성 정지 | 4회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 15ms / 모터 0 15ms / 해제 16ms |
| P3 Pi 음성 정지 | 5회: PI_STOP true → STOP_REQUEST 1 → ESTOP(STOP_REQUEST) → PI_STOP false → 해제 | PASS | ESTOP 15ms / 모터 0 15ms / 해제 16ms |
| P3 Pi 음성 정지 | 반복 뒤 정지 요청 남지 않음 | PASS |  |

## P3 음성 정지 지연 (5회)

기준 시각: Pi 노드가 "멈춰"를 받은 때(해석 포함). 해제는 PI_STOP false를 보낸 때부터 잽니다.

| 구간 | 평균(ms) | 최소(ms) | 최대(ms) |
|---|---|---|---|
| CAN STOP_REQUEST 1 송신 | 0.0 | 0.0 | 0.0 |
| ESTOP_STATUS 활성 수신 | 15.4 | 15.0 | 16.0 |
| MOTOR_STATUS 0/0 수신 | 15.4 | 15.0 | 16.0 |
| 해제: ESTOP 비활성 수신 | 15.8 | 15.0 | 16.0 |
| 해제: 모터 40/40 복귀 | 109.4 | 94.0 | 141.0 |

## CAN STOP_REQUEST(0x110) 기록

| 시각(s) | StopRequest | StopReason |
|---|---|---|
| 0.000 | 1 | OPERATOR |
| 0.594 | 0 | NONE |
| 2.704 | 1 | OPERATOR |
| 3.016 | 0 | NONE |
| 3.422 | 1 | OPERATOR |
| 3.735 | 0 | NONE |
| 4.125 | 1 | OPERATOR |
| 4.438 | 0 | NONE |
| 4.829 | 1 | OPERATOR |
| 5.141 | 0 | NONE |
| 5.579 | 1 | OPERATOR |
| 5.891 | 0 | NONE |

## 미해결

- 표지판 정지와 음성 정지 공존: 게이트웨이의 정지 요청은 하나(`request_stop`/`release_stop`)라, 표지판 처리(StopSignHandler)가 hold 뒤 `release_stop()`을 부르면 음성 정지·목표 칸 정지 요청도 같이 풀립니다. 요청자별로 정지를 따로 들고 있으려면 게이트웨이 수정이 필요해 이번 시험 범위 밖입니다. 미해결, 게이트웨이 담당자 협의 필요(#110).
