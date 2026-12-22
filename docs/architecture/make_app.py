"""애플리케이션 아키텍처 그림(app_architecture.svg)을 만듭니다. 실행: python make_app.py"""
import html
S = []
OK, WIP, INK, SUB = '#0f766e', '#c2570c', '#16202b', '#52606d'
DASH = ' stroke-dasharray="7 5"'


def T(x, y, s, z=16, c=INK, w=400, a='start'):
    S.append(f'<text x="{x}" y="{y}" font-size="{z}" fill="{c}" font-weight="{w}" text-anchor="{a}">{html.escape(s)}</text>')


def G(x, y, w, h, t):
    S.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#eef2f5" stroke="#c5cfd8"/>')
    T(x + 18, y + 31, t, 19, INK, 700)


def B(x, y, w, h, t, sub=(), ok=True, z=16):
    S.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{"#fff" if ok else "#fff7ed"}" '
             f'stroke="{OK if ok else WIP}" stroke-width="2"{"" if ok else DASH}/>')
    y0 = y + h / 2 - len(sub) * 9.5 + 6
    T(x + 11, y0, t, z, INK, 700)
    for i, s in enumerate(sub):
        T(x + 11, y0 + 20 * (i + 1), s, 13, SUB)


def L(p, ok=True, both=False):
    c, m = (OK, 'o') if ok else (WIP, 'w')
    pts = ' '.join(f'{a},{b}' for a, b in p)
    S.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2.5"{"" if ok else DASH} '
             f'marker-end="url(#{m})"' + (f' marker-start="url(#{m}s)"' if both else '') + '/>')


T(40, 58, 'AGV 애플리케이션 구성', 32, INK, 700)
T(40, 90, '2026-12-22 기준. 별표(*)는 main 브랜치에 아직 없는 코드', 16, SUB)
S.append(f'<rect x="1130" y="42" width="34" height="22" rx="5" fill="#fff" stroke="{OK}" stroke-width="2"/>')
T(1174, 59, '동작 확인 (시험 또는 실차)', 16)
S.append(f'<rect x="1430" y="42" width="34" height="22" rx="5" fill="#fff7ed" stroke="{WIP}" stroke-width="2"{DASH}/>')
T(1474, 59, '진행 중 또는 연결·확인 전', 16)

# 웹, Firestore, Qt
G(30, 120, 290, 335, '웹 (Vue 3) *')
B(50, 168, 250, 72, 'VehicleView.vue', ['명령 입력, 정지, 상태 화면'])
B(50, 270, 250, 72, 'stores/vehicle.js', ['명령 저장, 상태 구독'])
B(50, 372, 250, 60, 'services/firebase.js', ['로그인, Firestore 연결'])
L([(175, 240), (175, 266)], both=True)
L([(175, 342), (175, 368)], both=True)
G(30, 485, 290, 160, 'Firestore')
B(50, 530, 250, 42, 'commandTable (명령)')
B(50, 588, 250, 42, 'sensingTable (상태)')
L([(175, 432), (175, 481)], both=True)
G(30, 675, 290, 295, 'Qt 리모컨')
B(50, 720, 250, 55, 'UploadData', ['버튼 명령 기록'])
B(50, 800, 250, 55, 'MainWindow, LlmThread', ['버튼 화면, 문장 해석'])
B(50, 880, 250, 70, 'SensingThread *', ['차 상태 수신', '차 조작 명령은 구현 전'], False)
L([(270, 720), (270, 649)])
L([(175, 800), (175, 779)])

