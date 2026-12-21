// 배선도의 단일 기준 데이터입니다. 단위는 mm이며, x는 오른쪽, z는 화면 앞쪽입니다.
const P = 2.54;

function row(names, x, z, dx, dz) {
  return Object.fromEntries(names.map((n, i) => [n, [x + dx * i, z + dz * i]]));
}

// NUCLEO-64의 morpho 19행을 기준으로 실제 핀 위치를 계산합니다.
const R = (r) => -8 + (r - 1) * P;
// Raspberry Pi 5 40핀 헤더: 물리 핀 번호 → 위치. 짝수 핀(2,4,...)은 보드 가장자리 줄, 홀수 핀은 안쪽 줄입니다.
const piHeader = (n) => [-24 + Math.floor((n - 1) / 2) * P, n % 2 ? -22.5 : -25];

const nucleoPins = {
  'USB (CN1)': [0, -42],
  '3V3 (CN6-4)': [-25, R(8)],
  '5V (CN6-5)': [-25, R(9)],
  'GND (CN6-6)': [-25, R(10)],
  'A0 PA0': [-25, R(14)],
  'A1 PA1': [-25, R(15)],
  'A2 PA4': [-25, R(16)],
  'A3 PB0': [-25, R(17)],
  'A4 PC1': [-25, R(18)],
  'A5 PC0': [-25, R(19)],
  'PB7 (CN7-21)': [-31.8, R(11)],
  'D15 PB8': [25, R(2)],
  'D14 PB9': [25, R(3)],
  'D10 PB6': [25, R(9)],
  'D9 PC7': [25, R(10)],
  'D8 PA9': [25, R(11)],
  'D6 PB10': [25, R(13)],
  'D5 PB4': [25, R(14)],
  'D2 PA10': [25, R(17)],
};

