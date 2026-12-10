#!/bin/sh
# jetbot_jupyter 컨테이너에 python-can·cantools 설치 (#87)
# 사용 (호스트에서): sudo sh jetson/tests/jetbot/setup_container.sh
# - 컨테이너 pip 9.0.1은 너무 오래돼 최근 패키지 설치가 실패하므로 Python 3.6을 지원하는 마지막 pip(21.x)로 올림
# - restart=always 컨테이너라 재부팅해도 유지, 컨테이너를 새로 만들면 다시 실행
set -e
C=${CONTAINER:-jetbot_jupyter}
docker exec "$C" python3 -m pip install --upgrade "pip<22"
docker exec "$C" python3 -m pip install "python-can==3.3.4" "cantools==37.2.0"
docker exec "$C" python3 -c "import can, cantools; print('container: python-can', can.__version__, '/ cantools', cantools.__version__)"
