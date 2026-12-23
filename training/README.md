# AI 라벨링·학습 코드

실차에 쓴 모델 두 개의 라벨링과 학습 코드입니다. 사진과 마스크는 저장소에 없으므로 아래 구조로 준비해야 합니다.

| 폴더 | 만드는 모델 | 차에 설치된 위치 |
|---|---|---|
| `slot/` | 후방 카메라에서 6색 주차 칸 찾기 | `raspberrypi5/saypark_pi/slotnet.onnx` |
| `road/` | 앞 카메라에서 검은 길 찾기 | `AGV/jetson_controller/model/road_seg.pt` |

필요한 패키지: `torch`, `opencv-python`, `numpy`, `onnx`. 길 학습은 NVIDIA GPU가 있어야 합니다.

## 주차 칸 (`slot/`)

| 파일 | 내용 |
|---|---|
| `label.py` | Pi 5 녹화 가져오기 → 초안 마스크 → 눈으로 확인·수정 → 저장 |
| `prefill.py` | 초안 마스크 만들기. 색 범위는 여기서만 쓰고, 차는 학습한 모델로 칸을 찾음 |
| `fixes.json`, `slots_poly.py` | 사진별 수정 내용, 손으로 그린 보라 칸 윤곽 |
| `train.py` | 학습, 시험, ONNX 저장 |

```bash
python label.py get            # Pi 5 주소는 환경 변수 SAYPARK_PI_HOST
python label.py draft
python label.py apply          # data/sheets의 확인 그림을 모두 눈으로 볼 것
python train.py final2 --val none --test lap3
```

- 자료: `data/images/*.jpg`, `data/masks/*.png`(0 배경, 1~6 칸 색, 255 제외), `data/labels.csv`
- 실차 모델은 769장으로 학습했고, 학습에 쓰지 않은 한 바퀴 228장에서 6색 IoU는 0.934~1.000입니다. 빨강은 칸 없는 사진 201장 중 11장에서 잘못 검출했습니다.

## 길 (`road/`)

| 파일 | 내용 |
|---|---|
| `label_road.py`, `review_fixes.py` | 초안 마스크 함수, 눈으로 검수한 수정 내용 |
| `road_seg.py` | 모델 구조 |
| `train_road.py` | 저녁 조명·그림자·반사광 변화를 더한 학습 |

```bash
python train_road.py --out road_seg.pt --extra none
```

- 자료: `data/labels.csv`(`image`, `run` 열), 그 안에 적힌 경로의 224x224 사진, `data/masks/`의 같은 이름 PNG(0 길 아님, 255 길, 128 제외)
- `r3a` 주행은 검증용, `r2b` 주행은 시험용으로 학습에서 뺍니다.