export const modules = {
  JETSON: {
    name: 'Jetson Nano + JETANK 확장보드', size: [100, 80], pos: [-170, -95], color: 0x1f2a33, kind: 'jetson',
    pins: { 'USB-A 1': [49, -30], 'USB-A 2': [49, -14], 'BAT+': [-49, -12], 'BAT-': [-49, 12], 'H2-1': [-46, 26], 'H2-2': [-46, 31], 'H3-1': [-40, 37], 'H3-2': [-34, 37], 'P2 SDA': [20, 37], 'P2 SCL': [28, 37], 'Wi-Fi': [0, -40] },
    note: '확장보드에 내장된 PCA9685(0x60)와 TB6612FNG로 모터를 구동합니다. P2(OLED 커넥터)의 SDA·SCL만 STM32에 연결하고 GND·3V3은 연결하지 않습니다.',
  },
  USB2CAN: {
    name: 'USB2CAN (Innomaker)', size: [56.5, 31.2], pos: [-45, -112], color: 0x1d7a3c, kind: 'usb2can',
    pins: { USB: [-27, 0], DB9: [33, 0] },
    note: '보드의 120Ω 종단 점퍼(TERM)를 켭니다. DB9 수 커넥터에 DB9 단자대를 끼우고, Jetson과는 Micro USB 케이블로 연결합니다.',
  },
  DB9T: {
    name: 'DB9 단자대', size: [38, 30], pos: [3, -112], color: 0x2f9e55, kind: 'db9t',
    // 실물 배치: 두 줄 모두 DB9에서 멀어지는 방향. 위 줄 9·8·7·6·GND, 아래 줄 1·2·3·4·5 (DB9 쪽부터)
    pins: { DB9: [-19, 0], '7 CANH': [5, -6], '2 CANL': [-1, 6], '3 GND': [5, 6] },
    note: 'USB2CAN의 DB9에 끼우고 양쪽 나사로 고정합니다. 단자 번호는 DB9 핀 번호와 같습니다. 7번 CANH, 2번 CANL, 3번 GND에 선을 조이고 나머지 단자는 비워 둡니다.',
  },
  CANX: {
    name: 'CAN 트랜시버 SN65HVD230', size: [27, 12], pos: [62, -102], color: 0x1d5fa8, kind: 'canx',
    pins: { CANH: [-11, -3], CANL: [-11, 3], ...row(['3.3V', 'GND', 'CTX', 'CRX'], 11, -3.8, 0, P) },
    note: '모듈에 종단 저항이 없으면 CANH와 CANL 사이에 보유한 100Ω을 답니다. 핀 순서는 실물 표기를 따릅니다.',
  },
  NUCLEO: {
    name: 'STM32 NUCLEO-F103RB', size: [70, 82.5], pos: [0, 0], color: 0xf2f4f5, kind: 'nucleo', pins: nucleoPins,
    note: 'Jetson USB로 전원을 받습니다. JP5는 U5V, JP1은 제거하고 E5V에는 아무것도 연결하지 않습니다.',
  },
  RAIL: {
    name: '브레드보드 전원 레일', size: [165, 28], pos: [0, 78], color: 0xf7f3e8, kind: 'rail',
    pins: {
      ...row(['3V3-1', '3V3-2', '3V3-3', '3V3-4'], -70, -9, 12, 0),
      ...row(['5V-1', '5V-2', '5V-3'], 15, -9, 14, 0),
      ...row(['GND-1', 'GND-2', 'GND-3', 'GND-4', 'GND-5', 'GND-6', 'GND-7', 'GND-8', 'GND-9'], -72, 9, 17, 0),
    },
    note: '저전류 전원만 분배합니다. 모터 전류는 이 레일을 지나지 않습니다.',
  },
  MPU: {
    name: 'IMU MPU6050', size: [21, 16], pos: [112, -48], color: 0x1b4fa0, kind: 'mpu',
    pins: row(['VCC', 'GND', 'SCL', 'SDA'], -6, 6, P * 1.4, 0),
  },
  SONAR: {
    name: '초음파 HC-SR04', size: [45, 20], pos: [122, 6], color: 0x175a9c, kind: 'sonar',
    pins: row(['VCC', 'TRIG', 'ECHO', 'GND'], -5.5, 8, P * 1.5, 0),
    note: 'ECHO는 5V 신호이며, 5V 허용 핀 PC7에 연결합니다. 내부 풀업·풀다운은 끕니다.',
  },
  HM10: {
    name: '블루투스 HM-10', size: [37, 15], pos: [120, 52], color: 0x123f7a, kind: 'hm10',
    pins: row(['VCC', 'GND', 'TXD', 'RXD'], -15, -4, 0, P * 1.1),
    note: '전원은 모듈 뒷면 표기를 확인합니다. 3.6-6V 표기면 5V, 3.3V 표기면 3V3에 연결합니다.',
  },
  PC: {
    name: '진단 PC (BLE)', size: [60, 40], pos: [215, 52], color: 0x3b4248, kind: 'pc', pins: { BLE: [-30, 0] },
  },
  ML: { name: '왼쪽 모터', size: [60, 37], pos: [-225, -2], color: 0xa9b0b5, kind: 'motor', pins: { '1': [31, -4], '2': [31, 4] } },
  MR: { name: '오른쪽 모터', size: [60, 37], pos: [-225, 55], color: 0xa9b0b5, kind: 'motor', pins: { '1': [31, -4], '2': [31, 4] } },
  BAT: {
    name: 'AGV 내장 배터리 18650 × 3', size: [70, 62], pos: [-272, -95], color: 0x2b2f33, kind: 'battery',
    pins: { '+': [36, -12], '-': [36, 12] }, note: '기존 AGV 배선을 그대로 유지합니다.',
  },
  // SayPark 확장(W4) 계획 노드입니다. 부품과 연결 방식이 확정되지 않아 planned로 표시합니다.
  PI5: {
    name: 'Raspberry Pi 5 (SayPark, 계획)', size: [85, 56], pos: [-30, -200], color: 0x2d7d46, kind: 'pi5', planned: true,
    pins: {
      'USB-C 전원': [-43, 18], CSI: [-43, -16], 'USB 스피커': [43, -18], 'Wi-Fi': [43, 12],
      // I2S 마이크·버튼이 쓰는 40핀 헤더 핀 (물리 번호)
      '1 3V3': piHeader(1), '6 GND': piHeader(6), '9 GND': piHeader(9), '11 GPIO17': piHeader(11),
      '12 GPIO18 PCM_CLK': piHeader(12), '14 GND': piHeader(14), '35 GPIO19 PCM_FS': piHeader(35), '38 GPIO20 PCM_DIN': piHeader(38),
    },
    note: 'STT·agv-qwen3 명령 해석·색 칸 인식·TTS를 처리합니다. Jetson과 Wi-Fi(MQTT)로 통신하고, 모터 명령은 보내지 않습니다. 정지 요청은 Jetson이 CAN STOP_REQUEST로 전달합니다. 부품 구매 결정 #114.',
  },
  PICAM: {
    name: 'Pi 카메라 모듈 (계획)', size: [25, 24], pos: [-112, -228], color: 0x1f6f3f, kind: 'picam', planned: true,
    pins: { CSI: [13, 0] }, note: '후진 주차용 뒤 카메라입니다. 차체 뒤쪽에 바닥을 향해 고정하고, 전진 중 목표 색 칸(빨강·주황·노랑·초록·파랑)이 보이면 정지 후 똑바로 후진하며, 칸이 화면에서 사라지면 주차 완료로 판단합니다. (3D 배치는 배선 정리용 위치이며 실제 장착 위치는 차량 뒤) 모듈 종류 확인 필요, 장착 각도 #108, 동작 확인 #111.',
  },
  PIMIC: {
    name: 'I2S MEMS 마이크 (계획)', size: [16, 14], pos: [-112, -200], color: 0x1d4f9a, kind: 'pimic', planned: true,
    pins: row(['VDD', 'GND', 'L/R', 'WS', 'SCK', 'SD'], -6.3, 6, P, 0),
    note: '음성 명령 입력용 INMP441(예정). VDD→1번(3.3V), GND→6번, L/R→14번(GND, 왼쪽 채널), SCK→12번(GPIO18), WS→35번(GPIO19), SD→38번(GPIO20). 3.3V 전용이므로 5V에 연결하지 않습니다. 모델 확정·동작 확인 #111.',
  },
  PIBTN: {
    name: '말하기 버튼 (push-to-talk, 계획)', size: [12, 12], pos: [-160, -200], color: 0x2b2f33, kind: 'pibtn', planned: true,
    pins: { A: [-3, 6], B: [3, 6] },
    note: '누르는 동안 녹음합니다. 한쪽은 11번(GPIO17), 다른 쪽은 9번(GND). 내부 풀업을 쓰므로 저항은 필요 없습니다. config.json ptt.gpio_pin = 17.',
  },
  PIPWR: {
    name: 'Pi 5 전원 USB-C 5V (미정)', size: [30, 20], pos: [-112, -172], color: 0x3b4248, kind: 'pipwr', planned: true,
    pins: { '5V': [15, 0] }, note: 'AGV 배터리 분기 또는 별도 보조배터리 중 결정해야 합니다. 부하 시 소비 전류 측정 #121.',
  },
  PISPK: {
    name: 'USB 스피커 (계획)', size: [40, 20], pos: [62, -228], color: 0x2b2f33, kind: 'pispk', planned: true,
    pins: { USB: [-20, 0] }, note: 'TTS 음성 안내용입니다. 전원 사용량 확인, 동작 확인 #111.',
  },
  PIAP: {
    name: 'Wi-Fi 공유기 또는 Pi 5 AP (미정)', size: [30, 22], pos: [62, -178], color: 0xe8ecef, kind: 'piap', planned: true,
    pins: { 'Wi-Fi': [0, -11] },
    note: 'Pi 5와 Jetson을 같은 Wi-Fi 망에 둡니다. 실습실 공유기, 휴대용 공유기, Pi 5 AP 모드 중 시험 장소에서 정합니다. Pi 5용 CAN 인터페이스는 쓰지 않습니다(2026-12-21 결정).',
  },
  RT: { name: '100Ω 종단 저항 (보유)', size: [10, 6], pos: [40, -122], color: 0xf7f3e8, kind: 'res1', pins: { A: [-5, 0], B: [5, 0] } },
};

