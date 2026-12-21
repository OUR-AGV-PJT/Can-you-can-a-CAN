# 명령 해석 평가 결과 (rules-only)

- 일시: 2026-12-21 12:26
- 실행 환경: Windows-11-10.0.26300-SP0 / Python 3.12.10
- 문장: 42개 (기본 20개, 처음 보는 표현 22개), 반복 1회

| 구분 | 문장 수 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(ms) | 최대 응답(ms) | LLM 호출 |
|---|---|---|---|---|---|---|---|
| 전체 | 42 | 76% | 87% | 74% | 0.014 | 0.080 | 0 |
| 기본 | 20 | 100% | 100% | 100% | 0.014 | 0.080 | 0 |
| 처음 보는 표현 | 22 | 55% | 74% | 50% | 0.013 | 0.065 | 0 |

## 문장별

| # | 구분 | 문장 | 정답 | 결과 | 일치 | 해석 | ms |
|---|---|---|---|---|---|---|---|
| 1 | 기본 | 3번 칸에 주차해 | park 3 | park 3 | O | rules | 0.080 |
| 2 | 기본 | 1번 칸에 세워 줘 | park 1 | park 1 | O | rules | 0.014 |
| 3 | 기본 | 칠번 자리로 가 | park 7 | park 7 | O | rules | 0.011 |
| 4 | 기본 | 9번 칸에 주차해 줘 | park 9 | park 9 | O | rules | 0.009 |
| 5 | 기본 | 두 번 칸에 대 줘 | park 2 | park 2 | O | rules | 0.010 |
| 6 | 기본 | 빨간 칸은 피해서 4번 칸에 주차해 | park 4 -red | park 4 -red | O | rules | 0.015 |
| 7 | 기본 | 그린 존은 피하고 1번 칸으로 | park 1 -green | park 1 -green | O | rules | 0.012 |
| 8 | 기본 | 파란 칸 피해 | avoid -blue | avoid -blue | O | rules | 0.012 |
| 9 | 기본 | 노란 칸이랑 초록 칸은 빼고 가 | avoid -yellow,green | avoid -yellow,green | O | rules | 0.015 |
| 10 | 기본 | 다시 출발 | resume | resume | O | rules | 0.010 |
| 11 | 기본 | 계속 가 | resume | resume | O | rules | 0.009 |
| 12 | 기본 | 출발해 줘 | resume | resume | O | rules | 0.008 |
| 13 | 기본 | 지금 상태 알려 줘 | status | status | O | rules | 0.011 |
| 14 | 기본 | 지금 뭐 하고 있어 | status | status | O | rules | 0.011 |
| 15 | 기본 | 선 따라서 그냥 가 | go | go | O | rules | 0.011 |
| 16 | 기본 | 정지 | stop | stop | O | keyword | 0.005 |
| 17 | 기본 | 멈춰 | stop | stop | O | keyword | 0.004 |
| 18 | 기본 | 스톱 스톱 | stop | stop | O | keyword | 0.004 |
| 19 | 기본 | 오늘 점심 뭐야 | unknown | unknown | O | rules | 0.011 |
| 20 | 기본 | 10번 칸에 주차해 | unknown | unknown | O | rules | 0.013 |
| 21 | 처음 | 셋째 자리에 넣어 줘 | park 3 | unknown | △ | rules | 0.013 |
| 22 | 처음 | 다섯째 칸으로 들어가 | park 5 | unknown | △ | rules | 0.011 |
| 23 | 처음 | 넷째 칸 부탁해 | park 4 | unknown | △ | rules | 0.010 |
| 24 | 처음 | 일곱 번째 칸에 차 대 | park 7 | park 7 | O | rules | 0.010 |
| 25 | 처음 | 8번 주차 구역으로 이동 | park 8 | park 8 | O | rules | 0.009 |
| 26 | 처음 | 빨강은 건너뛰고 6번에 세워 | park 6 -red | park 6 | △ | rules | 0.010 |
| 27 | 처음 | 주차는 2번 칸, 파란 칸은 피해서 | park 2 -blue | park 2 -blue | O | rules | 0.011 |
| 28 | 처음 | 블루 구역은 들르지 마 | avoid -blue | unknown | △ | rules | 0.012 |
| 29 | 처음 | 초록색 자리는 가지 마 | avoid -green | unknown | △ | rules | 0.011 |
| 30 | 처음 | 노란색이랑 빨간색 칸은 제외하고 주행 | avoid -yellow,red | avoid -yellow,red | O | rules | 0.013 |
| 31 | 처음 | 앞으로 쭉 가다가 레드 칸은 패스해 | avoid -red | unknown | △ | rules | 0.014 |
| 32 | 처음 | 이제 움직여도 돼 | resume | unknown | △ | rules | 0.018 |
| 33 | 처음 | 하던 거 이어서 해 | resume | unknown | △ | rules | 0.010 |
| 34 | 처음 | 어디쯤 왔어? | status | status | O | rules | 0.010 |
| 35 | 처음 | 현재 위치 보고해 | status | unknown | △ | rules | 0.011 |
| 36 | 처음 | 목적지 없이 라인만 따라 주행해 | go | go | O | rules | 0.065 |
| 37 | 처음 | 아무 칸도 정하지 말고 선만 타고 가 | go | unknown | △ | rules | 0.015 |
| 38 | 처음 | 잠깐 서 봐 | stop | stop | O | keyword | 0.008 |
| 39 | 처음 | 브레이크! | stop | stop | O | keyword | 0.005 |
| 40 | 처음 | 음악 틀어 줘 | unknown | unknown | O | rules | 0.010 |
| 41 | 처음 | 날씨 어때 | unknown | unknown | O | rules | 0.008 |
| 42 | 처음 | 고마워 | unknown | unknown | O | rules | 0.007 |

- 일치: O 완전 일치, △ 일부 필드만 맞음, X 모두 틀림. 해석: keyword·rules·llm·remote·local
