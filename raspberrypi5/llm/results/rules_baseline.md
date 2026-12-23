# 명령 해석 평가 결과 (rules-only)

- 일시: 2026-12-23 16:48
- 실행 환경: Windows-11-10.0.26300-SP0 / Python 3.12.10
- 문장: 58개 (기본 26개, 처음 보는 표현 32개), 반복 1회

| 구분 | 문장 수 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(ms) | 최대 응답(ms) | LLM 호출 |
|---|---|---|---|---|---|---|---|
| 전체 | 58 | 78% | 89% | 74% | 0.020 | 0.083 | 0 |
| 기본 | 26 | 100% | 100% | 100% | 0.020 | 0.083 | 0 |
| 처음 보는 표현 | 32 | 59% | 80% | 53% | 0.020 | 0.053 | 0 |

## 문장별

| # | 구분 | 문장 | 정답 | 결과 | 일치 | 해석 | ms |
|---|---|---|---|---|---|---|---|
| 1 | 기본 | 3번 칸에 주차해 | park 3 | park 3 | O | rules | 0.083 |
| 2 | 기본 | 1번 칸에 세워 줘 | park 1 | park 1 | O | rules | 0.020 |
| 3 | 기본 | 칠번 자리로 가 | park 7 | park 7 | O | rules | 0.017 |
| 4 | 기본 | 9번 칸에 주차해 줘 | park 9 | park 9 | O | rules | 0.014 |
| 5 | 기본 | 두 번 칸에 대 줘 | park 2 | park 2 | O | rules | 0.013 |
| 6 | 기본 | 빨간 칸은 피해서 4번 칸에 주차해 | park 4 -red | park 4 -red | O | rules | 0.024 |
| 7 | 기본 | 그린 존은 피하고 1번 칸으로 | park 1 -green | park 1 -green | O | rules | 0.022 |
| 8 | 기본 | 파란 칸 피해 | avoid -blue | avoid -blue | O | rules | 0.024 |
| 9 | 기본 | 노란 칸이랑 초록 칸은 빼고 가 | avoid -yellow,green | avoid -yellow,green | O | rules | 0.032 |
| 10 | 기본 | 다시 출발 | resume | resume | O | rules | 0.017 |
| 11 | 기본 | 계속 가 | resume | resume | O | rules | 0.016 |
| 12 | 기본 | 출발해 줘 | resume | resume | O | rules | 0.015 |
| 13 | 기본 | 지금 상태 알려 줘 | status | status | O | rules | 0.018 |
| 14 | 기본 | 지금 뭐 하고 있어 | status | status | O | rules | 0.017 |
| 15 | 기본 | 선 따라서 그냥 가 | go | go | O | rules | 0.018 |
| 16 | 기본 | 정지 | stop | stop | O | keyword | 0.005 |
| 17 | 기본 | 멈춰 | stop | stop | O | keyword | 0.004 |
| 18 | 기본 | 스톱 스톱 | stop | stop | O | keyword | 0.005 |
| 19 | 기본 | 오늘 점심 뭐야 | unknown | unknown | O | rules | 0.017 |
| 20 | 기본 | 10번 칸에 주차해 | unknown | unknown | O | rules | 0.016 |
| 21 | 처음 | 셋째 자리에 넣어 줘 | park 3 | unknown | △ | rules | 0.018 |
| 22 | 처음 | 다섯째 칸으로 들어가 | park 5 | unknown | △ | rules | 0.016 |
| 23 | 처음 | 넷째 칸 부탁해 | park 4 | unknown | △ | rules | 0.053 |
| 24 | 처음 | 일곱 번째 칸에 차 대 | park 7 | park 7 | O | rules | 0.019 |
| 25 | 처음 | 8번 주차 구역으로 이동 | park 8 | park 8 | O | rules | 0.017 |
| 26 | 처음 | 빨강은 건너뛰고 6번에 세워 | park 6 -red | park 6 | △ | rules | 0.024 |
| 27 | 처음 | 주차는 2번 칸, 파란 칸은 피해서 | park 2 -blue | park 2 -blue | O | rules | 0.018 |
| 28 | 처음 | 블루 구역은 들르지 마 | avoid -blue | avoid -blue | O | rules | 0.025 |
| 29 | 처음 | 초록색 자리는 가지 마 | avoid -green | avoid -green | O | rules | 0.022 |
| 30 | 처음 | 노란색이랑 빨간색 칸은 제외하고 주행 | avoid -yellow,red | avoid -yellow,red | O | rules | 0.030 |
| 31 | 처음 | 앞으로 쭉 가다가 레드 칸은 패스해 | avoid -red | unknown | △ | rules | 0.028 |
| 32 | 처음 | 이제 움직여도 돼 | resume | unknown | △ | rules | 0.018 |
| 33 | 처음 | 하던 거 이어서 해 | resume | unknown | △ | rules | 0.017 |
| 34 | 처음 | 어디쯤 왔어? | status | status | O | rules | 0.015 |
| 35 | 처음 | 현재 위치 보고해 | status | unknown | △ | rules | 0.016 |
| 36 | 처음 | 목적지 없이 라인만 따라 주행해 | go | go | O | rules | 0.021 |
| 37 | 처음 | 아무 칸도 정하지 말고 선만 타고 가 | go | unknown | △ | rules | 0.023 |
| 38 | 처음 | 잠깐 서 봐 | stop | stop | O | keyword | 0.010 |
| 39 | 처음 | 브레이크! | stop | stop | O | keyword | 0.005 |
| 40 | 처음 | 음악 틀어 줘 | unknown | unknown | O | rules | 0.017 |
| 41 | 처음 | 날씨 어때 | unknown | unknown | O | rules | 0.014 |
| 42 | 처음 | 고마워 | unknown | unknown | O | rules | 0.013 |
| 43 | 기본 | 주황색 칸에 주차해 | park orange | park orange | O | rules | 0.021 |
| 44 | 기본 | 빨간 칸에 세워 줘 | park red | park red | O | rules | 0.019 |
| 45 | 기본 | 오렌지 칸으로 가 | park orange | park orange | O | rules | 0.018 |
| 46 | 기본 | 초록색 자리에 대 줘 | park green | park green | O | rules | 0.018 |
| 47 | 기본 | 노란 칸은 피해서 파란 칸에 주차해 | park blue -yellow | park blue -yellow | O | rules | 0.022 |
| 48 | 기본 | 주황 칸은 피해 | avoid -orange | avoid -orange | O | rules | 0.018 |
| 49 | 처음 | 주황빛 나는 자리에 차 넣어 | park orange | park orange | O | rules | 0.019 |
| 50 | 처음 | 노랑 구역에 세워 두자 | park yellow | park yellow | O | rules | 0.017 |
| 51 | 처음 | 파란 칸 말고 빨간 데다 대 | park red -blue | avoid -blue,red | △ | rules | 0.026 |
| 52 | 처음 | start | resume | resume | O | rules | 0.015 |
| 53 | 처음 | 보라색 하네 주하해 | park purple | unknown | △ | rules | 0.025 |
| 54 | 처음 | 빨간색 칸에 주하해 | park red | unknown | △ | rules | 0.019 |
| 55 | 처음 | 주황색 칸에 추천해 | park orange | unknown | △ | rules | 0.018 |
| 56 | 처음 | 파란색 하네 주자해 | park blue | unknown | △ | rules | 0.020 |
| 57 | 처음 | 포라색 칸에 주차해 | park purple | unknown | △ | rules | 0.015 |
| 58 | 처음 | 초록색 칸에 뭐가 있어 | unknown | unknown | O | rules | 0.019 |

- 일치: O 완전 일치, △ 일부 필드만 맞음, X 모두 틀림. 해석: keyword·rules·llm·remote·local
