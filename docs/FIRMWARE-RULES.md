# STM32 펌웨어 개발 규칙

STM32(NUCLEO-F103RB) 펌웨어를 AUTOSAR식 계층으로 나눠 개발하기 위한 규칙입니다. STM32 HAL과 CubeMX 생성 코드를 그대로 쓰면서, 기능 코드(App)를 하드웨어와 분리해 PC(SIL)와 보드에서 같은 코드로 동작하게 하는 것이 목적입니다.

- 적용 범위: `firmware/` 전체
- 참고 문서: AUTOSAR Layered Software Architecture, AUTOSAR SWS(Can Driver, COM, DEM, NVRAM Manager), MISRA C:2012, ST UM1725(HAL), ST UM1718(CubeMX)
- 이 문서는 실제 AUTOSAR 규격을 따르는 것이 아니라 구조와 이름 짓는 법을 빌려 축소한 팀 규칙입니다.

---

## 1. 계층 구조

```
App (SWC)   기능 로직: 무엇을 할지 판단        예) 장애물이면 정지
   ↓
Rte         App과 BSW를 잇는 통로              예) Rte_Write_EstopStatus()
   ↓
Bsw         공용 서비스: 통신·진단·저장·스케줄러  예) Com, Dem, Dcm, NvM, Os
   ↓
Mcal        칩 드라이버: 하드웨어를 함수로 감쌈   예) Can_Write() → HAL_CAN_AddTxMessage()
   ↓
STM32 HAL / 하드웨어
```

- 위로 갈수록 추상화(무엇을), 아래로 갈수록 구체화(어떻게)됩니다.
- `Mcal`만 보드용(`stm32`)과 PC용(`host`) 두 벌을 두고, 나머지 층은 한 벌로 양쪽에서 씁니다.

## 2. 폴더 구조

```
firmware/
├── Common/                 # 모든 층이 쓰는 공통 타입 (Std_Types.h, Platform_Types.h, Compiler.h)
├── App/                    # 기능 모듈(SWC): SafetyMgr, DriveCtrl, Monitor, LogMgr
├── Rte/                    # Rte.h, Rte.c
├── Bsw/
│   ├── Os/                 # 1/10/100ms 주기 스케줄러
│   ├── Com/                # CAN 메시지 송수신
│   │   └── gen/            # DBC에서 생성한 코드 (직접 수정 금지)
│   ├── Dem/                # 고장코드 관리
│   ├── Dcm/                # UDS 진단 응답 (BLE)
│   ├── IoHwAb/             # 장치 추상화: 모터(PCA9685·TB6612), 초음파, IMU(MPU-6050)
│   ├── EcuM/               # 시작 순서 관리 (보드·PC 공통 초기화)
│   └── NvM/                # 비휘발성 저장 (후속)
├── Mcal/
│   ├── stm32/              # 보드용 MCAL: 안에서 HAL 호출
│   └── host/               # PC용 MCAL: SocketCAN, 모의 I2C·센서·플래시
├── Target/
│   ├── stm32/              # can_you_can_a_can/: .ioc, Core/(main.c 등), Drivers/(HAL) — CubeMX 생성
│   └── host/               # PC용 main.c (SIL 실행 시작점)
├── Config/                 # 모듈 설정 헤더 (*_Cfg.h)
└── Test/                   # Unity 단위 테스트
```

| 빌드 | 포함 폴더 | 결과물 |
|---|---|---|
| 보드용 | Common, App, Rte, Bsw, Config, `Mcal/stm32`, `Target/stm32` | `agv_ecu.elf` (보드, STM-Simulator) |
| PC용(SIL) | Common, App, Rte, Bsw, Config, `Mcal/host`, `Target/host` | `ecu_sim` (Linux 실행 파일) |
| 단위 테스트 | 시험 대상 모듈, Test, 모의 함수 | `test_<모듈>` |

## 3. 호출 규칙

### 3.1 허용 방향

| 호출하는 층 | 호출할 수 있는 층 | 금지 |
|---|---|---|
| `Target` (main.c) | `EcuM_Init()`, `Rte_Start()`, `Os_Start()` | 기능 로직 작성 |
| `App` | `Rte` | `Bsw`, `Mcal`, HAL 직접 호출 |
| `Rte` | `Bsw`, App의 `_Init`·주기 함수(`Rte_Start`, `Rte_Run<주기>` 안에서만) | `Mcal`, HAL, 판단 로직 |
| `Bsw` | 같은 `Bsw`의 다른 모듈, `Mcal` | `App`, `Rte` 호출, HAL 직접 호출 |
| `Mcal/stm32` | STM32 HAL | 위층 호출 (콜백 제외) |
| `Os` (스케줄러) | 태스크 표에 등록된 `Bsw`의 `MainFunction`과 `Rte_Run<주기>` | `App` 직접 호출 |

