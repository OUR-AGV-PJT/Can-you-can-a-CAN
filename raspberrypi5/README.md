# Raspberry Pi 5: SayPark 음성·비전 노드

SayPark(말하는 대로) 확장에서 Raspberry Pi 5에 들어가는 코드입니다. 작업자 음성으로 목표 색 칸("주황색 칸에 주차해")을 받고, 차량 **뒤**에 단 Pi 카메라로 뒤쪽 바닥의 색 칸을 찾아 Jetson에 Wi-Fi(MQTT)로 보냅니다. Jetson은 선을 따라 전진하다 뒤 카메라에 목표 칸이 잡히면 멈춘 뒤 똑바로 후진해 주차합니다(흐름은 [jetson/saypark](../jetson/saypark/README.md) 1장). 기획은 [docs/SAYPARK.md](../docs/SAYPARK.md), Jetson 쪽 브리지는 [jetson/saypark](../jetson/saypark/README.md)에 있습니다.

| 파일 | 내용 | WBS |
|---|---|---|
| `saypark_pi/protocol.py` | Pi 5 ↔ Jetson 메시지(토픽·JSON·검사). Jetson과 같은 파일 | #92, #99 대체 |
| `saypark_pi/mqtt_link.py` | MQTT 연결(paho 1.x·2.x 공통), 시험용 LocalBus. Jetson과 같은 파일 | #92 |
| `saypark_pi/command.py` | 문장 → 명령: 키워드 정지, 규칙 해석(색 목표·칸 번호·피할 색), Ollama(agv-qwen3) 해석, 형식 검사 | #103, #107, #112 |
| `saypark_pi/voice.py` | 녹음(arecord), STT(whisper.cpp), 키보드 입력(깨진 한글 처리), TTS(espeak-ng), 안내 문장 | #100, #111, #116 |
| `saypark_pi/vision.py` | 뒤 카메라 색 칸 인식(AI 모델, 빨강·주황·노랑·초록·파랑·보라, 목표 색 우선). 예전 HSV 방식도 남아 있음 | #118, #122 |
| `saypark_pi/slotnet.py`, `slotnet.json`, `slotnet.onnx` | 칸을 색별로 나누는 분할 모델과 색 목록. 색 목록은 `protocol.COLORS`와 같아야 함 | #122 |
| `saypark_pi/app.py` | 노드 본체: 하트비트·비전 100ms, 음성 명령 처리, NAV_STATUS 안내 | #120 |
| `saypark_pi/web_bridge.py` | 웹 명령 받기(Firestore `commandTable`), 센서값 올리기(`sensingTable`) | |
| `saypark_pi/__main__.py` | 명령줄 (`run`, `parse`, `detect`, `say`) | |
| `tests/` | 단위 시험 146개 (하드웨어·네트워크 불필요) | |

---

## 1. 구성

```mermaid
flowchart LR
    MIC["I2S 마이크"] -- "arecord<br>(push-to-talk)" --> STT["STT<br>whisper.cpp"]
    STT --> CMD["명령 해석<br>키워드 → 규칙 → agv-qwen3"]
    CAM["Pi 카메라 (CSI)<br>차량 뒤, 뒤쪽 바닥"] --> VIS["색 칸 인식<br>AI 모델 6색"]
    CMD -- "NAV_GOAL · PI_STOP" --> MQ(["Wi-Fi MQTT<br>(브로커: Jetson)"])
    VIS -- "SLOT_STATUS 100ms" --> MQ
    HB["하트비트 100ms"] --> MQ
    MQ -- "NAV_STATUS 100ms" --> TTS["안내 문장 → espeak-ng<br>→ USB 스피커"]
```