# Pi 5
G(400, 120, 350, 850, '라즈베리파이 5')
B(420, 168, 148, 75, 'web_bridge.py *', ['웹 명령, 상태 기록'], z=15)
B(582, 168, 148, 75, 'voice.py', ['음성 입력·안내', '실제 마이크 확인 전'], False)
B(420, 290, 148, 75, 'command.py', ['정지어 → 규칙', '→ LLM 순서'])
B(600, 290, 130, 75, 'llm_client.py', ['agv-qwen3'])
B(420, 410, 310, 72, 'app.py (SayParkNode)', ['목표·정지 전달, 하트비트, 안내'])
B(420, 530, 148, 75, 'vision.py', ['색 칸 인식', '(색 규칙)'])
B(582, 530, 148, 75, 'parkpose.py *', ['칸 위치·각도', '계산'], False)
B(420, 645, 148, 60, '후방 카메라')
B(582, 645, 148, 60, '칸 인식 AI *', ['학습 진행 중'], False)
B(420, 755, 310, 62, 'protocol.py, mqtt_link.py', ['메시지 형식 검사, MQTT 송수신'])
B(420, 870, 310, 62, 'mosquitto', ['MQTT 브로커'])
L([(300, 551), (345, 551), (345, 190), (416, 190)])
L([(420, 222), (372, 222), (372, 609), (304, 609)])
L([(494, 243), (494, 286)], False)
L([(656, 243), (656, 266), (530, 266), (530, 286)], False)
L([(568, 327), (596, 327)])
L([(494, 365), (494, 406)])
L([(494, 530), (494, 486)])
L([(656, 530), (656, 486)], False)
L([(494, 645), (494, 609)])
L([(494, 625), (625, 625), (625, 609)], False)
L([(690, 645), (690, 609)], False)
L([(730, 446), (741, 446), (741, 786), (734, 786)])
L([(575, 817), (575, 866)], both=True)
L([(420, 910), (304, 910)], False)

# Jetson
G(850, 120, 400, 850, 'Jetson Nano')
T(885, 180, 'saypark_bridge', 14, SUB, 700)
T(1075, 180, 'agv13 (PJT13)', 14, SUB, 700)
B(885, 190, 160, 65, 'mqtt_link.py', ['protocol.py'])
B(885, 295, 160, 65, 'bridge.py', ['명령·정지 연결'])
B(885, 400, 160, 65, 'navigator.py', ['주차 순서 판단'])
B(1075, 190, 155, 65, 'perception.py', ['앞 카메라 길 인식'])
B(1075, 295, 155, 65, 'pilot.py', ['바퀴 출력 계산'])
B(1075, 400, 155, 65, 'controller.py', ['주행 스레드·감시'])
T(885, 505, '실차 시험 코드 *', 14, SUB, 700)
B(885, 515, 160, 65, 'rear_park.py', ['후진 주차 실행'], False)
B(885, 620, 160, 65, 'park_plan.py', ['나란히 주차 계산'], False)
B(1075, 515, 155, 65, 'bump_drive.py', ['길 주행, 방지턱'])
B(1075, 620, 155, 65, 'pjt13_can.py', ['주행 명령 → CAN'])
B(885, 735, 215, 78, 'agv_can', ['gateway, policy, state', '가상 CAN 시험까지 확인'])
B(1115, 735, 115, 78, 'agv_logger', ['CAN 로그 저장'], z=15)
B(885, 870, 345, 62, 'SocketCAN can0', ['USB2CAN 어댑터'])
L([(730, 901), (800, 901), (800, 222), (881, 222)], both=True)
T(792, 560, 'MQTT', 14, SUB, 400, 'end')
L([(965, 255), (965, 291)], both=True)
L([(965, 360), (965, 396)], both=True)
L([(1015, 465), (1015, 511)], False)
L([(1152, 255), (1152, 291)])
L([(1152, 360), (1152, 396)])
L([(1152, 465), (1152, 511)])
L([(1045, 535), (1071, 535)], False)
L([(1045, 562), (1059, 562), (1059, 652), (1071, 652)], False)
L([(965, 580), (965, 616)], False, True)
L([(1152, 580), (1152, 616)])
L([(885, 327), (867, 327), (867, 774), (881, 774)])
L([(992, 813), (992, 866)], both=True)
L([(1172, 870), (1172, 817)])
L([(1230, 652), (1241, 652), (1241, 885), (1234, 885)])