- 아래층은 위층을 부르지 않습니다. 아래에서 위로 알려야 할 때(수신, 완료)는 **콜백**을 씁니다(3.2).
- 층을 건너뛰지 않습니다. App이 `Com_…`이나 `Can_…`을 직접 부르지 않습니다.
- App과 BSW는 서로 모릅니다. App을 부르는 곳은 `Rte` 하나뿐이고(AUTOSAR에서 Rte가 Runnable을 실행하는 방식), BSW·Config 파일은 App 헤더를 포함하지 않습니다.

### 3.2 콜백 규칙

- 아래층이 위층에 알리는 함수는 `<위층모듈>_<사건>` 이름으로, 위층이 구현하고 아래층이 부릅니다.
  - 예: `Can`(MCAL)이 프레임을 받으면 `Com_RxIndication(id, data, len)`을 호출합니다.
- 콜백 선언은 `<위층모듈>_Cbk.h`에 둡니다(예: `Bsw/Com/Com_Cbk.h`). 아래층은 이 헤더만 포함합니다.
- 인터럽트 문맥에서 불리는 콜백은 버퍼에 넣기만 하고 즉시 돌아갑니다. 처리는 주기 함수에서 합니다.

### 3.3 헤더 포함 규칙

| 파일 위치 | 포함할 수 있는 헤더 |
|---|---|
| `App/` | `Rte.h`, `Std_Types.h`, 자기 모듈 헤더 |
| `Rte/` | `Bsw` 모듈 헤더, `Std_Types.h` |
| `Bsw/` | 다른 `Bsw` 모듈 헤더, `Mcal` 헤더, `Config/*_Cfg.h`, `Std_Types.h` |
| `Mcal/stm32/` | `stm32f1xx_hal.h`, CubeMX 생성 헤더(`can.h`, `i2c.h` 등), `*_Cbk.h`, `Std_Types.h` |
| `Mcal/host/` | 표준 C·POSIX·SocketCAN 헤더, `*_Cbk.h`, `Std_Types.h` |

- `stm32f1xx_hal.h`를 포함하는 파일은 `Mcal/stm32/`와 `Target/stm32/`에만 있어야 합니다. 리뷰와 CI에서 이를 검사합니다.
- `Mcal/stm32/`와 `Mcal/host/`의 같은 모듈은 **같은 헤더 하나**(`Mcal/Mcal_<모듈>.h`)를 공유합니다. 함수 선언이 두 벌이 되지 않게 합니다.

## 4. 이름 규칙

AUTOSAR 방식대로 **모듈 이름을 접두어**로 붙입니다.

| 대상 | 형식 | 예 |
|---|---|---|
| 파일 | `<모듈>.c`, `<모듈>.h` | `Com.c`, `SafetyMgr.h` |
| MCAL 파일 | `Mcal_<모듈>.c`, `Mcal_<모듈>.h` | `Mcal_Can.h`, `Mcal/stm32/Mcal_Can.c` |
| 설정 헤더 | `<모듈>_Cfg.h` | `Can_Cfg.h`, `Os_Cfg.h` |
| 콜백 헤더 | `<모듈>_Cbk.h` | `Com_Cbk.h` |
| 공개 함수 | `<모듈>_<동사><대상>` | `Can_Write()`, `Dem_ReportEvent()`, `NvM_WriteBlock()` |
| 초기화 | `<모듈>_Init()` | `Com_Init()` |
| 주기 함수 | `<모듈>_MainFunction()` 또는 `<모듈>_Run<주기>()` | `Dem_MainFunction()`, `SafetyMgr_Run10ms()` |
| RTE 함수 | `Rte_Read_<신호>`, `Rte_Write_<신호>`, `Rte_Call_<서비스>` | `Rte_Read_FrontDistance()`, `Rte_Write_EstopStatus()` |
| 내부 함수 | `static`, 소문자 모듈 접두어 | `static void can_fill_header(...)` |
| 모듈 전역 변수 | `static`, 소문자 모듈 접두어 | `static uint8 com_txCounter;` |
| 매크로·상수 | 대문자 모듈 접두어 | `CAN_TX_TIMEOUT_MS`, `SAFETYMGR_STOP_DIST_MM` |
| 타입 | `<모듈>_<이름>Type` | `Dem_EventIdType`, `Can_PduType` |
| 열거값 | 대문자 모듈 접두어 | `DEM_EVENT_HB_TIMEOUT` |

