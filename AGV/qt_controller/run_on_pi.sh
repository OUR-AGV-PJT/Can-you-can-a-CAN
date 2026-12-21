#!/usr/bin/env bash
# 라즈베리파이 5에서 Qt 원격 제어기 실행 (강의 "라즈베리파이 포팅" 절차)
# 사용: bash run_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"

# 1) 시간대 설정 (Firestore 문서 ID가 시간이라 시계가 맞아야 합니다)
sudo ln -sf /usr/share/zoneinfo/Asia/Seoul /etc/localtime
date

# 2) 한글 글꼴 (파스텔 디자인이 Noto Sans KR을 씁니다. 없으면 한글이 네모로 보입니다)
if ! fc-list | grep -qi "Noto Sans CJK\|Noto Sans KR"; then
  sudo apt-get install -y fonts-noto-cjk
fi

# 3) 가상환경과 패키지
if [ ! -d venv ]; then
  python3 -m venv venv
fi
source venv/bin/activate
pip install -r requirements.txt

# 4) Firebase 키 확인 (없으면 업로드 없이 실행)
[ -f ssafy_embedded.json ] || echo "ssafy_embedded.json 없음 → Firestore 업로드 꺼짐"

# 5) 실행
python3 mainwindow.py
