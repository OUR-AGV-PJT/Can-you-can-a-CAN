# 01. 기획 과정

## 기획 흐름

| 날짜 | 단계 | 내용 | 자료 |
|---|---|---|---|
| 11-28 ~ 12-02 | AGV Boost 기획 | Jetson 한 대가 인식·판단·구동을 모두 맡는 한계 → STM32로 구동 제어 분리, CAN 연결, 부품·배선 확정 | [INITIAL-PLAN.md](../../INITIAL-PLAN.md) 1~7장 |
| 12-03 ~ 12-07 | WBS 수립 | Issue 기반 WBS, SW 선행(SIL) 순서, 기기 기준 업무 분담 | [WBS.md](../../WBS.md) |
| 12-08 ~ 12-09 | 설계 | CAN DBC, 펌웨어 계층 규칙, 대상 보드 F446RE → F103RB 변경 | [DBC.md](../../DBC.md), [FIRMWARE-RULES.md](../../FIRMWARE-RULES.md) |
| 12-10 | PJT13 GUI 기획 | Qt 원격 제어기 화면 시안 | `pjt13_gui_wireframe.png` |
| 12-10 | SayPark 확장 기획 (PJT12 기획서) | Pi 5를 세 번째 CAN 노드로 추가해 음성으로 목적지 칸 지시. 검토 후 W4(#91~#95)로 반영 | 아래 이미지, [SAYPARK.md](../../SAYPARK.md) |

## SayPark 기획서 (임베디드 관통 PJT12, 서울 20반)

- 원본: [SayPark_기획서_PJT12.docx](SayPark_기획서_PJT12.docx), PDF: [SayPark_기획서_PJT12.pdf](SayPark_기획서_PJT12.pdf)

| 쪽 | 내용 |
|---|---|
| ![p1](saypark_plan_p01.png) | 1. 데모 기반 서비스 분석, 2. 서비스 기획 |
| ![p2](saypark_plan_p02.png) | 2. 서비스 기획 (시스템 도식도, 기술 스택) |
| ![p3](saypark_plan_p03.png) | 3. AI 서비스 기획 |
| ![p4](saypark_plan_p04.png) | 4. 레퍼런스, 5. 관통 PJT 진행 내역 |
| ![p5](saypark_plan_p05.png) | 6. 시스템 설계: 6.1 노드별 역할, 6.2 두 카메라 병렬 처리, 6.3 CAN 메시지 추가 |
| ![p6](saypark_plan_p06.png) | 6.4 안전 원칙, 6.5 추가 부품 |
| ![p7](saypark_plan_p07.png) | 7. LLM 비교: 7.1 실험 방법, 7.2 기본 모델 비교 |
| ![p8](saypark_plan_p08.png) | 7.3 Modelfile 전/후, 7.4 일반화 확인, 8.1 단계별 계획 |
| ![p9](saypark_plan_p09.png) | 8.2 미확정 사항 |

### 기획서 검토에서 보완한 점 (SAYPARK.md에 반영)

- 일정: 기존 WBS(12-23 종료) 뒤에 5~8단계가 붙어 필수·선택 범위를 나눔
- 갈림길 경로 선택: PJT08 주행은 선 하나만 따라가므로 범위 축소 또는 별도 작업으로 표시
- Pi 정지 요청(0x111): STM32 수신·원인 코드·해제 조건이 필요, 기존 0x110과 ID를 나누는 이유 명시
- 음성 "정지"는 STT를 거쳐 1~2초 걸리는 편의 기능이며 비상정지를 대신하지 않음
- LLM 응답 시간은 PC 측정값이라 Pi 5에서 5초를 넘으면 0.6b 또는 규칙 기반으로 전환

## PJT13 GUI 기획안

![PJT13 GUI 기획안](pjt13_gui_wireframe.png)

- 생성 스크립트: [pjt13_make_wireframe.py](pjt13_make_wireframe.py)
