#!/usr/bin/env bash
# #38 vcan 양방향 시험: Jetson 역할(하트비트·DRIVE_CMD 20ms)을 흉내 내고 ecu_sim의 상태 송신을 확인
#
# 준비: sudo modprobe vcan; sudo ip link add dev vcan0 type vcan; sudo ip link set up vcan0
#       cmake --preset sil && cmake --build --preset sil
# 실행: firmware/Test/sil/vcan_roundtrip.sh [초, 기본 3]
set -u

IF="${ECU_CAN_IF:-vcan0}"
SECONDS_TO_RUN="${1:-3}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ECU="$ROOT/build/sil/ecu_sim"
OUT="$(mktemp -d)"
FAIL=0

# 결과 한 줄 출력, 실패면 FAIL 표시
check() {
	if [ "$2" = "ok" ]; then
		echo "  [PASS] $1"
	else
		echo "  [FAIL] $1"
		FAIL=1
	fi
}

# 준비 상태 확인
ip link show "$IF" >/dev/null 2>&1 || { echo "$IF 없음: 위 준비 명령으로 만드세요"; exit 2; }
command -v cansend >/dev/null || { echo "can-utils 없음: sudo apt install can-utils"; exit 2; }
[ -x "$ECU" ] || { echo "ecu_sim 없음: cmake --build --preset sil"; exit 2; }

# ecu_sim과 candump 시작
ECU_CAN_IF="$IF" "$ECU" >"$OUT/ecu.log" 2>&1 &
ECU_PID=$!
candump -L "$IF" >"$OUT/bus.log" &
DUMP_PID=$!
sleep 0.3

# Jetson 흉내: 20ms마다 하트비트(state RUNNING)와 DRIVE_CMD(50%, -20%, LANE_KEEP) 송신
N=$(( SECONDS_TO_RUN * 50 ))
for ((i = 0; i < N; i++)); do
	c=$(( i % 16 ))
	cansend "$IF" "080#$(printf '%02X' $(( c | (1 << 4) )))"
	cansend "$IF" "100#32EC$(printf '%02X' $(( 2 | (c << 4) )))00"
	sleep 0.02
done

# 하트비트를 끊은 뒤 1.2초 더 돌려 경과 시간이 늘어나는지 봄
sleep 1.2
kill -INT "$ECU_PID" 2>/dev/null; wait "$ECU_PID" 2>/dev/null
kill "$DUMP_PID" 2>/dev/null; wait "$DUMP_PID" 2>/dev/null

echo "== ecu_sim 출력 (마지막 4줄) =="
tail -n 4 "$OUT/ecu.log"
echo "== 버스에서 본 ECU 송신 프레임 수 ($SECONDS_TO_RUN초 + 1.5초) =="
for id in 010 200 220 300; do
	printf '  0x%s : %s\n' "$id" "$(grep -c " $id#" "$OUT/bus.log")"
done

echo "== 판정 =="
grep -q "DRIVE speed=50% steer=-20% mode=2" "$OUT/ecu.log" && r=ok || r=ng
check "STM32(ecu_sim)이 DRIVE_CMD 50%/-20%/LANE_KEEP 해석" "$r"
grep -q "state=1" "$OUT/ecu.log" && r=ok || r=ng
check "STM32가 하트비트(JetsonState RUNNING) 수신" "$r"
LAST_AGE="$(grep -o 'HB age=[0-9]*' "$OUT/ecu.log" | tail -n 1 | cut -d= -f2)"
[ "${LAST_AGE:-0}" -ge 200 ] && r=ok || r=ng
check "하트비트를 끊은 뒤 경과 시간이 200ms 이상으로 늘어남" "$r"
[ "$(grep -o 'cntErr=[0-9]*' "$OUT/ecu.log" | tail -n 1)" = "cntErr=0" ] && r=ok || r=ng
check "롤링 카운터 오류 0" "$r"
for id in 010 200 220 300; do
	[ "$(grep -c " $id#" "$OUT/bus.log")" -gt 0 ] && r=ok || r=ng
	check "STM32 → Jetson 0x$id 송신 확인" "$r"
done

echo "로그: $OUT"
exit $FAIL
