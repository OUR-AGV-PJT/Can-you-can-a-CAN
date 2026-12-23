/*
 * Rte — App과 BSW를 잇는 통로
 *
 * App은 이 헤더 하나만 포함합니다. 값은 물리 단위(%, mm, 0.1deg)로 주고받습니다.
 * CAN 신호 열거값은 can/control.dbc 기준이며, docs/DBC.md 8절 논의에 따라 바뀔 수 있습니다.
 */
#ifndef RTE_H
#define RTE_H

#include "Std_Types.h"

/* 주행 모드 (DRIVE_CMD.DriveMode) */
typedef uint8 Rte_DriveModeType;
#define RTE_DRIVEMODE_STOP			(0u)	// 정지
#define RTE_DRIVEMODE_MANUAL		(1u)	// 게임패드로 직접 조종
#define RTE_DRIVEMODE_LANE_KEEP		(2u)	// 바닥 선 따라 주행 (LKA)
#define RTE_DRIVEMODE_FOLLOW		(3u)	// 앞 물체와 거리 유지하며 따라감 (ACC)

/* 정지 요청 사유 (STOP_REQUEST.StopReason) */
typedef uint8 Rte_StopReasonType;
#define RTE_STOPREASON_NONE			(0u)	// 사유 없음
#define RTE_STOPREASON_STOP_SIGN	(1u)	// 정지 표지판 인식
#define RTE_STOPREASON_OBJECT		(2u)	// 물체 인식
#define RTE_STOPREASON_OPERATOR		(3u)	// 운영자 요청

/* Jetson 상태 (JETSON_HEARTBEAT.JetsonState) */
typedef uint8 Rte_JetsonStateType;
#define RTE_JETSONSTATE_INIT		(0u)	// 시작 중
#define RTE_JETSONSTATE_RUNNING		(1u)	// 정상 동작
#define RTE_JETSONSTATE_DEGRADED	(2u)	// 일부 기능 저하
#define RTE_JETSONSTATE_SHUTDOWN	(3u)	// 종료 중

/* 비상정지 원인 (ESTOP_STATUS.EstopCause) */
typedef uint8 Rte_EstopCauseType;
#define RTE_ESTOP_NONE				(0u)	// 원인 없음
#define RTE_ESTOP_OBSTACLE			(1u)	// 초음파 장애물 근접
#define RTE_ESTOP_HEARTBEAT_TIMEOUT	(2u)	// Jetson 하트비트 200ms 미수신
#define RTE_ESTOP_STOP_REQUEST		(3u)	// Jetson 정지 요청 (0x110)
#define RTE_ESTOP_TILT				(4u)	// 기울어짐 감지
#define RTE_ESTOP_COLLISION			(5u)	// 충돌 충격 감지

/* ECU 상태 (ECU_STATUS.EcuState) */
typedef uint8 Rte_EcuStateType;
#define RTE_ECUSTATE_INIT			(0u)	// 시작·자가 진단 중
#define RTE_ECUSTATE_NORMAL			(1u)	// 정상 (주행 가능)
#define RTE_ECUSTATE_SAFE_STOP		(2u)	// 안전 정지 중
#define RTE_ECUSTATE_FAULT			(3u)	// 고장

/* 안전 상태 (README 5.3, SafetyMgr가 정함) */
typedef uint8 Rte_SafetyStateType;
#define RTE_SAFETY_INIT				(0u)	// 자가 진단 중, 모터 정지
#define RTE_SAFETY_READY			(1u)	// 주행 명령 대기, 모터 정지
#define RTE_SAFETY_DRIVE			(2u)	// Jetson 명령대로 주행
#define RTE_SAFETY_ESTOP			(3u)	// 비상정지, 원인 해소 + 해제 명령 필요
#define RTE_SAFETY_FAULT			(4u)	// 고장, 진단 PC에서 해제 필요

/* 고장 이벤트 번호 (Dem 이벤트에 연결) */
typedef uint8 Rte_FaultIdType;
#define RTE_FAULT_HB_TIMEOUT		(0u)	// Jetson 하트비트 끊김
#define RTE_FAULT_ULTRASONIC		(1u)	// 초음파 센서 이상
#define RTE_FAULT_IMU				(2u)	// IMU 응답 없음
#define RTE_FAULT_MOTOR_DRV			(3u)	// 모터 드라이버 통신 이상
#define RTE_FAULT_TILT				(4u)	// 기울어짐
#define RTE_FAULT_COLLISION			(5u)	// 충돌 충격

/* Jetson 주행 명령 */
typedef struct {
	sint8				speedPct;		// 목표 속도 (-100 ~ 100 %)
	sint8				steeringPct;	// 조향 (-100 ~ 100 %, +: 오른쪽)
	Rte_DriveModeType	mode;			// 주행 모드
} Rte_DriveCmdType;

/* Jetson 정지 요청 */
typedef struct {
	boolean				active;			// 정지 요청 중
	Rte_StopReasonType	reason;			// 사유
} Rte_StopRequestType;

/* 비상정지 상태 */
typedef struct {
	boolean				active;			// 비상정지 중
	Rte_EstopCauseType	cause;			// 원인
} Rte_EstopStatusType;

/* 모터 출력 */
typedef struct {
	sint8				leftPct;		// 왼쪽 (-100 ~ 100 %)
	sint8				rightPct;		// 오른쪽 (-100 ~ 100 %)
} Rte_MotorOutputType;

