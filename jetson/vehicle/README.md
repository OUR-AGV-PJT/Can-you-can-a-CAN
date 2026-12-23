# 실차 주행·주차 코드 (Jetson)

2026-12-22 실차에서 쓴 코드입니다. 앞 카메라로 길을 따라가다 후방 카메라에 목표 색 칸이 보이면 멈추고, 방향을 맞춘 뒤 후진해 주차합니다.

| 파일 | 내용 |
|---|---|
| `boot.py` | 주피터 커널 준비: CAN 설정, 카메라 예열, 시험용 함수 |
| `web_go.py` | 웹 명령을 기다렸다가 주행·주차. 초음파 끊김으로 잠긴 STM32를 다시 시작 |
| `rear_park.py`, `color_park.py` | 칸 발견 → 방향 맞춤 → 색이 안 보일 때까지 후진 → 정지 |
| `park_plan.py` | 이전에 쓴 칸 위치·각도 기반 경로 계산. 회전·이동 함수는 지금도 사용 |
| `bump_drive.py` | 길 따라 주행, 방지턱에 걸리면 물러났다 다시 넘기 |
| `pjt13_can.py` | PJT13 제어기의 모터 출력을 CAN으로 보내는 연결 |
| `drive_log.py` | STM32·Jetson 주행 기록을 Pi 5로 전송 |
| `live_view.py` | 주행 화면용 영상·상태 저장 |
| `agv_check.py`, `stlink_min.py` | STM32 고장 기록 확인, ST-Link로 재시작 |
| `flash_f103.py` | Jetson에 꽂은 ST-Link로 STM32에 펌웨어 굽기 |
| `photo_go.py`, `photo_stops.py`, `photo_geo.py` | 학습용 칸 사진 촬영 |

## 실행

1. 이 폴더의 파일을 Jetson `/workspace/stm32_flash/`에, `AGV/jetson_controller`를 `/workspace/Source_impl/PJT13/`에, `jetson/saypark/saypark_bridge`를 이 둘 중 한 곳에 둡니다.
2. Pi 5 주소를 환경 변수 `SAYPARK_PI_HOST`로 지정합니다. 기본값은 `raspberrypi.local`입니다.
3. 주피터 커널에서 실행합니다. 웹 명령을 받으면 **차가 바로 움직입니다**.

```python
exec(open('/workspace/stm32_flash/boot.py', encoding='utf-8').read())
JT = threading.Thread(target=web_go, args=(30, 'web.log')); JT.start()   # 30분 동안 명령 대기
QUIT.set()                                                              # 끝내기
```

- 시험: `python -m pytest jetson/vehicle/tests` (차 없이 잠금 풀기 조건만 확인)
- 차에 설치된 파일과 다른 점은 Pi 5 주소를 환경 변수로 바꾼 것뿐입니다. 바꾼 뒤에는 차에서 실행해 보지 않았습니다.
- 2026-12-23에 차의 파일과 하나씩 비교해 위의 주소 외에는 같은 것을 확인했습니다.

## STM32에 굽기

차를 세우고 주행 프로그램을 끈 상태에서 실행합니다. 굽고 나면 코어가 멈춰 있어 리셋이 필요합니다.

```python
import flash_f103, stlink_min, agv_check as AC
log = []; print(flash_f103.flash(open('agv_ecu.bin', 'rb').read(), log), log[-1])   # True면 128KB 전체 확인 통과
AC.fix_stlink(); L = stlink_min.STLink(); L.connect(); AC.reset(L); L.close()
```

## 기울기·충격 후 B1 수동 복구

STM32와 Jetson의 web_go.py를 함께 갱신한다. PC13의 USER B1(파란 버튼, 눌림 Low)을 사용한다. RESET 버튼은 복구 버튼이 아니다.

1. 기존 주행을 종료하고 차량이 멈춘 것을 직접 확인한다. 차체를 수평으로 놓고 전후방 장애물을 치운다. 특히 뒤쪽에는 거리 센서가 없다.
2. Jetson은 하트비트와 중립 STOP(출력·조향 0)을 계속 보내야 한다. 버튼을 뗀 상태에서 시작한다. 충격·기울기 판정이 해소되고 센서·구동부가 정상이어야 한다. 전방은 펌웨어에서 7cm 이상, 웹 출발 조건은 10cm 이상이다.
3. B1을 2초 이상 누른 뒤 뗀다. 10ms 폴링, 해제 안정 시간 30ms. 누르는 동안 계속 정지하며 해제 확인 뒤 200ms 내 새 중립 STOP을 받아야 READY로 전환한다. 조건이 깨지면 처음부터 다시 시도한다.
4. 기존 CAN 상태 전환으로 복구를 알린다. 0x010의 원인 4(기울기) 또는 5(충격)가 해소되고 0x300의 FAULT가 NORMAL로 바뀐다. 별도 CAN ID는 없다. Dem의 RAM 고장 기록은 보존하며 전원 차단 후 보존은 보장하지 않는다.
5. Jetson 웹 세션은 출력 0, 고장 해소와 정상 상태를 확인하고 기존 목표를 지운다. 복구 후 첫 Pi 하트비트보다 새 시각의 주행 요청을 다시 보내야 한다. 기존 정지 요청은 버튼으로 취소하지 않는다.

센서·모터 고장 자체로 진입한 FAULT는 B1으로 풀리지 않는다. ST-Link 자동 재시작은 별도 초음파 복구 경로다. 빌드별 dem_records 주소가 agv_check.py와 다르면 DTC 표 검증에서 자동 재시작을 거부한다. 사용 시 해당 ELF의 심볼과 대조한다.

**보드 검증 절차**  바퀴를 띄워 고정하고 모터 전원을 차단할 수 있는 상태에서 시작한다. PC13 극성과 CAN 상태를 확인한다. 기울기 FAULT를 재현한 뒤 수평으로 복귀해 짧은 누름, 계속 누름, 통신 끊김에서 복구되지 않는지 확인한다. 정상 절차 뒤 0x200 좌우 출력 0과 실제 바퀴 정지를 확인하고, 새 명령을 보낼 때만 동작하는지 확인한다. 진단 기록도 전후 비교한다.