- Pi 5는 **모터 명령을 보내지 않습니다**. 목표(`NAV_GOAL`)와 정지 요청(`PI_STOP`)만 보내고, Jetson이 기존 CAN `STOP_REQUEST`(0x110, OPERATOR)로 STM32에 전달합니다.
- "정지·멈춰·브레이크·잠깐 서"는 LLM을 거치지 않고 바로 `PI_STOP`을 보냅니다. STT 때문에 말이 끝난 뒤 1~2초가 걸리므로 **비상정지(STM32 단독, 약 61ms)를 대신하지 않습니다**.
- Pi 5는 후진 명령도 보내지 않습니다. 후진 출력은 Jetson 주행 루프가 브리지의 `drive_override`를 받아 보냅니다(담당자 협의 필요, jetson/saypark README 2장).
- 자주 쓰는 명령("주황색 칸에 주차해", "3번 칸에 주차해", "빨간 칸 피해", "출발"·"start", "상태")은 규칙으로 바로 바꿉니다. Pi 5 로컬 LLM이 평균 6초 걸리기 때문입니다(SAYPARK.md 8장). 규칙으로 이해하지 못한 문장("보라색 하네 주하해" 등)은 LLM이 처리하고, LLM이 문장에 나온 색과 다른 칸을 고르면 다시 묻습니다.

### 1.1 원격 LLM 서버와 자동 전환 (#128)

```mermaid
flowchart LR
    T["규칙에 안 맞는 문장"] --> R{"원격 LLM 서버<br>(llm.remote_host)"}
    R -- "3초 안에 답" --> OK["해석 (llm_source = remote)"]
    R -- "연결 실패 · 시간 초과 · HTTP 오류" --> L["Pi 5 로컬 Ollama<br>(llm.host)"]
    L --> OK2["해석 (llm_source = local)"]
```

- `llm.remote_host`(같은 네트워크 GPU PC의 Ollama 등)를 넣으면 원격을 먼저 부릅니다. 비워 두면(`null`) 지금처럼 로컬만 씁니다.
- 원격이 `llm.remote_timeout_s`(기본 3초) 안에 답하지 않거나 연결이 안 되면 같은 문장을 바로 로컬 Ollama로 다시 보냅니다.
- 원격이 `llm.remote_fail_threshold`번(기본 2번) 연속 실패하면 `llm.remote_cooldown_s`(기본 30초) 동안 원격을 건너뛰고 처음부터 로컬만 부릅니다(회로 차단). 끊긴 서버를 매번 3초씩 기다리지 않기 위해서입니다. 시간이 지나면 원격을 한 번 다시 시도하고, 성공하면 원래대로 돌아옵니다.
- 모델이 JSON이 아닌 답을 준 경우는 서버 장애가 아니므로 전환하지 않고 재질문합니다.
- "정지·멈춰·브레이크·잠깐 서" 키워드와 규칙 해석은 LLM을 거치지 않으므로 원격 장애와 관계없습니다.
- 어느 쪽이 해석했는지는 `saypark/pi/voice`의 `command.source`(keyword·rules·remote·local·llm_fail), `command.llm_source`(remote·local), `command.llm_fallback`(원격 실패 후 로컬로 바꿨는지)에 남습니다.
- 호출 로직은 `saypark_pi/llm_client.py` 하나에 있습니다. Qt 제어기(`AGV/qt_controller`)에는 적용하지 않았습니다. Qt 제어기에도 같은 전환을 넣을지는 담당자 확인이 필요합니다.

## 2. 메시지 (MQTT 토픽)

| 토픽 | 방향 | 주기 | 본문 예 |
|---|---|---|---|
| `saypark/pi/stop` | Pi → Jetson | 이벤트 | `{"stop": true, "source": "voice_keyword"}` |
| `saypark/nav/goal` | Pi → Jetson | 이벤트 | `{"action": "park", "color": "orange", "slot": null, "avoid": ["red"], "text": "..."}` (칸 번호 목표는 `"color": null, "slot": 3`) |
| `saypark/slot/status` | Pi → Jetson | 100ms | `{"detected": true, "slot": 5, "color": "orange", "offset": -0.1, "near": 0.72, "confidence": 0.9}` |
| `saypark/pi/heartbeat` | Pi → Jetson | 100ms | `{"stt": "ok", "vision": "ok", "tts": "ok"}` |
| `saypark/pi/voice` | Pi → Jetson | 이벤트 | `{"text": "...", "result": "OK", "stt_ms": 1200, "parse_ms": 0.3, "used_llm": false, "command": {"action": "park", "slot": 3, "source": "rules", "llm_source": "", "llm_fallback": false, ...}}` |
| `saypark/nav/status` | Jetson → Pi | 100ms | `{"state": "PARKED", "goal_color": "orange", "goal_slot": null, "estop": true, "estop_cause": "STOP_REQUEST", "pi_link": true, "detail": "주차 완료"}` |