- 다른 파일에 공개하지 않는 함수와 변수는 반드시 `static`으로 선언합니다.
- CubeMX와 HAL이 만든 이름(`hcan`, `MX_CAN_Init`)은 그대로 둡니다. `Mcal/stm32/` 밖에서는 이 이름을 쓰지 않습니다.

## 5. 공통 타입

AUTOSAR 구조대로 세 파일로 나누고, 모듈은 `Std_Types.h` 하나만 포함합니다.

| 파일 | 내용 | 바뀌는 경우 |
|---|---|---|
| `Platform_Types.h` | `uint8`~`sint32`, `float32`, `boolean`, `TRUE`/`FALSE`, CPU 정보 | 칩이 바뀔 때 |
| `Compiler.h` | `NULL_PTR`, `INLINE`, `COMPILER_UNUSED` | 컴파일러가 바뀔 때 |
| `Std_Types.h` | `Std_ReturnType`, `E_OK`/`E_NOT_OK`, `STD_ON`/`STD_OFF` (위 두 파일 포함) | 거의 바뀌지 않음 |

핵심 정의는 아래와 같습니다.

```c
#include <stdint.h>
#include <stdbool.h>

typedef uint8_t  uint8;   typedef int8_t  sint8;
typedef uint16_t uint16;  typedef int16_t sint16;
typedef uint32_t uint32;  typedef int32_t sint32;
typedef bool     boolean;

typedef uint8 Std_ReturnType;
#define E_OK     ((Std_ReturnType)0u)
#define E_NOT_OK ((Std_ReturnType)1u)
```

- 실패할 수 있는 공개 함수는 `Std_ReturnType`을 돌려주고, 호출하는 쪽은 반드시 결과를 확인합니다.
- `int`, `long`처럼 크기가 정해지지 않은 타입은 쓰지 않습니다.

## 6. 층별 규칙

### 6.1 Mcal

- 하드웨어 하나(CAN, I2C, 입력 캡처, UART, 플래시, GPIO, 워치독, 타이머)를 모듈 하나로 감쌉니다.
- 함수 단위는 **기능 단위**로 크게 잡습니다. HAL 함수마다 1:1로 만들지 않습니다.
  - 예: 초음파는 펄스 측정 HAL을 감추고 `Icu_GetDistanceMm()` 하나만 공개합니다.
- 모듈과 함수 (파일은 `Mcal_<모듈>.h`, 4절):

| 모듈 | 공개 함수 | 보드용 내부 | PC용 내부 (SIL) |
|---|---|---|---|
| `Can` | `Can_Init`, `Can_Write`, `Can_MainFunction_Read`, `Can_IsBusOff` / 콜백 `Com_RxIndication` | bxCAN HAL, 수신 인터럽트 | SocketCAN `vcan0` 폴링 |
| `I2c` | `I2c_Write`, `I2c_Read` | I2C1 HAL, 2ms 제한, 오류 시 재초기화 | 가상 PCA9685·MPU-6050 |
| `Icu` | `Icu_Init`, `Icu_StartMeasurement`, `Icu_GetDistanceMm` | PB4 Trig + TIM3 CH2 입력 캡처 | SIL 입력 `distance_mm` |
| `Uart` | `Uart_Init`, `Uart_Write`, `Uart_Read` | USART1 HAL (HM-10), 인터럽트 송수신 | 가상 터미널(pty) |
| `Gpt` | `Gpt_Init`, `Gpt_GetTickMs` | SysTick | `clock_gettime` |
| `Wdg` | `Wdg_Trigger` | IWDG (약 0.8초) | 빈 함수 |
| `Fls` | (후속) `Fls_Erase`, `Fls_Write`, `Fls_Read` | 내부 플래시 HAL | PC 파일 |

- PC용 가상 장치의 값과 고장은 SIL 입력 파일(`/tmp/ecu_sim_input`, `Mcal/host/SimInput.h`)로 넣습니다.

- `Mcal`에는 판단 로직을 넣지 않습니다. 값을 읽고 쓰는 일만 합니다.

### 6.2 Bsw

