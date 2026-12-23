/* Rte — App과 BSW를 잇는 통로 (판단 없이 이름과 형식만 연결) */
#include "Rte.h"
#include "Com.h"
#include "Dem.h"
#include "IoHwAb.h"
#include "Os.h"
#include "Monitor.h"
#include "SafetyMgr.h"
#include "DriveCtrl.h"

// rte_faultToDem[f] : Rte 고장 번호 f에 해당하는 Dem 이벤트
static const Dem_EventIdType rte_faultToDem[] = {
	DEM_EVENT_HB_TIMEOUT,		// RTE_FAULT_HB_TIMEOUT
	DEM_EVENT_ULTRASONIC_FAULT,	// RTE_FAULT_ULTRASONIC
	DEM_EVENT_IMU_FAULT,		// RTE_FAULT_IMU
	DEM_EVENT_MOTOR_DRV_FAULT,	// RTE_FAULT_MOTOR_DRV
	DEM_EVENT_TILT,				// RTE_FAULT_TILT
	DEM_EVENT_COLLISION,		// RTE_FAULT_COLLISION
};

#define RTE_FAULT_COUNT		(sizeof(rte_faultToDem) / sizeof(rte_faultToDem[0]))

/* App 모듈끼리 주고받는 값 (쓰기 전에는 읽기 실패) */
static Rte_EstopStatusType rte_estopStatus;			// SafetyMgr → 최근 비상정지 상태
static boolean rte_estopWritten = FALSE;
static Rte_SafetyStateType rte_safetyState;			// SafetyMgr → DriveCtrl 안전 상태
static boolean rte_safetyWritten = FALSE;
static Rte_MonitorStatusType rte_monitorStatus;		// Monitor → SafetyMgr 판단 결과
static boolean rte_monitorWritten = FALSE;


/* ---------- Jetson → STM32 ---------- */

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


/* 마지막 주행 명령 이후 경과 시간 */
Std_ReturnType Rte_Read_DriveCmdAgeMs(uint32 *ageMs)
{
	return Com_GetDriveCmdAgeMs(ageMs);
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


/* 마지막 하트비트 이후 경과 시간 */
Std_ReturnType Rte_Read_HeartbeatAgeMs(uint32 *ageMs)
{
	return Com_GetHeartbeatAgeMs(ageMs);
}


/* ---------- 센서 ---------- */

/* 전방 거리 */
Std_ReturnType Rte_Read_FrontDistanceMm(uint16 *distMm)
{
	return IoHwAb_GetFrontDistanceMm(distMm);
}


/* 롤·피치·가속도 크기 */
Std_ReturnType Rte_Read_ImuData(Rte_ImuDataType *imu)
{
	IoHwAb_ImuDataType data;

	if ((imu == NULL_PTR) || (IoHwAb_GetImuData(&data) != E_OK)) {
		return E_NOT_OK;
	}
	imu->attitude.rollDeci = data.rollDeci;
	imu->attitude.pitchDeci = data.pitchDeci;
	imu->accelMilliG = data.accelMilliG;
	return E_OK;
}


/* ---------- App 모듈끼리 ---------- */

/* 비상정지 상태 */
Std_ReturnType Rte_Read_EstopStatus(Rte_EstopStatusType *status)
{
	if ((status == NULL_PTR) || (rte_estopWritten == FALSE)) {
		return E_NOT_OK;
	}
	*status = rte_estopStatus;
	return E_OK;
}


/* 안전 상태 */
Std_ReturnType Rte_Read_SafetyState(Rte_SafetyStateType *state)
{
	if ((state == NULL_PTR) || (rte_safetyWritten == FALSE)) {
		return E_NOT_OK;
	}
	*state = rte_safetyState;
	return E_OK;
}


/* Monitor 판단 결과 */
Std_ReturnType Rte_Read_MonitorStatus(Rte_MonitorStatusType *status)
{
	if ((status == NULL_PTR) || (rte_monitorWritten == FALSE)) {
		return E_NOT_OK;
	}
	*status = rte_monitorStatus;
	return E_OK;
}


/* ---------- 고장 상태 ---------- */

/* 고장 이벤트가 지금 고장 중인지 */
Std_ReturnType Rte_Read_FaultActive(Rte_FaultIdType faultId, boolean *active)
{
	if ((active == NULL_PTR) || (faultId >= RTE_FAULT_COUNT)) {
		return E_NOT_OK;
	}
	*active = Dem_IsEventFailed(rte_faultToDem[faultId]);
	return E_OK;
}


/* 삭제되지 않은 고장코드가 있는지 */
Std_ReturnType Rte_Read_FaultStored(boolean *stored)
{
	if (stored == NULL_PTR) {
		return E_NOT_OK;
	}
	*stored = Dem_HasStoredDtc();
	return E_OK;
}


/* ---------- 쓰기 ---------- */

/* 비상정지 상태: 보관하고 CAN으로 송신 */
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


/* 모터 출력: 모터 드라이버에 쓰고, CAN에는 실제 적용한 값을 보고 */
Std_ReturnType Rte_Write_MotorOutput(const Rte_MotorOutputType *output)
{
	Std_ReturnType ret;

	if (output == NULL_PTR) {
		return E_NOT_OK;
	}
	ret = IoHwAb_SetMotorOutput(output->leftPct, output->rightPct);
	Com_SetMotorStatus(output->leftPct, output->rightPct);
	return ret;
}


/* 안전 상태 */
Std_ReturnType Rte_Write_SafetyState(Rte_SafetyStateType state)
{
	rte_safetyState = state;
	rte_safetyWritten = TRUE;
	return E_OK;
}


/* Monitor 판단 결과 */
Std_ReturnType Rte_Write_MonitorStatus(const Rte_MonitorStatusType *status)
{
	if (status == NULL_PTR) {
		return E_NOT_OK;
	}
	rte_monitorStatus = *status;
	rte_monitorWritten = TRUE;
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


/* ---------- App 실행 ---------- */

/* App 초기화 */
void Rte_Start(void)
{
	Monitor_Init();
	SafetyMgr_Init();
	DriveCtrl_Init();
}


/* App 10ms 실행: 순서가 바뀌면 한 주기 늦은 값으로 판단하므로 유지 */
void Rte_Run10ms(void)
{
	Monitor_Run10ms();			// 기울기·충격 판단, SENSOR_STATUS 값
	SafetyMgr_Run10ms();		// 안전 상태 전이, ESTOP·ECU 상태
	DriveCtrl_Run10ms();		// 모터 출력 (램프·즉시 정지)
}


/* ---------- 서비스 ---------- */

/* 고장 발생·해소 보고 → Dem */
Std_ReturnType Rte_Call_ReportFault(Rte_FaultIdType faultId, boolean failed)
{
	if (faultId >= RTE_FAULT_COUNT) {
		return E_NOT_OK;
	}
	return Dem_ReportEventStatus(rte_faultToDem[faultId],
		(failed == TRUE) ? DEM_EVENT_STATUS_FAILED : DEM_EVENT_STATUS_PASSED);
}


/* 부팅 후 경과 시간 (ms) */
uint32 Rte_Call_GetTimeMs(void)
{
	return Os_GetTimeMs();
}

boolean Rte_Read_RecoveryPressed(void)
{
	return IoHwAb_RecoveryPressed();
}