- 모든 메시지에 `v`(형식 버전), `src`, `seq`(토픽별 순번), `ts`(보낸 시각)가 붙습니다.
- `action`: `park`(목표 색 `color` 또는 칸 번호 `slot` 1~9 중 하나), `avoid`(색 필요), `go`, `resume`, `stop`, `status`. 색 6종: `red`, `orange`, `yellow`, `green`, `blue`, `purple`. 목표 색은 피할 색에 넣을 수 없습니다.
- `state`(NAV_STATUS): `IDLE`, `SEARCH`(전진 탐색), `FOUND`(뒤 카메라에 목표 칸, 정지 대기), `REVERSING`(후진), `PARKED`(주차 완료), `PARK_FAILED`(보호 장치로 정지, 이유는 `detail`), `AVOID_STOP`, `VOICE_STOP`, `PI_LOST`, `FAILED`(탐색 제한 시간 초과)
- 카메라가 뒤를 보므로 `offset`은 **화면 기준** 칸 중심 좌우 위치(-1~1, + = 화면 오른쪽 = 차량 왼쪽), `near`는 칸 아래 끝이 화면 아래에 얼마나 가까운지(0~1, 1 = 뒤 범퍼 바로 뒤)입니다. 후진하면 near가 커지다가 칸이 차체 밑으로 들어가 `detected: false`가 되고, Jetson은 이것을 주차 완료로 봅니다.
- 형식이 틀린 메시지는 받는 쪽에서 버리고 `rx_errors`에 셉니다.

### 2.1 웹 연결 (Firestore)

```mermaid
flowchart LR
    WEB["웹 차량 제어 화면<br>(글자 · 마이크)"] -- "commandTable" --> FS[("Firestore")]
    FS -- "새 명령" --> PI["Pi 5 web_bridge<br>→ handle_text()"]
    PI -- "MQTT" --> JET["Jetson"]
    JET -- "NAV_STATUS (sensors)" --> PI
    PI -- "sensingTable" --> FS
    FS --> WEB
```

- 실행: `python -m saypark_pi run --web --no-voice` (마이크도 같이 쓰면 `--no-voice` 빼기)
- 서비스 계정 키는 `~/firebase-key.json`에 두고 저장소에 올리지 않습니다. 위치는 `config.json`의 `web.key_path`에서 바꿉니다.
- 노드가 켜지기 전의 명령과 5초(`web.max_age_s`)를 넘긴 명령은 실행하지 않습니다. 시간은 Firestore 서버 시각으로 잽니다.
- 정지는 바로 보내고, 기다리거나 해석 중이던 주행 명령은 취소합니다. 인터넷과 Wi-Fi를 거치므로 **비상정지를 대신하지 않습니다**.
- 센서값은 바뀔 때 1초에 한 번, 그대로면 5초에 한 번 올립니다. 1초마다 계속 올리면 한 시간에 3,600번 씁니다.
- Qt 버튼이 남긴 `commandTable` 문서(`source` 없음)는 실행하지 않습니다.

## 3. 설치 (Pi 5)

```bash
sudo apt install -y python3-picamera2 python3-gpiozero espeak-ng alsa-utils mosquitto-clients
git clone https://github.com/OUR-AGV-PJT/Can-you-can-a-CAN.git ~/Can-you-can-a-CAN
cd ~/Can-you-can-a-CAN/raspberrypi5
cp config.example.json config.json      # 브로커 주소(Jetson Wi-Fi IP), 장치 이름 수정
```

