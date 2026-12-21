#!/usr/bin/env bash
# SayPark Pi 5 노드 실행: 가상환경(~/saypark-venv)을 만들고 의존성을 설치한 뒤 실행합니다.
#   bash run_saypark.sh            # 전체 실행 (config.json 사용)
#   bash run_saypark.sh --text     # 키보드 입력으로 시험
set -euo pipefail
cd "$(dirname "$0")"

VENV="${SAYPARK_VENV:-$HOME/saypark-venv}"
if [ ! -d "$VENV" ]; then
  # picamera2·gpiozero는 apt 패키지라 시스템 패키지를 가상환경에서 보이게 합니다.
  python3 -m venv --system-site-packages "$VENV"
  "$VENV/bin/pip" install -q -r requirements.txt
fi
[ -f config.json ] || cp config.example.json config.json

exec "$VENV/bin/python" -m saypark_pi run "$@"
