# 03. 기능 개선 과정

구현 중 발견한 문제와 원인, 수정 내용을 순서대로 정리했습니다.

| # | 날짜 | 문제 | 원인 | 개선 | 커밋 |
|---|---|---|---|---|---|
| 1 | 12-09 | 대상 보드 변경 | 보유 보드가 NUCLEO-F103RB | F446RE → F103RB로 CubeMX·문서 변경 | 5038840, 549b045 |
| 2 | 12-09 | Windows에서 `can.h`와 `Can.h` 충돌 | 대소문자를 구분하지 않는 파일 시스템 | 우리 MCAL 파일에 `Mcal_` 접두어, CubeMX 주변장치별 파일 분리 유지 | afe71a4 |
| 3 | 12-09 | `CAN_MAX_DLC` 이름 충돌 | Linux 헤더에 같은 이름 | `CAN_DATA_LENGTH_MAX`로 변경 | c4fe1fc |
| 4 | 12-09 | CLion에서 헤더·Rte.c가 "타겟에 속하지 않음" | CMake 대상 구성 부족 | 루트 CMake, FW_TARGET 자동 선택, 공통 층 라이브러리 `fw_core` | 48e80b9, 3641c3f, 883bf8d |
| 5 | 12-09 | 진단 도구가 삭제 실패를 성공으로 표시 | SEQ를 초 단위 시각으로 만들어 재전송으로 오인 | SEQ와 내용이 모두 같을 때만 재전송, 무작위 SEQ, 응답 종류 검사 | b8530b1 |
| 6 | 12-09 | cppcheck 지적 2건 | Com 송신 초기화, 변수 범위 | 초기화와 범위 수정 | 9485760 |
| 7 | 12-09 | **BSW가 App을 직접 호출** (계층 규칙 위반) | EcuM·Os_Cfg가 App 함수를 부름 | App 호출을 `Rte_Start`·`Rte_Run10ms`로 옮김, 규칙 문서 3.1 갱신 | 82239b5 |
| 8 | 12-09 | 하트비트 200ms 근거 부족 | 차량 속도 기준 검토 없음 | 모터·스프로킷으로 속도(약 7~8cm/s) 계산, 200ms 동안 이동 약 1.8cm 확인, 속도 비례 기준 검토 | 0fafe47, 2cdf355 |
| 9 | 12-09 | 배선도가 F446RE 핀 그대로 | 보드 변경 후 그림 미갱신 | I2C3(PA8·PC9) → I2C1(PB6·PB7), 그림 4종 갱신 | 03c35ae |
| 10 | 12-10 | 실물 모터가 돌지 않을 구동 방식 | Adafruit 방식(채널 8~13)으로 가정 | Jetson 실기 `motor.py` 확인 후 Waveshare 방식(채널 0~3)으로 변경 | 53ef722 (#89) |
| 11 | 12-10 | SayPark 기획서의 일정·안전 공백 | 정지 요청 해제, 음성 정지 지연, 갈림길 경로 미정 | SAYPARK.md 보완, W4 Issue로 분리 | 1045dab |
| 13 | 12-11 | 고장코드만으로는 언제·어디서·왜 났는지 모름 | DTC는 상태 비트와 횟수만 보관 | 고장 발생·해소 순간의 시각과 측정값을 Dem에 16줄 기록, 진단 0xBA로 읽어 PC txt 저장, SIL은 직접 기록 (#82) | c17b813 |
| 12 | 12-11 | Pi 5에서 Qt 화면 한글이 네모로 표시 | 한글 글꼴 미설치 | Pi 5에 `fonts-noto-cjk` 설치, `run_on_pi.sh`에 글꼴 설치 단계 추가 | - |

## 배선도 F446RE → F103RB (#9)

| 구분 | 변경 전 (F446RE) | 변경 후 (F103RB) |
|---|---|---|
| 실제 배선도 | ![](wiring_f446_to_f103/real_before_F446RE.png) | ![](wiring_f446_to_f103/real_after_F103RB.png) |
| 가상 배선도 | ![](wiring_f446_to_f103/diagram_before_F446RE.png) | ![](wiring_f446_to_f103/diagram_after_F103RB.png) |
| 결합 예시 | ![](wiring_f446_to_f103/example_before.png) | ![](wiring_f446_to_f103/example_after.png) |

## Pi 5 Qt 화면 한글 글꼴 (#12)

| 변경 전 (한글이 네모로 표시) | 변경 후 (한국어 설치) |
|---|---|
| ![](pi5_korean_font/before_korean_font_missing.png) | ![](pi5_korean_font/after_korean_font_installed.png) |

- 상태 표시줄, 카드 오른쪽 "최근 15개", LLM 입력 예시 문구가 바르게 보입니다.