- `Os`: 주기 태스크 표(`Os_Cfg.h`)에 등록된 함수를 1/10/100ms마다 호출합니다. 태스크 하나의 실행 시간이 주기를 넘지 않게 합니다.
- `Com`: DBC 생성 코드(`Bsw/Com/gen/`)로 신호를 포장·해석하고, 롤링 카운터와 수신 시각을 관리합니다. CAN ID와 비트 위치는 `Com` 밖으로 나가지 않습니다.
- `Dem`: 고장 이벤트를 받아 고장코드 상태(ISO 14229 testFailed·confirmed)를 RAM에 관리합니다. 내부 플래시 저장은 `NvM`(후속)에 맡깁니다.
- `Dcm`: BLE로 들어온 UDS 요청을 해석해 `Dem`에 조회·삭제를 요청합니다. 프레임 형식은 `Bsw/Dcm/Dcm.h`에 있습니다.
- `IoHwAb`: MCAL 위에서 장치(모터, 초음파, IMU)를 물리값(%, mm, 0.1deg)으로 제공합니다. `Rte`는 MCAL 대신 이 모듈을 부릅니다.
- `EcuM`: 모든 층의 `_Init`을 정해진 순서로 부릅니다. 시작하면 가장 먼저 모터 정지 명령을 보냅니다.
- `NvM`: 저장 블록 단위로 `Fls`를 사용합니다. 모터 정지 상태에서만 지우기·쓰기를 수행합니다([초기 기획서](INITIAL-PLAN.md) F10).

### 6.3 Rte

- App이 포함하는 헤더는 `Rte.h` 하나입니다.
- `Rte` 함수에는 판단 로직을 넣지 않고, App의 이름을 BSW 함수에 연결하기만 합니다.
- 단위 테스트에서는 `Rte` 함수를 모의 함수로 바꿔 App만 따로 시험합니다.

### 6.4 App

- 기능 하나를 모듈(SWC) 하나로 만들고, `_Init()`과 주기 함수만 공개합니다.
- 하드웨어, CAN ID, 메시지 비트 위치, HAL 이름을 몰라야 합니다. 값은 물리 단위(mm, %, deg)로 다룹니다.
- 모듈끼리 직접 부르지 않고, 필요한 값은 `Rte`를 거쳐 주고받습니다.

## 7. CubeMX·HAL 사용 규칙

- `.ioc`와 CubeMX 생성물은 `Target/stm32/`에만 둡니다.
- CubeMX 생성 옵션
  - Project Manager → Code Generator → "Generate peripheral initialization as a pair of '.c/.h' files per peripheral"을 켭니다.
    - CubeMX가 `can.c/h`, `i2c.c/h`처럼 주변장치마다 파일을 만들고, `Mcal/stm32/`는 `can.h`를 포함해 핸들(`hcan`)을 씁니다.
    - Windows는 파일 이름의 대소문자를 구분하지 않아 `can.h`와 `Can.h`를 같은 파일로 봅니다. 그래서 MCAL 파일은 `Mcal_` 접두어를 붙입니다(4절). 함수 이름(`Can_Write`)은 그대로입니다.
  - Toolchain은 CMake로 하고, 팀이 같은 값을 씁니다.
- 빌드와 IDE는 `firmware/CMakeLists.txt`를 기준으로 합니다(CLion에서 `firmware/` 폴더를 엽니다).
  - 프리셋 `stm32-debug`, `stm32-release`가 CubeMX 생성 CMake(`cmake/stm32cubemx`)를 포함해 `agv_ecu.elf`를 만듭니다.
- 생성 파일은 `USER CODE BEGIN` ~ `USER CODE END` 사이만 고칩니다. 다른 곳을 고치면 다시 생성할 때 사라집니다.
- `main.c`의 `USER CODE` 구역에는 `Mcal_Init()`, `Bsw_Init()`, `App_Init()`, `Os_Start()` 호출만 둡니다. 기능 코드는 넣지 않습니다.
- HAL 콜백(`HAL_CAN_RxFifo0MsgPendingCallback` 등)은 `Mcal/stm32/`의 해당 모듈 파일에 구현합니다.
- `Drivers/`(HAL 원본)는 수정하지 않습니다.
- `.ioc`를 바꾸면 다시 생성한 결과와 `.ioc`를 **같은 커밋**에 넣고, 커밋 메시지에 바꾼 설정(핀, 클록, 주변장치)을 적습니다.
- `HAL_Delay()`는 초기화 중에만 씁니다. 주기 태스크와 인터럽트에서는 쓰지 않습니다.

## 8. DBC와 생성 코드

