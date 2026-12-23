# agv-qwen3 내비게이션 명령판 (#103)

SayPark 음성 명령 해석용 LLM 설정과 평가 도구입니다. 상위 작업은 #93(음성 파이프라인)입니다.

| 파일 | 내용 |
|---|---|
| `Modelfile` | qwen3:1.7b 기반 agv-qwen3. 시스템 프롬프트(내비게이션 형식, 색 목표), few-shot 12개, temperature 0.1, num_predict 64 |
| `eval_commands.jsonl` | 평가 문장 52개와 정답 (기본 26개, 처음 보는 표현 26개). 색 칸 주차 문장 10개 포함 |
| `evaluate.py` | 평가 스크립트. JSON 형식 성공률·필드 정확도·완전 일치율·응답 시간을 마크다운 표로 출력 |
| `results/rules_baseline.md` | 규칙 해석기만으로 낸 기준선 결과 (PC, 2026-12-21) |

## 1. 바뀐 점 (PJT12 agv-qwen3 대비)

| 항목 | PJT12 (SAYPARK.md 8장) | 이번 (SayPark) |
|---|---|---|
| 출력 형식 | `action`·`from`·`to`·`speed` | `action`(park·go·avoid·stop·resume·status·unknown)·`color`(목표 색 red·orange·yellow·green·blue·purple 또는 null)·`slot`(1~9 또는 null)·`avoid`(색 목록) |
| few-shot | 7개 | 12개 (색 칸 주차, 색 주차+피할 색, 서수 칸 번호, 주차+피할 색, 정지, 범위 밖 칸 번호 포함) |
| temperature | 0.1 | 0.1 |
| num_predict | 96 | 64 (답 한 줄이 약 30토큰이라 줄여서 Pi 5 지연 감소) |

- 2026-12-22: 보라(purple)를 넣어 색이 6종이 됐습니다. 규칙 해석은 바로 되고, LLM은 `ollama create`를 다시 해야 합니다.
- 2026-12-21: 칸을 색 5종으로만 구분하기로 해 `color` 필드를 넣었습니다. "주황색 칸에 주차해" → `{"action": "park", "color": "orange", "slot": null, "avoid": []}`. 칸 번호(`slot`)는 하위 호환이며 `color`와 함께 쓰지 않습니다. "주황색" 속 "황색"을 노랑으로 읽지 않도록 프롬프트에 적었습니다.
- few-shot 문장은 평가 세트와 겹치지 않게 골랐습니다(`tests/test_evaluate.py`에서 확인).
- 앱(`saypark_pi/command.py`)은 Modelfile과 별도로 프롬프트에도 형식을 넣어 보냅니다. Modelfile을 적용하지 않은 모델로도 동작은 합니다.
- 주의: Qt 제어기(`AGV/qt_controller`, PJT13)는 예전 형식(`deliver`, `from`·`to`)을 기대합니다. 같은 Pi에서 두 프로그램을 함께 쓰려면 이 Modelfile을 다른 이름(예: `agv-qwen3-nav`)으로 만들고 `config.json`의 `llm.model`을 그 이름으로 바꿉니다.

## 2. 만들기·평가

```bash
cd ~/Can-you-can-a-CAN/raspberrypi5
ollama pull qwen3:1.7b
ollama create agv-qwen3 -f llm/Modelfile
ollama run agv-qwen3 "주황색 칸에 주차해"           # {"action": "park", "color": "orange", "slot": null, "avoid": []} 확인

python3 llm/evaluate.py --rules-only                                        # 규칙 기준선 (LLM 필요 없음)
python3 llm/evaluate.py --llm-only --repeat 3 --out llm/results/pi5_llm.md  # LLM 단독 (Modelfile 자체 성능)
python3 llm/evaluate.py --repeat 3 --out llm/results/pi5_pipeline.md        # 실제 순서: 키워드 → 규칙 → LLM
python3 llm/evaluate.py --llm-only --host http://<GPU PC>:11434 --out llm/results/remote_llm.md   # 원격 서버 비교 (#128)
```

- `--prompt raw`를 주면 앱 프롬프트 없이 문장만 보내 Modelfile의 SYSTEM만으로 평가합니다.
- 지표
  - 형식 성공률: LLM 답에서 JSON을 꺼내 형식 검사(`protocol.check_goal`)를 통과한 비율. 규칙 모드에서는 "답을 낸 비율"(규칙에 맞음, 또는 정답이 unknown인데 unknown이라 함)
  - 필드 정확도: action·color·slot·avoid 4개 필드 중 맞은 비율 (avoid는 색 순서 무시)
  - 완전 일치율: 4개 필드가 모두 맞은 비율
  - 응답 시간: 문장 하나 해석 시간. LLM은 Ollama 왕복 시간을 포함합니다.

