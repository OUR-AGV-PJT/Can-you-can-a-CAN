/* 가짜 Rte 구현 */
#include "fake_Rte.h"

fake_RteType fake_rte;


/* 모든 입력을 정상 기본값으로 */
void fake_rte_reset(void)
{
	uint8 i;

	fake_rte.nowMs = 0u;
	fake_rte.pressed = FALSE;
	fake_rte.hasHb = TRUE;
	fake_rte.hbAgeMs = 10u;
	fake_rte.hasCmd = TRUE;
	fake_rte.cmd.speedPct = 0;
	fake_rte.cmd.steeringPct = 0;
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	fake_rte.cmdAgeMs = 10u;
	fake_rte.hasStop = FALSE;
	fake_rte.stop.active = FALSE;
	fake_rte.stop.reason = RTE_STOPREASON_NONE;
	fake_rte.hasDist = TRUE;
	fake_rte.distMm = 2000u;
	fake_rte.hasImu = TRUE;
	fake_rte.imu.attitude.rollDeci = 0;
	fake_rte.imu.attitude.pitchDeci = 0;
	fake_rte.imu.accelMilliG = 1000u;
	fake_rte.hasSafety = TRUE;
	fake_rte.safety = RTE_SAFETY_READY;
	fake_rte.hasMonitor = TRUE;
	fake_rte.monitor.tilt = FALSE;
	fake_rte.monitor.collision = FALSE;
	fake_rte.monitor.imuFault = FALSE;
	fake_rte.faultStored = FALSE;
	fake_rte.motorWriteResult = E_OK;
	for (i = 0u; i < 8u; i++) {
		fake_rte.faultActive[i] = FALSE;
		fake_rte.reported[i] = -1;
	}
}


Std_ReturnType Rte_Read_DriveCmd(Rte_DriveCmdType *cmd)
{
	if (fake_rte.hasCmd == FALSE) {
		return E_NOT_OK;
	}
	*cmd = fake_rte.cmd;
	return E_OK;
}


Std_ReturnType Rte_Read_DriveCmdAgeMs(uint32 *ageMs)
{
	if (fake_rte.hasCmd == FALSE) {
		return E_NOT_OK;
	}
	*ageMs = fake_rte.cmdAgeMs;
	return E_OK;
}


Std_ReturnType Rte_Read_StopRequest(Rte_StopRequestType *request)
{
	if (fake_rte.hasStop == FALSE) {
		return E_NOT_OK;
	}
	*request = fake_rte.stop;
	return E_OK;
}


Std_ReturnType Rte_Read_JetsonState(Rte_JetsonStateType *state)
{
	*state = RTE_JETSONSTATE_RUNNING;
	return E_OK;
}


Std_ReturnType Rte_Read_HeartbeatAgeMs(uint32 *ageMs)
{
	if (fake_rte.hasHb == FALSE) {
		return E_NOT_OK;
	}
	*ageMs = fake_rte.hbAgeMs;
	return E_OK;
}


Std_ReturnType Rte_Read_FrontDistanceMm(uint16 *distMm)
{
	if (fake_rte.hasDist == FALSE) {
		return E_NOT_OK;
	}
	*distMm = fake_rte.distMm;
	return E_OK;
}


Std_ReturnType Rte_Read_ImuData(Rte_ImuDataType *imu)
{
	if (fake_rte.hasImu == FALSE) {
		return E_NOT_OK;
	}
	*imu = fake_rte.imu;
	return E_OK;
}


Std_ReturnType Rte_Read_EstopStatus(Rte_EstopStatusType *status)
{
	*status = fake_rte.outEstop;
	return E_OK;
}


Std_ReturnType Rte_Read_SafetyState(Rte_SafetyStateType *state)
{
	if (fake_rte.hasSafety == FALSE) {
		return E_NOT_OK;
	}
	*state = fake_rte.safety;
	return E_OK;
}


Std_ReturnType Rte_Read_MonitorStatus(Rte_MonitorStatusType *status)
{
	if (fake_rte.hasMonitor == FALSE) {
		return E_NOT_OK;
	}
	*status = fake_rte.monitor;
	return E_OK;
}


Std_ReturnType Rte_Read_FaultActive(Rte_FaultIdType faultId, boolean *active)
{
	if (faultId >= 8u) {
		return E_NOT_OK;
	}
	*active = fake_rte.faultActive[faultId];
	return E_OK;
}


Std_ReturnType Rte_Read_FaultStored(boolean *stored)
{
	*stored = fake_rte.faultStored;
	return E_OK;
}


Std_ReturnType Rte_Write_EstopStatus(const Rte_EstopStatusType *status)
{
	fake_rte.outEstop = *status;
	return E_OK;
}


Std_ReturnType Rte_Write_MotorOutput(const Rte_MotorOutputType *output)
{
	fake_rte.outMotor = *output;
	return fake_rte.motorWriteResult;
}


Std_ReturnType Rte_Write_SafetyState(Rte_SafetyStateType state)
{
	fake_rte.outSafety = state;
	return E_OK;
}


Std_ReturnType Rte_Write_MonitorStatus(const Rte_MonitorStatusType *status)
{
	fake_rte.outMonitor = *status;
	return E_OK;
}


Std_ReturnType Rte_Write_EcuState(Rte_EcuStateType state)
{
	fake_rte.outEcu = state;
	return E_OK;
}


Std_ReturnType Rte_Write_SensorStatus(const Rte_SensorStatusType *status)
{
	fake_rte.outSensor = *status;
	return E_OK;
}


/* 고장 보고를 기록하고, 고장 중 상태도 함께 바꿈 (Dem처럼 동작) */
Std_ReturnType Rte_Call_ReportFault(Rte_FaultIdType faultId, boolean failed)
{
	if (faultId >= 8u) {
		return E_NOT_OK;
	}
	fake_rte.reported[faultId] = (failed == TRUE) ? 1 : 0;
	fake_rte.faultActive[faultId] = failed;
	if (failed == TRUE) {
		fake_rte.faultStored = TRUE;
	}
	return E_OK;
}


uint32 Rte_Call_GetTimeMs(void)
{
	return fake_rte.nowMs;
}

boolean Rte_Read_RecoveryPressed(void)
{
	return fake_rte.pressed;
}