- CAN 메시지 정의의 기준은 `can/control.dbc` 하나입니다.
- STM32용 C 코드는 아래 명령으로 생성하고 `Bsw/Com/gen/`에 둡니다. 생성 파일은 직접 고치지 않습니다.
  ```
  python -m cantools generate_c_source can/control.dbc --no-floating-point-numbers -o firmware/Bsw/Com/gen
  ```
  - `--no-floating-point-numbers`: F103에는 FPU가 없어 신호를 원시 정수로 다룹니다(예: Roll 0.1deg → 원시값 그대로 `sint16`).
  - `--node`는 쓰지 않습니다. 단위 테스트가 STM32 수신 메시지도 포장해야 하기 때문입니다. 쓰지 않는 함수는 보드 빌드에서 링커가 지웁니다.
- DBC를 바꾸면 DBC, 생성 코드, `docs/DBC.md`를 같은 커밋에 넣고, Jetson 담당자에게 알립니다.
- DBC를 바꾸면 `python firmware/Test/gen_codec_vectors.py`로 시험 벡터도 다시 만들고, `ctest --preset host`로 C 코드와 Python 결과가 같은지 확인합니다.

## 9. 인터럽트와 타이밍

- 인터럽트에서는 플래그 설정이나 링 버퍼 저장만 하고 즉시 돌아갑니다([초기 기획서](INITIAL-PLAN.md) 5.7).
- 인터럽트와 주기 함수가 함께 쓰는 변수는 `volatile`로 선언하고, 읽기·쓰기를 임계 구역으로 보호합니다.
- 주기 함수 안에서 무한 대기(`while (!flag);`)를 하지 않습니다. 시간 제한을 두고 실패를 보고합니다.
- 각 태스크의 최악 실행 시간을 측정해 `Os_Cfg.h` 주석에 기록합니다.

## 10. C 코딩 규칙

[초기 기획서](INITIAL-PLAN.md) 5.7절 규칙에 아래를 더합니다.

- 동적 메모리(`malloc`, `free`), 재귀, `goto`를 쓰지 않습니다.
- 모든 `switch`에 `default`를 둡니다.
- 정의되지 않은 신호 값(예: 값 표에 없는 `DriveMode`)은 안전한 쪽(정지)으로 처리합니다.
- 변경하지 않는 포인터 인자는 `const`로 선언합니다.
- 부호가 있는 값과 없는 값, 크기가 다른 정수 사이에는 명시적으로 형변환합니다.
- 매직 넘버 대신 이름 있는 상수를 씁니다(`SAFETYMGR_STOP_DIST_MM`).
- 컴파일 옵션은 `-Wall -Wextra`를 켜고, 경고가 없는 상태를 유지합니다.
- 한 함수는 한 화면(약 60줄) 안에 들어오게 나눕니다.

## 11. 테스트

- 단위 테스트는 Unity로 작성하고 `Test/test_<모듈>.c`에 둡니다.
- 아래층 함수는 CMock(또는 직접 작성한 모의 함수)로 바꿔 시험합니다.
  - App 시험: `Rte`를 모의 함수로 대체
  - Bsw 시험: `Mcal`을 모의 함수로 대체
- 안전 기능(비상정지, 하트비트 타임아웃, 상태 전이)은 경계값 시험을 반드시 포함합니다.
  - 예: 하트비트 199ms는 주행 유지, 200ms는 정지
- App 시험은 공용 가짜 Rte(`Test/fake_Rte.c`)로 입력을 정하고 출력·고장 보고를 확인합니다.
- SIL 시나리오(정상 주행 → 장애물 → 하트비트 단절 → 복귀, 기울기, 센서 고장)는 `vcan0`에서 스크립트로 실행합니다(#68).
  ```
  wsl -d Ubuntu-26.04 -- bash firmware/Test/sil/setup_vcan.sh     # vcan0 준비 (sudo)
  cmake --preset sil && cmake --build --preset sil                 # ecu_sim 빌드 (firmware/에서)
  python3 firmware/Test/sil/scenario.py --repeat 3                  # 결과: docs/results/sil/
  ```
- 진단 조회는 `tools/diag/agv_diag.py`(ping, count, read, clear)를 씁니다. SIL에서는 `/tmp/ecu_sim_uart`에 연결합니다.
- GitHub Actions(`firmware-ci.yml`)가 푸시마다 단위 시험·커버리지, cppcheck, 보드 빌드, SIL 시나리오를 실행합니다(#67).

## 12. 커밋

- 커밋 메시지와 Issue 연결 방법은 [WBS.md](WBS.md)의 "커밋으로 WBS 갱신"을 따릅니다.
- 한 커밋에는 한 가지 목적의 변경만 넣습니다. CubeMX 재생성, DBC 재생성은 각각 따로 커밋합니다.
