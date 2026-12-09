#!/usr/bin/env bash
# SIL용 가상 CAN 준비: vcan 모듈 적재, vcan0 생성·활성화 (이미 있으면 건너뜀)
# 실행: wsl -d Ubuntu-26.04 -- bash firmware/Test/sil/setup_vcan.sh   (sudo 비밀번호 입력 필요)
set -e

IF="${1:-vcan0}"

sudo modprobe vcan

# 이미 있으면 만들지 않음
if ! ip link show "$IF" >/dev/null 2>&1; then
	sudo ip link add dev "$IF" type vcan
fi
sudo ip link set up "$IF"

ip -brief link show "$IF"
