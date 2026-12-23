# WBS 운영 방법

- 프로젝트 보드: [WBS (OUR-AGV-PJT Projects #1)](https://github.com/orgs/OUR-AGV-PJT/projects/1)
- 기간: 2026-12-03 ~ 12-23 (D1–D15, 평일 기준), 2인
- 확장(W4, SayPark): 담당 moonsyu. 구현은 12-21부터 12-23까지 진행했습니다. 기획은 [SAYPARK.md](SAYPARK.md)
- 원칙: WBS는 GitHub Issue로 관리하고, 진행 상태는 **커밋·푸시로 갱신**합니다.

## 간트차트

![WBS 간트차트](wbs/wbs_gantt_summary.png)

- 2026-12-23 기준입니다. "완료"는 이슈를 닫은 작업, "대기"는 이슈가 열려 있는 작업입니다. W1~W3에 남아 있던 이슈는 12-23에 moonsyu 확인으로 한꺼번에 닫았습니다.
- #29(종단 저항 측정), #78(SIL·실차 로그 비교), #81(결과 링크 정리), #86(PJT08 코드 이전)은 저장소에 결과 기록이 없으며, moonsyu 결정으로 닫았습니다.
- 열어 둔 작업: 선택 과제인 `/dev/agv` 드라이버 #16~#23
- 제외한 작업(차트에 없음): 블루투스를 쓰지 않기로 해 #75(BLE 고장코드 조회), 로봇팔을 빼서 #77(로봇팔 충돌 확인)
- 날짜는 W1~W3은 계획, W4는 실제 커밋 기준입니다.
- 요약(1.1 단계까지): [이미지](wbs/wbs_gantt_summary.png), [엑셀](wbs/wbs_gantt_summary.xlsx)
- 전체 작업: [이미지](wbs/wbs_gantt_full.png), [엑셀](wbs/wbs_gantt_full.xlsx)

## 업무 분담

기기 기준으로 나눕니다. STM32 펌웨어는 moonsyu, Jetson(응용·커널)은 jiminw00가 맡고, 양쪽 결과물이 모두 필요한 작업은 함께 합니다.

| 주차 | moonsyu (STM32) | 공동 | jiminw00 (Jetson) |
|---|---|---|---|
| W1 | 계층 구조·스케줄러 #31~33<br>CAN 패킹·CAN MCAL #36<br>PC용 SIL MCAL #47 | CAN DBC 정의 #43~46<br>부품 구매 #70<br>vcan 양방향 시험 #38 | CAN 게이트웨이 #37<br>(선택) `/dev/agv` 선행 개발 #18·20·22 |
| W2 | 모터 제어 #48~50<br>하트비트·비상정지 #51~54<br>IMU 자세 감지 #55·56<br>고장코드·BLE 프로토콜 #57·58<br>안전 단위 테스트 #66 | SIL 시나리오 시험 #68·69 | 카메라 → 주행 명령 #60~62<br>상태 표시·주행 로그 #63~65<br>PC 진단 조회 도구 #59<br>GitHub Actions CI #67 |
| W3 | HAL CAN MCAL 이식 #41<br>핀·종단 저항 확인 #28·29<br>모터·센서 실측 #73·74 | I2C 점유 해제 #72<br>실제 버스 왕복 #42<br>실차 시험 #76·78<br>시연·문서 #79~81 | `can0` 설정 #30<br>BLE 조회 실측 #75<br>로봇팔 충돌 확인 #77<br>(선택) `/dev/agv` 실기 검증 #19·21·23 |
| W4 (SayPark) | 전체: Pi 5 노드, Jetson 연결, 색 칸 인식, 후진 주차 #91~#95, #128 | - | - |

- CAN은 양쪽에 걸칩니다. STM32 쪽(컨트롤러 설정, 패킹, 타임아웃)은 moonsyu, Jetson 쪽(게이트웨이, `can0`)은 jiminw00가 맡고, DBC와 버스 시험은 함께 맞춥니다.
- 각 Issue의 담당자와 본문 `## 일정·담당`의 이름이 이 표와 같습니다.
- W4(SayPark 확장)는 moonsyu가 맡았습니다. Issue 본문에는 처음 만들 때의 "담당 미정"이 남아 있습니다.
- Pi 5는 CAN 대신 Wi-Fi(MQTT)로 연결했으므로 #96(Pi CAN 연결), #99(DBC 확장), #102(STM32 정지 요청 수신)는 구현하지 않고 닫았습니다.
- 지금 동작에 필요하지 않은 #113, #114, #115, #121도 하지 않기로 하고 닫았습니다. 이슈별 근거는 [대화 기록](record/05_vehicle/conversation.md)의 "W4 남은 이슈 정리 근거"에 있습니다.

## 진행 순서 (SW 선행)

하드웨어(SN65HVD230·USB2CAN)가 준비되기 전에는 SW만으로 기능을 완성하고, 3주차에 실물로 옮깁니다.

| 주차 | 기간 | 목표 | 상위 Issue |
|---|---|---|---|
| W1 | 12-03 ~ 12-09 (D1–D5) | CAN DBC, STM32 계층 구조, 가상 CAN(SIL) 왕복 | 1.1 #2, 1.2 #3, 1.3 #4, (선택) F14-A #16 |
| W2 | 12-10 ~ 12-16 (D6–D10) | 모터·비상정지·IMU·고장코드·카메라·로그 기능을 SIL에서 구현, CI | 2.1 #6, 2.2 #7, 2.3 #8, 2.4 #12, 2.5 #9, 2.6 #10, 2.7 #13, 2.8 #11 |
| W3 | 12-17 ~ 12-23 (D11–D15) | 실물 배선, STM32 이식, 실차 검증, 시연 | 3.1 #1, 3.2 #5, 3.3 #71, (선택) F14-B #17, 3.4 #14, 3.5 #15 |
| W4 | 기획 12-10 ~ 12-11, 구현 12-21 ~ 12-23 (W3와 병행) | SayPark 확장: Pi 5 노드, 음성 명령, 색 칸 인식, 목표 칸 주행 | 4.0 #91, 4.1 #92, 4.2 #93, 4.3 #94, 4.4 #95, (개선) 원격 LLM #128 |

- 부품 구매(#70)는 1주차에 주문해 2주차 안에 받습니다.
- F14(`/dev/agv`)는 선택 과제입니다. 일정이 밀리면 가장 먼저 제외합니다.
- W4는 W1~W3(AGV Boost) 완료를 전제로 합니다. W3 일정에 영향을 주지 않도록, 병행하더라도 실차 검증(3.4)을 먼저 끝냅니다.

### SIL(Software-in-the-Loop) 구조

```
[Jetson 게이트웨이(Python)] ⇄ vcan0 ⇄ [STM32 앱(App/RTE/BSW) + PC용 MCAL]
                                              └ 모의 I2C·타이머·UART (센서 값 주입, 모터 출력 기록)
```

- STM32 앱 코드는 그대로 두고 **MCAL만 바꿔서** PC(Linux VM)에서 실행합니다.
- 3주차에는 MCAL을 STM32 HAL용으로, `vcan0`을 `can0`으로 바꾸기만 합니다(3.2).
- 2주차에 만든 시나리오 스크립트(2.8)를 실차 시험(3.4)에서 그대로 다시 씁니다.

## 커밋으로 WBS 갱신

| 하고 싶은 것 | 커밋 메시지 | 결과 |
|---|---|---|
| 작업 시작·진행 기록 | `Refs #31` | Issue에 커밋이 연결되고, 상태가 Todo → **In Progress**(상위 Issue 포함) |
| 하위 작업 완료 | `Closes #31` (main에 푸시) | Issue가 닫히고 상태 **Done**, 상위 Issue의 진행률 증가 |
| 상위 작업 완료 | `Closes #3` | 모든 하위 Issue를 닫은 뒤 상위도 닫음 |

- Issue 번호는 **하위 Issue(실제 작업 단위)** 를 적습니다. 상위는 자동으로 따라옵니다.
- 한 커밋에 여러 번호를 적어도 됩니다: `Refs #36, #47`
- `Closes`·`Fixes`·`Resolves`는 **main 브랜치에 들어갈 때만** Issue를 닫습니다. 다른 브랜치라면 PR 본문에 `Closes #31`을 적고 병합하면 됩니다.
- PR을 Issue에 연결하면 In Progress, 병합하면 Done이 됩니다(프로젝트 기본 자동화).

### 커밋 메시지 예시

```
DBC에서 C 패킹·언패킹 코드 생성 스크립트 추가

- tools/dbc2c.py: can/control.dbc를 읽어 control.h/.c 생성
- 이유: STM32와 Jetson의 신호 정의를 한 곳(DBC)에서만 관리하기 위해

Refs #36
```

```
SocketCAN MCAL로 SIL 실행 확인

- mcal/host/can_socket.c: vcan0 송수신 구현
- 20ms DRIVE_CMD 수신과 100ms ECU_STATUS 송신 확인

Closes #47
```

## 하위 작업 추가

- 상위 Issue 본문의 `## 작업` 목록에 한 줄을 추가하면 `Sub-issue 자동 생성` 워크플로가 하위 Issue를 만들고 연결합니다.
- 제목은 상위 번호를 따라 `[W2][2.1.4] ...` 형식으로 붙습니다.
- 새 하위 Issue는 프로젝트에 자동으로 추가됩니다. 시작일·목표일은 보드에서 입력합니다.

## 자동화 목록

| 자동화 | 위치 | 동작 |
|---|---|---|
| Sub-issue 자동 생성 | `.github/workflows/sub-issues.yml` | 상위 Issue `## 작업` 목록 → 하위 Issue 생성·연결 |
| WBS 상태 동기화 | `.github/workflows/wbs-status.yml` | 커밋의 `#번호` → In Progress (상위 포함) |
| 프로젝트 기본 자동화 | 프로젝트 Workflows | Issue 닫힘 → Done, PR 연결 → In Progress, PR 병합 → Done, 하위 Issue 자동 추가 |

### WBS 상태 동기화 설정 (최초 1회)

`GITHUB_TOKEN`은 조직 프로젝트를 고칠 수 없어서, 프로젝트 권한이 있는 토큰을 저장소 Secret으로 등록해야 합니다. 등록 전에는 이 워크플로만 건너뛰고 나머지는 그대로 동작합니다.

1. GitHub → Settings → Developer settings → Personal access tokens에서 토큰 발급
   - Classic: `repo`, `project` 권한
   - Fine-grained: 리소스 소유자 `OUR-AGV-PJT`, Organization 권한 Projects 읽기·쓰기, 저장소 Issues 읽기
2. 저장소 Settings → Secrets and variables → Actions → `New repository secret`
   - 이름: `PROJECT_TOKEN`, 값: 발급한 토큰
