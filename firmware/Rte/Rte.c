/* Rte — App과 BSW를 잇는 통로 (판단 없이 이름과 형식만 연결) */
#include "Rte.h"
#include "Com.h"
#include "Os.h"

static Rte_EstopStatusType rte_estopStatus;		// SafetyMgr가 쓴 최근 비상정지 상태
static boolean rte_estopWritten = FALSE;		// 비상정지 상태가 한 번이라도 쓰였는지


/* 최근 주행 명령 */
Std_ReturnType Rte_Read_DriveCmd(Rte_DriveCmdType *cmd)
{
	Com_DriveCmdType com;

	if ((cmd == NULL_PTR) || (Com_GetDriveCmd(&com) != E_OK)) {
		return E_NOT_OK;
	}
	cmd->speedPct = com.targetSpeedPct;
	cmd->steeringPct = com.steeringPct;
	cmd->mode = com.driveMode;
	return E_OK;
}


/* 정지 요청 여부와 사유 */
Std_ReturnType Rte_Read_StopRequest(Rte_StopRequestType *request)
{
	if (request == NULL_PTR) {
		return E_NOT_OK;
	}
	return Com_GetStopRequest(&request->active, &request->reason);
}


/* Jetson 상태 */
Std_ReturnType Rte_Read_JetsonState(Rte_JetsonStateType *state)
{
	return Com_GetJetsonState(state);
}


/* 마지막 하트비트 이후 경과 시간 (ms) */
Std_ReturnType Rte_Read_HeartbeatAgeMs(uint32 *ageMs)
{
	return Com_GetHeartbeatAgeMs(ageMs);
}


/* 전방 거리 (센서 BSW 구현 전이라 항상 측정 실패) */
Std_ReturnType Rte_Read_FrontDistanceMm(uint16 *distMm)
{
	COMPILER_UNUSED(distMm);
	return E_NOT_OK;
}


/* 롤·피치 (센서 BSW 구현 전이라 항상 측정 실패) */
Std_ReturnType Rte_Read_Attitude(Rte_AttitudeType *attitude)
{
	COMPILER_UNUSED(attitude);
	return E_NOT_OK;
}


/* SafetyMgr가 정한 비상정지 상태 */
Std_ReturnType Rte_Read_EstopStatus(Rte_EstopStatusType *status)
{
	if ((status == NULL_PTR) || (rte_estopWritten == FALSE)) {
		return E_NOT_OK;
	}
	*status = rte_estopStatus;
	return E_OK;
}


/* 비상정지 상태: DriveCtrl이 읽도록 보관하고 CAN으로 송신 */
Std_ReturnType Rte_Write_EstopStatus(const Rte_EstopStatusType *status)
{
	if (status == NULL_PTR) {
		return E_NOT_OK;
	}
	rte_estopStatus = *status;
	rte_estopWritten = TRUE;
	Com_SetEstopStatus(status->active, status->cause);
	return E_OK;
}


/* 모터 출력: CAN으로 송신 (모터 드라이버 연결은 #48) */
Std_ReturnType Rte_Write_MotorOutput(const Rte_MotorOutputType *output)
{
	if (output == NULL_PTR) {
		return E_NOT_OK;
	}
	Com_SetMotorStatus(output->leftPct, output->rightPct);
	return E_OK;
}


/* ECU 상태 */
Std_ReturnType Rte_Write_EcuState(Rte_EcuStateType state)
{
	Com_SetEcuState(state);
	return E_OK;
}


/* 센서 상태 */
Std_ReturnType Rte_Write_SensorStatus(const Rte_SensorStatusType *status)
{
	if (status == NULL_PTR) {
		return E_NOT_OK;
	}
	Com_SetSensorStatus(status->frontDistanceMm, status->attitude.rollDeci, status->attitude.pitchDeci);
	return E_OK;
}


/* 고장 보고 (Dem 구현 전이라 항상 실패) */
Std_ReturnType Rte_Call_ReportFault(Rte_FaultIdType faultId, boolean failed)
{
	COMPILER_UNUSED(faultId);
	COMPILER_UNUSED(failed);
	return E_NOT_OK;
}


/* 부팅 후 경과 시간 (ms) */
uint32 Rte_Call_GetTimeMs(void)
{
	return Os_GetTimeMs();
}