/* 자세 */
typedef struct {
	sint16				rollDeci;		// 롤 (0.1 deg)
	sint16				pitchDeci;		// 피치 (0.1 deg)
} Rte_AttitudeType;

/* IMU 측정값 */
typedef struct {
	Rte_AttitudeType	attitude;		// 롤·피치
	uint16				accelMilliG;	// 가속도 크기 (1/1000 g, 정지 시 약 1000)
} Rte_ImuDataType;

/* Monitor 판단 결과 (SafetyMgr가 읽음) */
typedef struct {
	boolean				tilt;			// 기울어짐 지속
	boolean				collision;		// 충돌 충격 감지 (일정 시간 유지)
	boolean				imuFault;		// IMU 응답 없음
} Rte_MonitorStatusType;

/* 센서 상태 (Monitor가 내보냄) */
typedef struct {
	uint16				frontDistanceMm;	// 전방 거리 (mm)
	Rte_AttitudeType	attitude;			// 롤·피치
} Rte_SensorStatusType;

/* ---------- 읽기: Jetson → STM32 (E_NOT_OK: 아직 받은 값 없음) ---------- */

/* 최근 주행 명령 */
Std_ReturnType Rte_Read_DriveCmd(Rte_DriveCmdType *cmd);


/* 마지막 주행 명령 이후 경과 시간 (ms) */
Std_ReturnType Rte_Read_DriveCmdAgeMs(uint32 *ageMs);


/* 정지 요청 여부와 사유 */
Std_ReturnType Rte_Read_StopRequest(Rte_StopRequestType *request);


/* Jetson 상태 (하트비트에 실려 옴) */
Std_ReturnType Rte_Read_JetsonState(Rte_JetsonStateType *state);


/* 마지막 하트비트 이후 경과 시간 (ms) */
Std_ReturnType Rte_Read_HeartbeatAgeMs(uint32 *ageMs);


/* ---------- 읽기: 센서 (E_NOT_OK: 센서 고장) ---------- */

/* 전방 거리 (mm, 반사파 없으면 4000) */
Std_ReturnType Rte_Read_FrontDistanceMm(uint16 *distMm);


/* 롤·피치·가속도 크기 */
Std_ReturnType Rte_Read_ImuData(Rte_ImuDataType *imu);


/* ---------- 읽기: App 모듈끼리 ---------- */

/* SafetyMgr가 정한 비상정지 상태 */
Std_ReturnType Rte_Read_EstopStatus(Rte_EstopStatusType *status);


/* SafetyMgr가 정한 안전 상태 (DriveCtrl이 읽음, 쓰기 전에는 E_NOT_OK) */
Std_ReturnType Rte_Read_SafetyState(Rte_SafetyStateType *state);


/* Monitor 판단 결과 (SafetyMgr가 읽음) */
Std_ReturnType Rte_Read_MonitorStatus(Rte_MonitorStatusType *status);


/* ---------- 읽기: 고장 상태 ---------- */

/* 고장 이벤트가 지금 고장 중인지 */
Std_ReturnType Rte_Read_FaultActive(Rte_FaultIdType faultId, boolean *active);


/* 삭제되지 않은 고장코드가 있는지 (FAULT 해제 조건) */
Std_ReturnType Rte_Read_FaultStored(boolean *stored);


/* ---------- 쓰기 ---------- */

/* 비상정지 상태 (SafetyMgr → CAN) */
Std_ReturnType Rte_Write_EstopStatus(const Rte_EstopStatusType *status);


/* 모터 출력 (DriveCtrl → 모터 드라이버, CAN), E_NOT_OK: 모터 드라이버 통신 실패 */
Std_ReturnType Rte_Write_MotorOutput(const Rte_MotorOutputType *output);


/* 안전 상태 (SafetyMgr → DriveCtrl) */
Std_ReturnType Rte_Write_SafetyState(Rte_SafetyStateType state);


/* Monitor 판단 결과 (Monitor → SafetyMgr) */
Std_ReturnType Rte_Write_MonitorStatus(const Rte_MonitorStatusType *status);


/* ECU 상태 (SafetyMgr → CAN) */
Std_ReturnType Rte_Write_EcuState(Rte_EcuStateType state);


/* 센서 상태 (Monitor → CAN) */
Std_ReturnType Rte_Write_SensorStatus(const Rte_SensorStatusType *status);


/* ---------- App 실행 (App을 부르는 곳은 Rte 하나뿐, BSW는 App을 모름) ---------- */

/* App 초기화: Target(main)이 EcuM_Init 다음에 호출 */
void Rte_Start(void);


/* App 10ms 실행: Os 10ms 태스크가 호출, 순서는 감시 → 안전 판단 → 출력 */
void Rte_Run10ms(void);


/* ---------- 서비스 호출 ---------- */

/* 고장 발생·해제 보고 (→ Dem) */
Std_ReturnType Rte_Call_ReportFault(Rte_FaultIdType faultId, boolean failed);


/* B1 현장 복구 버튼의 현재 입력 */
boolean Rte_Read_RecoveryPressed(void);

/* 부팅 후 경과 시간 (ms) */
uint32 Rte_Call_GetTimeMs(void);

#endif /* RTE_H */
