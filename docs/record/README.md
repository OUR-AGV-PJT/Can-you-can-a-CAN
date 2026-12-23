# 프로젝트 진행 기록

AGV Boost(STM32 + Jetson CAN 구조)와 SayPark 확장, 기존 관통 PJT13 원격 제어기의 기획·구현·개선·결과 자료를 모았습니다. 이미지는 실제로 실행하거나 화면을 찍어서 남겼습니다.

| 폴더 | 내용 |
|---|---|
| [01_planning](01_planning/README.md) | 기획 과정: SayPark 기획서(9쪽 이미지, PDF, 원본 docx), PJT13 GUI 기획안 |
| [02_implementation](02_implementation/README.md) | 구현 과정: 커밋 흐름, Qt 원격 제어기 실행 화면, 배선도, Jetson 실기 조사 |
| [03_improvement](03_improvement/README.md) | 기능 개선 과정: 문제 → 원인 → 수정 기록, 배선도·Pi 화면 전후 비교 |
| [04_results](04_results/README.md) | 결과: 단위 시험, SIL 시나리오, 커버리지, 보드 빌드, CI, Firestore, Pi 5 실행, WBS·이슈 |
| [05_vehicle](05_vehicle/README.md) | 실차 주행·주차 과정(12-21~23): 시스템 구성, 길 인식 학습, 문제와 수정, 시험 결과, 대화 순서 |
| [06_evidence](06_evidence/README.md) | 통신 구간별 증거: 웹부터 모터까지 시각 기록, MQTT·CAN 원문, 확인하지 못한 항목 |
| [ms_prompt](ms_prompt/README.md) | moonsyu가 Claude Code와 나눈 대화의 프롬프트 기록 |

- 기록일: 2026-12-11 (05, 06, ms_prompt는 2026-12-23까지 갱신)
- 관련 문서: [README.md](../../README.md)(현재 요약), [INITIAL-PLAN.md](../INITIAL-PLAN.md)(초기 기획서), [SAYPARK.md](../SAYPARK.md)(확장 기획), [WBS.md](../WBS.md), [FIRMWARE-RULES.md](../FIRMWARE-RULES.md), [SPEED-AND-SAFETY-TIMING.md](../SPEED-AND-SAFETY-TIMING.md)
- 코드 위치: `firmware/`(STM32), `jetson/`(게이트웨이·로그), `tools/diag/`(진단 PC), `AGV/`(기존 관통 PJT13 원격 제어기)
