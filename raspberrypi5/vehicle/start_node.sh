cd ~/saypark_test
if ps -eo args | grep -q "^/home/pi/saypark-venv/bin/python -u rear_node"; then echo 이미 켜짐; else
nohup /home/pi/saypark-venv/bin/python -u rear_node.py >> node.log 2>&1 < /dev/null &
echo $! > node.pid; sleep 11; fi
ps -eo pid,lstart,args | grep "^ *[0-9].*saypark-venv/bin/python -u rear_node" | cut -c1-100
grep -aE "웹 연결|MQTT 연결|Traceback" node.log | tail -2 | cut -c1-120; tail -1 node.log | cut -c1-140; vcgencmd measure_temp
