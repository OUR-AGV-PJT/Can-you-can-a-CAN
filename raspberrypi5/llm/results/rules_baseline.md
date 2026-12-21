# 명령 해석 평가 결과 (rules-only)

- 일시: 2026-12-21 14:48
- 실행 환경: Windows-11-10.0.26300-SP0 / Python 3.12.10
- 문장: 52개 (기본 26개, 처음 보는 표현 26개), 반복 1회

| 구분 | 문장 수 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(ms) | 최대 응답(ms) | LLM 호출 |
|---|---|---|---|---|---|---|---|
| 전체 | 52 | 81% | 90% | 77% | 0.016 | 0.081 | 0 |
| 기본 | 26 | 100% | 100% | 100% | 0.017 | 0.081 | 0 |
| 처음 보는 표현 | 26 | 62% | 81% | 54% | 0.016 | 0.070 | 0 |

## 문장별

| # | 구분 | 문장 | 정답 | 결과 | 일치 | 해석 | ms |
|---|---|---|---|---|---|---|---|
| 1 | 기본 | 3번 칸에 주차해 | park 3 | park 3 | O | rules | 0.081 |
| 2 | 기본 | 1번 칸에 세워 줘 | park 1 | park 1 | O | rules | 0.027 |
| 3 | 기본 | 칠번 자리로 가 | park 7 | park 7 | O | rules | 0.015 |
| 4 | 기본 | 9번 칸에 주차해 줘 | park 9 | park 9 | O | rules | 0.013 |
| 5 | 기본 | 두 번 칸에 대 줘 | park 2 | park 2 | O | rules | 0.012 |
| 6 | 기본 | 빨간 칸은 피해서 4번 칸에 주차해 | park 4 -red | park 4 -red | O | rules | 0.024 |
| 7 | 기본 | 그린 존은 피하고 1번 칸으로 | park 1 -green | park 1 -green | O | rules | 0.017 |
| 8 | 기본 | 파란 칸 피해 | avoid -blue | avoid -blue | O | rules | 0.016 |
| 9 | 기본 | 노란 칸이랑 초록 칸은 빼고 가 | avoid -yellow,green | avoid -yellow,green | O | rules | 0.027 |
| 10 | 기본 | 다시 출발 | resume | resume | O | rules | 0.013 |
| 11 | 기본 | 계속 가 | resume | resume | O | rules | 0.011 |
| 12 | 기본 | 출발해 줘 | resume | resume | O | rules | 0.012 |
| 13 | 기본 | 지금 상태 알려 줘 | status | status | O | rules | 0.012 |
| 14 | 기본 | 지금 뭐 하고 있어 | status | status | O | rules | 0.013 |
| 15 | 기본 | 선 따라서 그냥 가 | go | go | O | rules | 0.014 |
| 16 | 기본 | 정지 | stop | stop | O | keyword | 0.004 |
| 17 | 기본 | 멈춰 | stop | stop | O | keyword | 0.003 |
| 18 | 기본 | 스톱 스톱 | stop | stop | O | keyword | 0.004 |
| 19 | 기본 | 오늘 점심 뭐야 | unknown | unknown | O | rules | 0.013 |
| 20 | 기본 | 10번 칸에 주차해 | unknown | unknown | O | rules | 0.015 |
| 21 | 처음 | 셋째 자리에 넣어 줘 | park 3 | unknown | △ | rules | 0.014 |
| 22 | 처음 | 다섯째 칸으로 들어가 | park 5 | unknown | △ | rules | 0.013 |
| 23 | 처음 | 넷째 칸 부탁해 | park 4 | unknown | △ | rules | 0.012 |
| 24 | 처음 | 일곱 번째 칸에 차 대 | park 7 | park 7 | O | rules | 0.012 |
| 25 | 처음 | 8번 주차 구역으로 이동 | park 8 | park 8 | O | rules | 0.011 |
| 26 | 처음 | 빨강은 건너뛰고 6번에 세워 | park 6 -red | park 6 | △ | rules | 0.070 |
| 27 | 처음 | 주차는 2번 칸, 파란 칸은 피해서 | park 2 -blue | park 2 -blue | O | rules | 0.017 |
| 28 | 처음 | 블루 구역은 들르지 마 | avoid -blue | unknown | △ | rules | 0.020 |
| 29 | 처음 | 초록색 자리는 가지 마 | avoid -green | unknown | △ | rules | 0.018 |
| 30 | 처음 | 노란색이랑 빨간색 칸은 제외하고 주행 | avoid -yellow,red | avoid -yellow,red | O | rules | 0.024 |
| 31 | 처음 | 앞으로 쭉 가다가 레드 칸은 패스해 | avoid -red | unknown | △ | rules | 0.020 |
| 32 | 처음 | 이제 움직여도 돼 | resume | unknown | △ | rules | 0.013 |
| 33 | 처음 | 하던 거 이어서 해 | resume | unknown | △ | rules | 0.013 |
| 34 | 처음 | 어디쯤 왔어? | status | status | O | rules | 0.011 |
| 35 | 처음 | 현재 위치 보고해 | status | unknown | △ | rules | 0.012 |
| 36 | 처음 | 목적지 없이 라인만 따라 주행해 | go | go | O | rules | 0.015 |
| 37 | 처음 | 아무 칸도 정하지 말고 선만 타고 가 | go | unknown | △ | rules | 0.016 |
| 38 | 처음 | 잠깐 서 봐 | stop | stop | O | keyword | 0.008 |
| 39 | 처음 | 브레이크! | stop | stop | O | keyword | 0.004 |
| 40 | 처음 | 음악 틀어 줘 | unknown | unknown | O | rules | 0.013 |
| 41 | 처음 | 날씨 어때 | unknown | unknown | O | rules | 0.011 |
| 42 | 처음 | 고마워 | unknown | unknown | O | rules | 0.010 |
| 43 | 기본 | 주황색 칸에 주차해 | park orange | park orange | O | rules | 0.017 |
| 44 | 기본 | 빨간 칸에 세워 줘 | park red | park red | O | rules | 0.015 |
| 45 | 기본 | 오렌지 칸으로 가 | park orange | park orange | O | rules | 0.014 |
| 46 | 기본 | 초록색 자리에 대 줘 | park green | park green | O | rules | 0.014 |
| 47 | 기본 | 노란 칸은 피해서 파란 칸에 주차해 | park blue -yellow | park blue -yellow | O | rules | 0.019 |
| 48 | 기본 | 주황 칸은 피해 | avoid -orange | avoid -orange | O | rules | 0.013 |
| 49 | 처음 | 주황빛 나는 자리에 차 넣어 | park orange | park orange | O | rules | 0.016 |
| 50 | 처음 | 노랑 구역에 세워 두자 | park yellow | park yellow | O | rules | 0.014 |
| 51 | 처음 | 파란 칸 말고 빨간 데다 대 | park red -blue | avoid -blue,red | △ | rules | 0.020 |
| 52 | 처음 | start | resume | resume | O | rules | 0.012 |

- 일치: O 완전 일치, △ 일부 필드만 맞음, X 모두 틀림. 해석: keyword·rules·llm·remote·local