| 항목 | 설정 | 확인 방법 |
|---|---|---|
| 브로커 | `broker.host` = Jetson의 Wi-Fi 주소 | `mosquitto_sub -h <Jetson IP> -t 'saypark/#' -v` |
| 마이크 | `audio.mic_device` (I2S 마이크 ALSA 이름) | `arecord -l`, `arecord -D <장치> -f S16_LE -r 16000 -d 3 t.wav` |
| 스피커 | `audio.speaker_device` (USB 스피커) | `aplay -l`, `espeak-ng -v ko "안녕하세요" --stdout \| aplay -D <장치>` |
| STT | `stt.binary`, `stt.model` (whisper.cpp 빌드·모델 경로) | `whisper-cli -m <모델> -l ko -f t.wav` |
| LLM | `llm.host`, `llm.model` (Ollama, agv-qwen3), `llm.timeout_s`(15), `llm.num_predict`(64) | `curl http://127.0.0.1:11434/api/tags` |
| 원격 LLM (#128) | `llm.remote_host`(기본 `null` = 원격 안 씀, 환경변수 `LLM_REMOTE_HOST`), `llm.remote_model`(`null`이면 `llm.model`과 같음) | `curl http://<GPU PC>:11434/api/tags` |
| 원격 전환 | `llm.remote_timeout_s`(3초), `llm.remote_fail_threshold`(2번), `llm.remote_cooldown_s`(30초) | `python3 -m saypark_pi -v parse "셋째 자리에 넣어 줘"` → `llm_source` 확인 |
| 버튼 | `ptt.gpio_pin` (BCM 번호, 없으면 `null` → Enter 키) | |
| 칸 색 | `vision.slot_colors` (하위 호환 칸 번호 → 색, 기본 1 빨강·2 파랑·3 초록·4 노랑·5 주황·6 보라), `vision.hsv_ranges` | `python3 -m saypark_pi detect --camera` |
| 카메라 위치 | 차량 **뒤**에 달아 뒤쪽 바닥을 보게 고정. `vision.roi_top`(0.3)으로 화면 위쪽(먼 바닥) 무시 | 칸을 뒤 범퍼 바로 뒤에 두고 `detect`로 near ≈ 0.9~1.0 확인 |

- whisper.cpp: `git clone https://github.com/ggml-org/whisper.cpp ~/whisper.cpp && cd ~/whisper.cpp && cmake -B build && cmake --build build -j4 && sh ./models/download-ggml-model.sh base`
- I2S 마이크는 `/boot/firmware/config.txt`에 `dtparam=i2s=on`과 `dtoverlay=googlevoicehat-soundcard`를 넣고 재부팅하면 ALSA 장치로 잡힙니다. INMP441 기준 후보 설정이며, 실물로 확인한 뒤(#111) 확정합니다.

### 3.1 마이크·버튼 배선 (Pi 5 40핀 헤더)

| 부품 핀 | Pi 5 물리 핀 | 신호 | 비고 |
|---|---|---|---|
| INMP441 VDD | **1번** | 3.3V | 3.3V 전용, 5V(2·4번)에 연결 금지 |
| INMP441 GND | **6번** | GND | |
| INMP441 L/R | **14번** | GND | GND에 묶으면 왼쪽 채널로 출력 |
| INMP441 SCK | **12번** | GPIO18 (PCM_CLK) | 비트 클록 |
| INMP441 WS | **35번** | GPIO19 (PCM_FS) | 좌우 채널 클록 |
| INMP441 SD | **38번** | GPIO20 (PCM_DIN) | 마이크 데이터 → Pi |
| 말하기 버튼 한쪽 | **11번** | GPIO17 | 내부 풀업, `config.json`의 `ptt.gpio_pin` = 17 |
| 말하기 버튼 다른 쪽 | **9번** | GND | 저항 필요 없음 |

- 물리 핀 번호는 1번(3.3V)부터 지그재그로 셉니다. 홀수(1~39)는 보드 안쪽 줄, 짝수(2~40)는 보드 가장자리 줄입니다. 헤더가 위쪽 가장자리에 오게 놓으면 1번이 왼쪽 아래(안쪽 줄)입니다.
- I2S 선(SCK·WS·SD)은 20cm 이내로 짧게 둡니다. 배선도: [docs/wiring-3d/wiring-diagram.png](../docs/wiring-3d/wiring-diagram.png) 맨 위 SayPark 영역
- `vision.detector`는 `"model"`(AI 모델, 6색)이 기본이고 `"hsv"`로 바꾸면 예전 색 범위 방식(5색, 보라 없음)을 씁니다. 카메라를 거꾸로 달았으면 `vision.rotate180`을 `true`로 둡니다. 모델은 바로 선 화면으로 학습했습니다.
- `vision.hsv_ranges`가 `null`이면 `vision.py`의 기본값을 씁니다. 빨강(H 0~6·170~179)·주황(8~18)·노랑(21~34)은 색상이 붙어 있어 경계마다 빈 칸을 두었습니다(초록 40~85, 파랑 95~128, OpenCV H 0~179). 조명 3종 × 거리 3단계 촬영(#113) 뒤 조정합니다.
- 칸은 색으로만 구분합니다(2026-12-21 결정). Jetson도 색으로 목표 칸을 찾고, 칸 번호는 "3번 칸에 주차해" 같은 예전 명령을 위한 하위 호환입니다(`slot_colors`로 SLOT_STATUS.slot을 채움).
- 목표 색 칸과 다른 색 칸이 함께 보이면 목표 색 칸을 우선 보냅니다(`SlotDetector.detect(frame, prefer=목표 색)`).

## 4. 실행

```bash
bash run_saypark.sh                          # 전체 실행 (가상환경 ~/saypark-venv 자동 생성)
bash run_saypark.sh --text --no-vision       # 키보드로 문장 입력, 카메라 끔
python3 -m saypark_pi run --local --text     # MQTT·Jetson 없이 혼자 (보낸 메시지 화면 출력)
python3 -m saypark_pi parse "빨간 칸은 피해서 4번 칸에 주차해"
python3 -m saypark_pi detect --image slot.jpg --save out.jpg
python3 -m saypark_pi say "3번 칸으로 이동합니다."
```

- 버튼(`ptt.gpio_pin`)을 누르는 동안 녹음하고, 떼면 인식·해석해서 보냅니다. 버튼이 없으면 Enter를 두 번 눌러 녹음 구간을 정합니다.
- `--text`(키보드 입력): `readline`이 있으면(리눅스·Pi 5) 불러 두어 백스페이스가 한글을 글자 단위로 지웁니다. 그래도 깨진 바이트가 남으면(`UnicodeDecodeError`, 2026-12-21 Pi 5 실기에서 노드가 죽던 문제) "입력이 깨졌습니다. 다시 입력해 주세요."를 보여 주고 다음 입력을 받습니다. 입력·처리 오류 한 번으로 노드가 끝나지 않으며 Ctrl+C·Ctrl+D에서만 끝납니다.
- 부팅 때 자동 실행: `sudo cp saypark-pi.service /etc/systemd/system/ && sudo systemctl enable --now saypark-pi`

## 5. 안내 문장

| 때 | 문장 |
|---|---|
| 목표 받음 | "주황색 칸을 찾아 주차합니다. 빨간색 칸은 피합니다." (칸 번호면 "3번 칸을 찾아 주차합니다.") |
| 뒤 카메라에 목표 칸 (FOUND) | "주황색 칸을 찾았습니다. 잠시 멈춘 뒤 후진합니다." |
| 후진 시작 (REVERSING) | "후진을 시작합니다." |
| 주차 완료 (PARKED) | "주황색 칸에 주차했습니다." |
| 주차 실패 (PARK_FAILED) | "주차하지 못하고 멈췄습니다. 원인은 후진 시간 초과입니다." (원인: 칸 정보 끊김, Pi 연결 끊김, 후진 중 목표 칸이 보이지 않음, 주행 루프가 후진 요청을 받지 않음 등) |
| 피할 칸 정지 | "피할 칸에서 멈췄습니다. 출발이라고 말하면 다시 갑니다." |
| 음성 정지 | "정지합니다." → "정지했습니다." |
| 비상정지 (CAN ESTOP_STATUS) | "비상정지했습니다. 원인은 장애물입니다." |
| 해석 실패 | "명령을 이해하지 못했습니다. 다시 말씀해 주세요." |
| Jetson 끊김 (NAV_STATUS 1초) | "Jetson과 연결이 끊겼습니다." |

## 6. 시험

```bash
cd raspberrypi5
python3 -m pytest -q tests
```

| 시험 | 내용 |
|---|---|
| `test_command.py` | 키워드 정지(LLM 호출 안 함, "브레이크·잠깐 서·서 봐" 포함, "서쪽·서비스·서울" 오탐 없음), 색 목표(주황·오렌지, "주황색"을 노랑으로 잡지 않음, 목표 색과 피할 색 나누기, 목표 색 둘이면 재질문, "빨강은 건너뛰고 6번에 세워"는 6번), 칸 번호(숫자·한글), 피할 색, 출발·상태, 영어 출발(start·resume·restart·continue, "started·google" 오탐 없음), 범위 밖 칸, LLM 답 검사(color 포함)·실패 |
| `test_llm_client.py` | 가짜 Ollama 서버 두 개(원격·로컬)로 원격 정상·끊김·느림(시간 초과)·HTTP 오류 → 로컬 자동 전환, 회로 차단·복구, 둘 다 끊김 시 재질문, voice 로그의 `llm_source`, 설정값 |
| `test_parallel.py` | 실제 스레드로 STT 0.5초 + LLM 1초를 일부러 느리게(대기·CPU 사용 두 경우) 처리하는 동안 SLOT_STATUS·하트비트가 100ms 주기로 계속 나가는지 (개수 80% 이상, 최대 간격 250ms 이하, seq 빠짐 없음) (#122) |
| `test_evaluate.py` | 평가 세트 형식(30문장 이상, 정답이 프로토콜에 맞음), 규칙 기준선, 가짜 서버로 LLM 평가 지표 계산, Modelfile 설정 (#103) |
| `test_protocol.py` | 인코딩·디코딩, 색 목표와 옛 칸 번호 목표, 잘못된 목표(색·번호 둘 다, 목표 색을 피함 등)·메시지 거부, 6색·새 상태, 순번, LocalLink 전달·오류 격리 |
| `test_vision.py` | 6색 칸 번호, 모델 칸 인식(목표 색 우선·작은 덩어리 버림·색 목록 일치), 빨강·주황·노랑 구분(색조 여러 개), 기본 H 범위가 겹치지 않음, 목표 색 우선, 좌우 위치·가까움, 가장 큰 칸 선택, 잡음 무시, 관심 영역 |
| `test_app.py` | 명령별 송신 순서(색 목표 포함), 후진 주차 안내 문장, NAV_STATUS 변화 안내, Jetson 끊김 감지, 키보드 입력 깨짐(UnicodeDecodeError·U+FFFD) 뒤 재입력, STT 예외·입력 오류에도 명령 반복 유지 |

- Jetson 브리지와 이어 붙인 시나리오 시험은 `jetson/saypark/tests/test_end_to_end.py`에 있습니다.
- 실제 mosquitto 브로커로 Pi 노드와 Jetson 브리지(가짜 게이트웨이)를 띄워 주차 목표, 음성 정지·해제, Pi 끊김 시 목표 취소를 확인했습니다(2026-12-21, PC).

## 7. 남은 일

- #111: I2S 마이크 모델·dtoverlay, USB 스피커 장치 이름 확정 후 3장 표 갱신
- #100: STT 엔진 비교(whisper.cpp tiny·base, Vosk) 후 기본값 확정
- #103: Modelfile·평가 세트·평가 스크립트는 [llm/](llm/README.md)에 있고 규칙 기준선(58문장, 완전 일치 74%, 처음 보는 표현 53%)을 냈습니다. Pi 5에서 LLM 재평가는 실기 필요
- 뒤 카메라 장착 위치·각도(#108)를 정하고 실차에서 칸이 차체 밑으로 들어가 안 보이는 순간과 실제 정지 위치 차이를 재야 합니다.
- #128: 원격 LLM 서버 후보(GPU PC) 정하고 실제 서버로 말 끝 → 안내 5초 이내, 서버를 끊었을 때 로컬 전환을 실기 확인
- #122: Pi 5 실기에서 카메라·whisper.cpp·Ollama를 함께 돌리며 SLOT_STATUS 주기 측정 (PC 시험은 `test_parallel.py`)
- #104·#113: 칸 규격과 HSV 기준값 확정
- #121: Pi 5 전원 방식 결정