export const groups = {
  can: 'CAN 통신', sensor: '센서', ble: '블루투스', motor: '모터 제어', power: '전원', gnd: '공통 GND', saypark: 'SayPark 확장(계획)',
};

const C = { teal: 0x0c9aa8, red: 0xd32f2f, orange: 0xf07c1b, black: 0x22262a, yellow: 0xe8b800, green: 0x2e9b4f, blue: 0x2674d9, purple: 0x8647c7, gray: 0x9aa4ab };
const w = (from, to, color, group, note, opt = {}) => ({ from, to, color: C[color], colorName: color, group, note, ...opt });

export const wires = [
  w('JETSON.USB-A 1', 'USB2CAN.USB', 'gray', 'can', 'USB 케이블 (USB-A ↔ Micro USB)', { thick: 1.7 }),
  w('USB2CAN.DB9', 'DB9T.DB9', 'black', 'can', 'DB9 직결 (단자대 암 커넥터를 USB2CAN 수 커넥터에 끼움, 선 없음)', { direct: true, thick: 2.2 }),
  w('DB9T.7 CANH', 'CANX.CANH', 'yellow', 'can', '단자대 7번 → 트랜시버 CANH, CANL과 꼬아서 배선', { twist: 1 }),
  w('DB9T.2 CANL', 'CANX.CANL', 'green', 'can', '단자대 2번 → 트랜시버 CANL, CANH와 꼬아서 배선', { twist: -1 }),
  w('DB9T.3 GND', 'RAIL.GND-1', 'black', 'gnd', '단자대 3번 → GND 레일 (CAN GND)'),
  w('CANX.CANH', 'RT.A', 'yellow', 'can', 'STM32 쪽 종단 저항'),
  w('CANX.CANL', 'RT.B', 'green', 'can', 'STM32 쪽 종단 저항'),
  w('CANX.CRX', 'NUCLEO.D15 PB8', 'blue', 'can', 'CAN1_RX'),
  w('CANX.CTX', 'NUCLEO.D14 PB9', 'blue', 'can', 'CAN1_TX'),
  w('CANX.3.3V', 'RAIL.3V3-2', 'orange', 'can', '트랜시버 전원 3.3V'),
  w('CANX.GND', 'RAIL.GND-2', 'black', 'gnd', '트랜시버 GND'),

  w('MPU.VCC', 'RAIL.3V3-3', 'orange', 'sensor', 'IMU 전원 3.3V'),
  w('MPU.GND', 'RAIL.GND-3', 'black', 'gnd', 'IMU GND'),
  w('MPU.SCL', 'NUCLEO.D10 PB6', 'blue', 'sensor', 'I2C1_SCL'),
  w('MPU.SDA', 'NUCLEO.PB7 (CN7-21)', 'blue', 'sensor', 'I2C1_SDA'),
  w('SONAR.VCC', 'RAIL.5V-2', 'red', 'sensor', '초음파 전원 5V'),
  w('SONAR.GND', 'RAIL.GND-4', 'black', 'gnd', '초음파 GND'),
  w('SONAR.TRIG', 'NUCLEO.D5 PB4', 'blue', 'sensor', 'GPIO 출력'),
  w('SONAR.ECHO', 'NUCLEO.D9 PC7', 'blue', 'sensor', 'TIM3_CH2 입력 캡처'),

  w('HM10.VCC', 'RAIL.5V-3', 'red', 'ble', 'HM-10 전원 (모듈 표기 확인)'),
  w('HM10.GND', 'RAIL.GND-5', 'black', 'gnd', 'HM-10 GND'),
  w('HM10.RXD', 'NUCLEO.D8 PA9', 'blue', 'ble', 'USART1_TX → RXD'),
  w('HM10.TXD', 'NUCLEO.D2 PA10', 'blue', 'ble', 'USART1_RX ← TXD'),
  w('HM10.VCC', 'PC.BLE', 'gray', 'ble', '무선 연결 (선 없음)', { wireless: true, fromCenter: true }),


  w('BAT.+', 'JETSON.BAT+', 'red', 'power', '기존 AGV 배선 유지', { thick: 1.6 }),
  w('BAT.-', 'JETSON.BAT-', 'black', 'gnd', '기존 AGV 배선 유지', { thick: 1.6 }),
  w('JETSON.P2 SDA', 'NUCLEO.PB7 (CN7-21)', 'blue', 'motor', 'I2C1_SDA, PCA9685(0x60) 제어, MPU6050과 브레드보드에서 분기', { shared: true }),
  w('JETSON.P2 SCL', 'NUCLEO.D10 PB6', 'teal', 'motor', 'I2C1_SCL, PCA9685(0x60) 제어, MPU6050과 브레드보드에서 분기', { shared: true }),
  w('JETSON.H2-1', 'ML.1', 'gray', 'motor', '기존 배선 유지 (확장보드 H2)', { thick: 1.4 }),
  w('JETSON.H2-2', 'ML.2', 'gray', 'motor', '기존 배선 유지 (확장보드 H2)', { thick: 1.4 }),
  w('JETSON.H3-1', 'MR.1', 'gray', 'motor', '기존 배선 유지 (확장보드 H3)', { thick: 1.4 }),
  w('JETSON.H3-2', 'MR.2', 'gray', 'motor', '기존 배선 유지 (확장보드 H3)', { thick: 1.4 }),
  w('JETSON.USB-A 2', 'NUCLEO.USB (CN1)', 'gray', 'power', 'STM32 전원, USB Mini 5핀 케이블', { thick: 1.7 }),
  w('NUCLEO.3V3 (CN6-4)', 'RAIL.3V3-1', 'orange', 'power', '3.3V 레일'),
  w('NUCLEO.5V (CN6-5)', 'RAIL.5V-1', 'red', 'power', '5V 레일'),
  w('NUCLEO.GND (CN6-6)', 'RAIL.GND-7', 'black', 'gnd', 'GND 레일'),

  // SayPark 확장(W4, 계획). 확정되면 planned를 지우고 실제 핀으로 바꿉니다.
  w('PIPWR.5V', 'PI5.USB-C 전원', 'red', 'saypark', 'Pi 5 전원 USB-C 5V (공급원 미정, #121)', { planned: true, thick: 1.4 }),
  w('PICAM.CSI', 'PI5.CSI', 'gray', 'saypark', 'CSI 22핀 케이블 (Pi 5 전용)', { planned: true, thick: 1.4 }),
  w('PIMIC.VDD', 'PI5.1 3V3', 'orange', 'saypark', 'INMP441 VDD → 1번 핀 3.3V', { planned: true }),
  w('PIMIC.GND', 'PI5.6 GND', 'black', 'saypark', 'INMP441 GND → 6번 핀', { planned: true }),
  w('PIMIC.L/R', 'PI5.14 GND', 'black', 'saypark', 'INMP441 L/R → 14번 핀 GND (왼쪽 채널로 출력)', { planned: true }),
  w('PIMIC.SCK', 'PI5.12 GPIO18 PCM_CLK', 'teal', 'saypark', 'INMP441 SCK(BCLK) → 12번 핀 GPIO18 (PCM_CLK)', { planned: true }),
  w('PIMIC.WS', 'PI5.35 GPIO19 PCM_FS', 'blue', 'saypark', 'INMP441 WS(LRCLK) → 35번 핀 GPIO19 (PCM_FS)', { planned: true }),
  w('PIMIC.SD', 'PI5.38 GPIO20 PCM_DIN', 'green', 'saypark', 'INMP441 SD(데이터) → 38번 핀 GPIO20 (PCM_DIN)', { planned: true }),
  w('PIBTN.A', 'PI5.11 GPIO17', 'purple', 'saypark', '말하기 버튼 → 11번 핀 GPIO17 (내부 풀업, 누르면 0)', { planned: true }),
  w('PIBTN.B', 'PI5.9 GND', 'black', 'saypark', '말하기 버튼 → 9번 핀 GND', { planned: true }),
  w('PI5.USB 스피커', 'PISPK.USB', 'gray', 'saypark', 'USB 스피커 (TTS 안내)', { planned: true, thick: 1.4 }),
  w('PI5.Wi-Fi', 'PIAP.Wi-Fi', 'purple', 'saypark', 'Wi-Fi(MQTT): NAV_GOAL·SLOT_STATUS·PI_HEARTBEAT·정지 요청 송신, NAV_STATUS 수신', { planned: true, wireless: true }),
  w('JETSON.Wi-Fi', 'PIAP.Wi-Fi', 'purple', 'saypark', 'Jetson 내장 Wi-Fi(JETANK 안테나), MQTT 브로커는 Jetson에 둠', { planned: true, wireless: true }),
];

// 존재하지 않는 핀과 STM32 핀 중복을 찾습니다.
export function validate() {
  const errors = [];
  const used = {};
  for (const x of wires) {
    for (const end of [x.from, x.to]) {
      const i = end.indexOf('.');
      const m = end.slice(0, i), p = end.slice(i + 1);
      if (!modules[m] || !modules[m].pins[p]) errors.push(`없는 핀: ${end}`);
      if ((m === 'NUCLEO' || m === 'RAIL') && !x.shared) (used[end] ??= []).push(x);
    }
  }
  for (const [k, v] of Object.entries(used)) if (v.length > 1) errors.push(`핀 중복: ${k}`);
  return errors;
}
