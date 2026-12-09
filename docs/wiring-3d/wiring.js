// 배선도의 단일 기준 데이터입니다. 단위는 mm이며, x는 오른쪽, z는 화면 앞쪽입니다.
const P = 2.54;

function row(names, x, z, dx, dz) {
  return Object.fromEntries(names.map((n, i) => [n, [x + dx * i, z + dz * i]]));
}

// NUCLEO-64의 morpho 19행을 기준으로 실제 핀 위치를 계산합니다.
const R = (r) => -8 + (r - 1) * P;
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
    pins: { 'USB-A 1': [49, -30], 'USB-A 2': [49, -14], 'BAT+': [-49, -12], 'BAT-': [-49, 12], 'H2-1': [-46, 26], 'H2-2': [-46, 31], 'H3-1': [-40, 37], 'H3-2': [-34, 37], 'P2 SDA': [20, 37], 'P2 SCL': [28, 37] },
    note: '확장보드에 내장된 PCA9685(0x60)와 TB6612FNG로 모터를 구동합니다. P2(OLED 커넥터)의 SDA·SCL만 STM32에 연결하고 GND·3V3은 연결하지 않습니다.',
  },
  USB2CAN: {
    name: 'USB2CAN (Innomaker)', size: [56.5, 31.2], pos: [-45, -112], color: 0x1d7a3c, kind: 'usb2can',
    pins: { USB: [-27, 0], 'DB9-7 CANH': [34, -5], 'DB9-2 CANL': [34, 0], 'DB9-3 GND': [34, 5] },
    note: '보드의 120Ω 점퍼를 켭니다. DB9 수 커넥터에 직접 연결합니다.',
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
  RT: { name: '100Ω 종단 저항 (보유)', size: [10, 6], pos: [40, -122], color: 0xf7f3e8, kind: 'res1', pins: { A: [-5, 0], B: [5, 0] } },
};

export const groups = {
  can: 'CAN 통신', sensor: '센서', ble: '블루투스', motor: '모터 제어', power: '전원', gnd: '공통 GND',
};

const C = { teal: 0x0c9aa8, red: 0xd32f2f, orange: 0xf07c1b, black: 0x22262a, yellow: 0xe8b800, green: 0x2e9b4f, blue: 0x2674d9, purple: 0x8647c7, gray: 0x9aa4ab };
const w = (from, to, color, group, note, opt = {}) => ({ from, to, color: C[color], colorName: color, group, note, ...opt });

export const wires = [
  w('JETSON.USB-A 1', 'USB2CAN.USB', 'gray', 'can', 'USB 케이블 (Micro USB)', { thick: 1.7 }),
  w('USB2CAN.DB9-7 CANH', 'CANX.CANH', 'yellow', 'can', 'CANH, CANL과 꼬아서 배선', { twist: 1 }),
  w('USB2CAN.DB9-2 CANL', 'CANX.CANL', 'green', 'can', 'CANL, CANH와 꼬아서 배선', { twist: -1 }),
  w('USB2CAN.DB9-3 GND', 'RAIL.GND-1', 'black', 'gnd', 'CAN GND'),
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
