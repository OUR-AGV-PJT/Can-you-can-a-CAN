/* 가짜 Rte: App 단위 시험이 입력을 정하고 출력·고장 보고를 확인 (FIRMWARE-RULES 11절) */
#ifndef FAKE_RTE_H
#define FAKE_RTE_H

#include "Rte.h"

/* 시험이 정하는 입력과 기록되는 출력 */
typedef struct {
	/* 입력 (has*가 FALSE면 해당 Rte_Read는 E_NOT_OK) */
	uint32 nowMs;
	boolean pressed;
	boolean					hasHb;
	uint32					hbAgeMs;
	boolean					hasCmd;
	Rte_DriveCmdType		cmd;
	uint32					cmdAgeMs;
	boolean					hasStop;
	Rte_StopRequestType		stop;
	boolean					hasDist;
	uint16					distMm;
	boolean					hasImu;
	Rte_ImuDataType			imu;
	boolean					hasSafety;
	Rte_SafetyStateType		safety;
	boolean					hasMonitor;
	Rte_MonitorStatusType	monitor;
	boolean					faultActive[8];		// faultActive[f] : 고장 f가 지금 고장 중
	boolean					faultStored;
	Std_ReturnType			motorWriteResult;	// Rte_Write_MotorOutput 반환값

	/* 출력 */
	Rte_SafetyStateType		outSafety;
	Rte_EstopStatusType		outEstop;
	Rte_EcuStateType		outEcu;
	Rte_MotorOutputType		outMotor;
	Rte_MonitorStatusType	outMonitor;
	Rte_SensorStatusType	outSensor;
	sint8					reported[8];		// reported[f] : 마지막 보고 (-1 없음, 0 해소, 1 고장)
} fake_RteType;

extern fake_RteType fake_rte;

/* 모든 입력을 정상 기본값으로 (하트비트·명령 정상, 거리 2m, IMU 수평) */
void fake_rte_reset(void);

#endif /* FAKE_RTE_H */
