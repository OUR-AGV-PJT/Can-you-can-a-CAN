#!/bin/bash
# 사용법: rec.sh start [이름] | stop | status
cd ~/saypark_test && mkdir -p rec
on() { { [ -f rec/pid ] && tr '\0' ' ' < /proc/$(cat rec/pid)/cmdline | grep -q rec.py; } 2>/dev/null; }
case "$1" in
start) on && { echo "이미 녹화 중"; tail -1 rec/log; exit 1; }
  n=$(date +%m%d_%H%M%S)$(echo "${2:+_$2}" | tr -cd 'A-Za-z0-9_')
  nohup ~/saypark-venv/bin/python -u rec.py "$n" > rec/log 2>&1 < /dev/null & echo $! > rec/pid
  sleep 2; on && ls rec/$n | grep -q jpg && echo "녹화 시작: $n" || { echo "녹화 실패"; cat rec/log; exit 1; } ;;
stop) on || { echo "녹화 중이 아님"; tail -2 rec/log; exit 0; }
  kill $(cat rec/pid); for i in 1 2 3 4 5 6 7 8; do sleep 0.5; on || break; done; on && echo "아직 안 멈춤" || tail -2 rec/log ;;
*) on && echo "녹화 중" || echo "멈춤"; tail -1 rec/log 2>/dev/null; for d in rec/*/; do [ -d "$d" ] && echo "$d $(ls $d | wc -l)장"; done; df -h ~ | awk 'NR==2{print "빈 공간 "$4}' ;;
esac
