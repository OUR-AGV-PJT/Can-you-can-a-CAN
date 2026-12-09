/*
 * Com — CAN 메시지 송수신 (BSW)
 *
 * DBC 생성 코드(gen/control.c)로 신호를 포장·해석하고, 롤링 카운터와 수신 시각을 관리합니다.
 * CAN ID와 비트 위치는 이 모듈 밖으로 나가지 않습니다. 값은 물리 단위(%, mm, 0.1deg)입니다.
 */
#ifndef COM_H
#define COM_H

#include "Std_Types.h"

/* Jetson 주행 명령 (DRIVE_CMD 0x100) */
typedef struct {
	sint8	targetSpeedPct;		// 목표 속도 (-100 ~ 100 %)
	sint8	steeringPct;		// 조향 (-100 ~ 100 %, +: 오른쪽)
	uint8	driveMode;			// 주행 모드 (DBC 값 테이블, 정의 밖 값은 0 STOP으로 바꿈)
} Com_DriveCmdType;

/* 초기화: 수신 값·카운터·송신 값 비움 */
void Com_Init(void);


/* 수신 대기열을 비우며 메시지 해석 (10ms 태스크) */
void Com_MainFunctionRx(void);


/* 주기가 된 상태 메시지 송신 (10ms 태스크) */
void Com_MainFunctionTx(void);


/* ---------- 수신 값 읽기 (E_NOT_OK: 아직 받은 적 없음) ---------- */

/* 최근 주행 명령 */
Std_ReturnType Com_GetDriveCmd(Com_DriveCmdType *cmd);


/* 마지막 주행 명령 이후 경과 시간 (ms) */
Std_ReturnType Com_GetDriveCmdAgeMs(uint32 *ageMs);


/* 최근 정지 요청 여부와 사유 */
Std_ReturnType Com_GetStopRequest(boolean *active, uint8 *reason);


/* 최근 Jetson 상태 */
Std_ReturnType Com_GetJetsonState(uint8 *state);


/* 마지막 하트비트 이후 경과 시간 (ms) */
Std_ReturnType Com_GetHeartbeatAgeMs(uint32 *ageMs);


/* ---------- 송신 값 쓰기 (다음 송신 주기에 실림) ---------- */

/* 비상정지 상태 (ESTOP_STATUS 0x010) */
void Com_SetEstopStatus(boolean active, uint8 cause);


/* 모터 출력 (MOTOR_STATUS 0x200) */
void Com_SetMotorStatus(sint8 leftPct, sint8 rightPct);


/* 센서 값 (SENSOR_STATUS 0x220) */
void Com_SetSensorStatus(uint16 frontDistanceMm, sint16 rollDeci, sint16 pitchDeci);


/* ECU 상태 (ECU_STATUS 0x300) */
void Com_SetEcuState(uint8 state);


/* 활성 고장코드 개수 (ECU_STATUS 0x300) */
void Com_SetActiveDtcCount(uint8 count);


/* ---------- 진단 ---------- */

/* 롤링 카운터가 1씩 늘지 않은 수신 횟수 (유실·중복, 같은 카운터 반복은 새 프레임으로 인정 안 함) */
uint32 Com_GetCounterErrorCount(void);


/* 수신 대기열이 가득 차 버린 프레임 수 */
uint32 Com_GetRxOverflowCount(void);

#endif /* COM_H */