# STM32
G(1340, 120, 550, 850, 'STM32 (AUTOSAR Classic식 계층)')
C = [1360, 1490, 1620, 1750]
T(1360, 178, 'App', 14, SUB, 700)
for x, t, s in ((1360, 'Monitor', '기울기·충격 감시'), (1532, 'SafetyMgr', '정지 판단'), (1704, 'DriveCtrl', '바퀴 출력 결정')):
    B(x, 188, 160, 68, t, [s])
    L([(x + 80, 256), (x + 80, 301)], both=True)
B(1360, 305, 504, 52, 'RTE', ['App과 BSW 사이의 값 전달, 10ms마다 App 실행'])
T(1360, 403, 'BSW', 14, SUB, 700)
B(C[0], 412, 120, 195, 'Com', ['CAN 신호 해석', '상태 송신', '하트비트 시각'])
B(C[1], 412, 120, 195, 'IoHwAb', ['거리·기울기', '읽기', '모터 출력'])
B(C[2], 412, 120, 80, 'Dem', ['고장 기록', '(최근 16줄)'])
B(C[3], 412, 114, 80, 'Os, EcuM', ['1·10·100ms', '시작 순서'])
B(C[2], 535, 120, 72, 'Dcm', ['UDS 일부 응답'], False)
B(C[3], 535, 114, 72, 'NvM', ['구현 전'], False)
for x in C[:3]:
    L([(x + 60, 357), (x + 60, 408)], both=x != C[2])
L([(1680, 492), (1680, 531)])
L([(1725, 492), (1725, 513), (1807, 513), (1807, 531)], False)
T(1360, 658, 'MCAL', 14, SUB, 700)
B(C[0], 667, 120, 58, 'Can')
B(C[1], 667, 120, 58, 'Icu, I2c')
B(C[2], 667, 120, 58, 'Uart')
B(C[3], 667, 114, 58, 'Gpt, Wdg')
L([(1420, 607), (1420, 663)], both=True)
L([(1550, 607), (1550, 663)], both=True)
L([(1680, 607), (1680, 663)], False, True)
L([(1864, 452), (1878, 452), (1878, 696), (1868, 696)])
B(1360, 765, 504, 45, 'STM32 HAL (CubeMX 생성)')
for x in C[:3]:
    L([(x + 60, 725), (x + 60, 761)], both=True)
L([(1807, 725), (1807, 761)])
B(C[0], 870, 120, 62, 'CAN 트랜시버', z=15)
B(C[1], 870, 120, 62, '센서·모터', ['초음파, IMU'], z=15)
B(C[2], 870, 108, 62, 'HM-10', ['BLE 확인 전'], False)
B(C[3] + 8, 870, 106, 62, '진단 PC', ['agv_diag.py'], False)
L([(1420, 810), (1420, 866)], both=True)
L([(1550, 810), (1550, 866)], both=True)
L([(1680, 810), (1680, 866)], False, True)
L([(1728, 901), (1754, 901)], False)
L([(1230, 912), (1356, 912)], both=True)
T(1295, 900, 'CAN', 14, SUB, 400, 'middle')

T(40, 1012, '주차 명령: command.py → app.py → MQTT → bridge.py → navigator.py → rear_park.py → pjt13_can.py → CAN → Com → RTE → SafetyMgr·DriveCtrl → IoHwAb → 모터', 16, INK)
T(40, 1042, '실차에서는 후방 카메라로 초록 칸을 찾는 데까지 확인했습니다. 칸과 나란히 주차하기와 웹 명령을 차에 연결하는 일은 남아 있습니다.', 16, SUB)

mk = ''.join(f'<marker id="{i}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="{o}"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>'
             for i, c, o in (('o', OK, 'auto'), ('w', WIP, 'auto'), ('os', OK, 'auto-start-reverse'), ('ws', WIP, 'auto-start-reverse')))
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080" font-family="Malgun Gothic, sans-serif">'
       f'<defs>{mk}</defs><rect width="1920" height="1080" fill="#fff"/>{"".join(S)}</svg>')
open('app_architecture.svg', 'w', encoding='utf-8', newline='\n').write(svg)