## 3. 결과

### 3.1 규칙 해석기 기준선 (LLM 없이, 2026-12-23 PC 실행)

`python3 llm/evaluate.py --rules-only` (키워드 정지 + 규칙, `command.parse_rules`)

| 구분 | 문장 수 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(ms) | 최대 응답(ms) |
|---|---|---|---|---|---|---|
| 전체 | 58 | 78% | 89% | 74% | 0.020 | 0.083 |
| 기본 | 26 | 100% | 100% | 100% | 0.020 | 0.083 |
| 처음 보는 표현 | 32 | 59% | 80% | 53% | 0.020 | 0.053 |

- 색 목표 문장 10개를 넣고(2026-12-21) 다시 냈습니다. 이전(42문장, 3개 필드) 결과는 전체 74%, 처음 보는 표현 50%였습니다.
- 기본 문장(색 칸 주차 "주황색 칸에 주차해·오렌지 칸으로 가", 숫자 칸 번호, "피해·빼고·제외", "출발·계속", "상태", 정지 키워드)은 모두 규칙으로 맞습니다. 0.1ms 미만이라 LLM을 부르지 않아도 됩니다.
- 처음 보는 표현 32개 중 15개를 규칙이 놓칩니다. 규칙이 이해하지 못한 문장은 LLM으로 넘어갑니다.
  - 음성을 잘못 받아쓴 문장(2026-12-23에 추가): "보라색 하네 주하해", "빨간색 칸에 주하해", "포라색 칸에 주차해" 등
  - 색 목표: "파란 칸 말고 빨간 데다 대"(빨강을 목표가 아니라 피할 색으로 읽음). "데다"는 목표 표지로 넣지 않았습니다.
  - 서수 칸 번호: "셋째 자리", "다섯째 칸", "넷째 칸" ("일곱 번째"는 "번"이 있어 맞음)
  - 규칙에 없는 피하기 표현: "건너뛰고", "들르지 마", "가지 마", "패스해" ("건너뛰고 6번에 세워"는 칸은 맞고 피할 색을 빠뜨림)
  - 출발·상태·주행 다른 말: "움직여도 돼", "이어서 해", "현재 위치 보고해", "선만 타고 가"
  - 정지 다른 말 "잠깐 서 봐", "브레이크!"는 처음 기준선(13개 놓침)에서 LLM으로 넘어갔습니다. 정지는 지연이 짧아야 하므로 정지 키워드에 "브레이크"와 "잠깐 서·서 봐" 꼴을 추가해 지금은 규칙에서 바로 정지합니다. "서"는 "서쪽·서비스·서울"에도 들어가므로 낱자가 아니라 "잠깐 서", 띄어쓴 "서 봐"만 정지로 봅니다(`tests/test_command.py`).
- 필드 정확도 89%는 규칙이 unknown이라 답해도 color(null)·slot(null)·avoid([])가 정답과 같게 세어지기 때문에 높게 나옵니다. 판단은 완전 일치율로 합니다.
- 문장별 결과: [results/rules_baseline.md](results/rules_baseline.md)

### 3.2 LLM 재평가 (실기 필요)

- **Pi 5에서 LLM 재평가는 아직 하지 않았습니다.** 이 PC에는 Ollama가 없고, 응답 시간은 Pi 5에서 재야 의미가 있습니다.
- 할 일: Pi 5에서 2장의 `--llm-only`·파이프라인 평가를 3회 반복으로 돌려 아래 표를 채웁니다.

| 조건 | 형식 성공률 | 필드 정확도 | 완전 일치율 | 평균 응답(s) | 비고 |
|---|---|---|---|---|---|
| Pi 5, agv-qwen3(이 Modelfile), LLM 단독 | - | - | - | - | 실기 필요 |
| Pi 5, 파이프라인(키워드 → 규칙 → LLM) | - | - | - | - | 실기 필요 |
| 원격 GPU PC, LLM 단독 (#128 비교) | - | - | - | - | 실기 필요 |

- 비교 기준: PJT12 Pi 5 실측은 평균 6.15초, 완전 일치 75%(예전 형식)였습니다(SAYPARK.md 8장).
- 판단 기준: 말 끝에서 확인 안내까지 5초. STT(1~2초)를 빼면 LLM에 3초 정도만 쓸 수 있습니다.
