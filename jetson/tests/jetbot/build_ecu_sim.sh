#!/bin/sh
# cmake 3.22·Ninja 없이 gcc만으로 ecu_sim(펌웨어 SIL)을 빌드 (jetbot: Ubuntu 18.04, cmake 3.10) — #87
# 사용: sh jetson/tests/jetbot/build_ecu_sim.sh   → firmware/build/jetbot/ecu_sim
set -e
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
FW="$ROOT/firmware"
OUT="$FW/build/jetbot"
mkdir -p "$OUT"

# CMakeLists.txt와 같은 범위: 공통 층(Common App Rte Bsw Config) + Mcal/host + Target/host/main.c
SRC=$(find "$FW/Common" "$FW/App" "$FW/Rte" "$FW/Bsw" "$FW/Config" "$FW/Mcal/host" -name '*.c' | sort)
INC="-I$FW/Mcal -I$FW/Mcal/host"
for d in $(find "$FW/Common" "$FW/App" "$FW/Rte" "$FW/Bsw" "$FW/Config" -name '*.h' -exec dirname {} \; | sort -u); do
	INC="$INC -I$d"
done

gcc -std=gnu11 -O1 -g -Wall -Wextra $INC $SRC "$FW/Target/host/main.c" -lm -o "$OUT/ecu_sim"
echo "빌드 완료: $OUT/ecu_sim"
