/*
 * Rte — App과 BSW를 잇는 통로
 *
 * App은 이 헤더 하나만 포함합니다. 값은 물리 단위(%, mm, 0.1deg)로 주고받습니다.
 * 열거값은 can/control.dbc 기준이며, docs/DBC.md 8절 논의에 따라 바뀔 수 있습니다.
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

/* 고장 이벤트 번호 (Dem에서 정의 예정) */
typedef uint16 Rte_FaultIdType;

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

/* 센서 상태 (Monitor가 내보냄) */
typedef struct {
	uint16				frontDistanceMm;	// 전방 거리 (mm)
	Rte_AttitudeType	attitude;			// 롤·피치
} Rte_SensorStatusType;

/* ---------- 읽기: Jetson → STM32 (E_NOT_OK: 아직 받은 값 없음) ---------- */

/* 최근 주행 명령 */
Std_ReturnType Rte_Read_DriveCmd(Rte_DriveCmdType *cmd);


/* 정지 요청 여부와 사유 */
Std_ReturnType Rte_Read_StopRequest(Rte_StopRequestType *request);


/* Jetson 상태 (하트비트에 실려 옴) */
Std_ReturnType Rte_Read_JetsonState(Rte_JetsonStateType *state);


/* 마지막 하트비트 이후 경과 시간 (ms) */
Std_ReturnType Rte_Read_HeartbeatAgeMs(uint32 *ageMs);


/* ---------- 읽기: 센서 (E_NOT_OK: 측정 실패) ---------- */

/* 전방 거리 (mm) */
Std_ReturnType Rte_Read_FrontDistanceMm(uint16 *distMm);


/* 롤·피치 */
Std_ReturnType Rte_Read_Attitude(Rte_AttitudeType *attitude);


/* ---------- 읽기: App 모듈끼리 ---------- */

/* SafetyMgr가 정한 비상정지 상태 (DriveCtrl이 읽음) */
Std_ReturnType Rte_Read_EstopStatus(Rte_EstopStatusType *status);


/* ---------- 쓰기 ---------- */

/* 비상정지 상태 (SafetyMgr → CAN, DriveCtrl) */
Std_ReturnType Rte_Write_EstopStatus(const Rte_EstopStatusType *status);


/* 모터 출력 (DriveCtrl → 모터 드라이버, CAN) */
Std_ReturnType Rte_Write_MotorOutput(const Rte_MotorOutputType *output);


/* ECU 상태 (SafetyMgr → CAN) */
Std_ReturnType Rte_Write_EcuState(Rte_EcuStateType state);


/* 센서 상태 (Monitor → CAN) */
Std_ReturnType Rte_Write_SensorStatus(const Rte_SensorStatusType *status);


/* ---------- 서비스 호출 ---------- */

/* 고장 발생·해제 보고 (→ Dem) */
Std_ReturnType Rte_Call_ReportFault(Rte_FaultIdType faultId, boolean failed);


/* 부팅 후 경과 시간 (ms) */
uint32 Rte_Call_GetTimeMs(void);

#endif /* RTE_H */
