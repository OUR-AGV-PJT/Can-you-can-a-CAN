# 04. 결과

2026-12-11에 직접 실행하거나 CI 결과를 찍은 자료입니다. 원문 출력은 `logs/` 폴더에 있습니다.

## 요약

| 항목 | 결과 | 자료 |
|---|---|---|
| 펌웨어 단위 시험 (Unity, 9개 묶음) | **77/77 통과** | [firmware_unit_tests.png](firmware_unit_tests.png) |
| SIL 시나리오 (ecu_sim + vcan0, CI) | **25/25 통과** (3회 반복 시 75/75). 비상정지 56ms, 하트비트 끊김 198ms(기준 200ms) | [ci_sil_scenario.png](ci_sil_scenario.png), [docs/results/sil](../../results/sil) |
| 커버리지 (App·Bsw, lcov) | **라인 91.8%, 함수 91.6%** | [ci_coverage.png](ci_coverage.png) |
| 보드 빌드 (arm-none-eabi-gcc) | FLASH 38,264B / 128KB (29.2%), RAM 3,264B / 20KB (15.9%) | [ci_board_build.png](ci_board_build.png) |
| GitHub Actions 펌웨어 CI | unit-test, static-analysis(cppcheck), board-build, sil-scenario 모두 성공 | [ci_firmware_run_summary.png](ci_firmware_run_summary.png) |
| PJT13 Qt 제어기 시험 | **15/15 통과**, 업로드 경로 시험 통과 | [qt_test_gui.png](qt_test_gui.png), [qt_test_upload.png](qt_test_upload.png) |
| PJT13 Jetson 제어기 시험 (모의 하드웨어) | **26/26 통과** | [jetson_controller_test.png](jetson_controller_test.png) |
| Pi 5 Qt 제어기 실행 | Firebase 연결, LLM Ready, 한글 정상 표시 (8GB, Debian 13, PySide6 6.12.1) | [pi5_qt_controller_run.png](pi5_qt_controller_run.png), [PJT13 기록본](pi5_qt_controller_run_pjt13.png) |
| Pi 5 LLM 실측 (PJT12) | agv-qwen3 평균 6.15초, 완전 일치 75% → SayPark 5초 목표 초과 | PJT12 저장소 fe55df0 |
| Jetson 키트 실행 (PJT13) | 키트에서 모의 하드웨어 시험 26/26, 노트북 GUI 카메라 실시간 영상, RoadNet CUDA 추론 약 21ms·30fps | [AGV/README.md](../../../AGV/README.md) |
| 고장 기록 txt (#82) | CI SIL 31/31 통과. S6에서 진단 도구가 0xBA로 6줄을 txt에 저장, ecu_sim 직접 기록과 일치 | [sil_fault_log.png](sil_fault_log.png), [docs/results/sil](../../results/sil) |
| Firestore 업로드 | `commandTable` 컬렉션 기록 확인 (PJT13) | [firestore_upload.jpg](firestore_upload.jpg) |

## 펌웨어

| 단위 시험 | SIL 시나리오 |
|---|---|
| ![](firmware_unit_tests.png) | ![](ci_sil_scenario.png) |

| 커버리지 | 보드 빌드 |
|---|---|
| ![](ci_coverage.png) | ![](ci_board_build.png) |

![CI 실행 요약](ci_firmware_run_summary.png)

## 기존 관통 PJT13 원격 제어기

| Qt 제어기 시험 | Jetson 제어기 시험 |
|---|---|
| ![](qt_test_gui.png) | ![](jetson_controller_test.png) |

| Pi 5 실행 (Raspberry Pi Connect) | Firestore |
|---|---|
| ![](pi5_qt_controller_run.png) | ![](firestore_upload.jpg) |

## 프로젝트 관리 (WBS·Issue·PR·CI)

| 자료 | 내용 |
|---|---|
| ![](project_management/wbs_board.png) | WBS 보드 상위 작업 상태 (보드가 비공개라 `gh project item-list`로 기록) |
| ![](project_management/issues_W4_saypark.png) | W4 SayPark Issue 35개 (#91~#125) |
| ![](project_management/issue_89_motor_channel.png) | #89 모터 채널 확인과 진행 댓글 |
| ![](project_management/pr_126_saypark_merge.png) | PR #126 SayPark 반영 병합 |
| ![](project_management/ci_actions_list.png) | GitHub Actions 실행 목록 |

- WBS 보드의 상위 작업 상태가 대부분 Todo로 남아 있습니다. 커밋으로 상태를 바꾸는 워크플로에 필요한 `PROJECT_TOKEN` Secret이 아직 없어서입니다([WBS.md](../../WBS.md) 설정 방법 참고).

## 아직 없는 결과

- 실물 STM32·CAN 왕복, 모터 회전 방향, 실차 주행 시험(W3)
- Pi 5를 CAN 노드로 연결한 SayPark 기능(W4)
- PJT13 키트 모터 시험(수동 버튼, 트랙 자동 주행), 트랙 위 최종 GUI 캡처, 키트 로그 파일 확인
