/* SafetyMgr — 안전 상태 관리 (App) */
#include "SafetyMgr.h"
#include "SafetyMgr_Cfg.h"

/* 한 주기에 읽은 입력 */
typedef struct {
	boolean	hbOk;				// 하트비트 정상 (받은 적 있고 200ms 미만)
	boolean	cmdDrive;			// 유효한 주행 명령이 STOP이 아님
	boolean	cmdStop;			// 유효한 주행 명령이 STOP (해제 명령)
	boolean	stopRequest;		// Jetson 정지 요청 중
	boolean	ultraFault;			// 초음파 고장
	boolean	sensorFault;		// 센서·모터 드라이버 고장 (Dem 기준)
	boolean	tilt;				// 기울어짐
	boolean	collision;			// 충돌
} safety_InputType;

static Rte_SafetyStateType safety_state;	// 현재 안전 상태
static Rte_EstopCauseType safety_cause;		// ESTOP·FAULT 원인 (ESTOP_STATUS로 보고)
static uint32 safety_initElapsedMs;			// INIT에 머문 시간
static uint32 safety_clearMs;				// 장애물 해소 거리가 이어진 시간
static boolean safety_obstacle;				// 장애물 근접 (히스테리시스 적용)
static boolean safety_hbEverOk;				// 하트비트를 한 번이라도 정상으로 받았는지


/* 하트비트 상태 판단, 정상이던 하트비트가 끊기면 고장으로 보고 */
static boolean safety_check_heartbeat(void)
{
	uint32 age;
	boolean ok = FALSE;

	if ((Rte_Read_HeartbeatAgeMs(&age) == E_OK) && (age < SAFETYMGR_HB_TIMEOUT_MS)) {
		ok = TRUE;
	}

	/* 부팅 직후 아직 Jetson이 안 켜진 것은 고장이 아님, 받다가 끊겼을 때만 기록 */
	if (ok == TRUE) {
		safety_hbEverOk = TRUE;
		(void)Rte_Call_ReportFault(RTE_FAULT_HB_TIMEOUT, FALSE);
	}
	else if (safety_hbEverOk == TRUE) {
		(void)Rte_Call_ReportFault(RTE_FAULT_HB_TIMEOUT, TRUE);
	}
	else {
		/* 아직 받은 적 없음: 보고하지 않음 */
	}
	return ok;
}


/* 초음파 거리로 장애물 판단 (5cm 미만 근접, 7cm 이상이 200ms 이어지면 해소), 고장 여부 반환 */
static boolean safety_check_obstacle(void)
{
	uint16 dist;

	if (Rte_Read_FrontDistanceMm(&dist) != E_OK) {
		return TRUE;
	}
	if (dist < SAFETYMGR_STOP_DIST_MM) {
		safety_obstacle = TRUE;
		safety_clearMs = 0u;
	}
	else if (dist < SAFETYMGR_CLEAR_DIST_MM) {
		/* 5~7cm 사이는 이전 판단 유지 */
		safety_clearMs = 0u;
	}
	else if (safety_obstacle == TRUE) {
		safety_clearMs += SAFETYMGR_PERIOD_MS;
		if (safety_clearMs >= SAFETYMGR_CLEAR_TIME_MS) {
			safety_obstacle = FALSE;
		}
	}
	else {
		/* 장애물 없음 */
	}
	return FALSE;
}


/* 주행 명령 판단: 200ms 안에 받은 명령만 유효 */
static void safety_check_command(safety_InputType *in)
{
	Rte_DriveCmdType cmd;
	uint32 age;

	in->cmdDrive = FALSE;
	in->cmdStop = FALSE;
	if ((Rte_Read_DriveCmd(&cmd) != E_OK) || (Rte_Read_DriveCmdAgeMs(&age) != E_OK)
			|| (age >= SAFETYMGR_CMD_TIMEOUT_MS)) {
		return;
	}
	if (cmd.mode == RTE_DRIVEMODE_STOP) {
		in->cmdStop = TRUE;
	}
	else {
		in->cmdDrive = TRUE;
	}
}


/* 고장 이벤트가 지금 고장 중인지 */
static boolean safety_fault_active(Rte_FaultIdType id)
{
	boolean active = FALSE;

	(void)Rte_Read_FaultActive(id, &active);
	return active;
}


/* 이번 주기 입력을 모두 읽음 */
static void safety_read_inputs(safety_InputType *in)
{
	Rte_StopRequestType stop;
	Rte_MonitorStatusType mon;

	in->hbOk = safety_check_heartbeat();
	in->ultraFault = safety_check_obstacle();
	safety_check_command(in);

	in->stopRequest = FALSE;
	if ((Rte_Read_StopRequest(&stop) == E_OK) && (stop.active == TRUE)) {
		in->stopRequest = TRUE;
	}

	in->tilt = FALSE;
	in->collision = FALSE;
	if (Rte_Read_MonitorStatus(&mon) == E_OK) {
		in->tilt = mon.tilt;
		in->collision = mon.collision;
	}

	/* INIT 동안에는 센서가 첫 값을 내기 전이므로 초음파 고장을 보고하지 않음 */
	if (safety_state != RTE_SAFETY_INIT) {
		(void)Rte_Call_ReportFault(RTE_FAULT_ULTRASONIC, in->ultraFault);
	}
	in->sensorFault = (safety_fault_active(RTE_FAULT_ULTRASONIC) == TRUE)
		|| (safety_fault_active(RTE_FAULT_IMU) == TRUE)
		|| (safety_fault_active(RTE_FAULT_MOTOR_DRV) == TRUE);
}


/* 지금 비상정지 원인이 있으면 그 원인, 없으면 NONE (우선순위: 장애물 > 하트비트 > 정지 요청) */
static Rte_EstopCauseType safety_estop_cause(const safety_InputType *in)
{
	if (safety_obstacle == TRUE) {
		return RTE_ESTOP_OBSTACLE;
	}
	else if (in->hbOk == FALSE) {
		return RTE_ESTOP_HEARTBEAT_TIMEOUT;
	}
	else if (in->stopRequest == TRUE) {
		return RTE_ESTOP_STOP_REQUEST;
	}
	return RTE_ESTOP_NONE;
}


/* FAULT 진입 판단: 센서 고장이면 NONE 원인, 주행 중 기울어짐·충돌이면 해당 원인 */
static boolean safety_enter_fault(const safety_InputType *in, boolean allowTiltCollision)
{
	if (in->sensorFault == TRUE) {
		safety_state = RTE_SAFETY_FAULT;
		safety_cause = RTE_ESTOP_NONE;
		return TRUE;
	}
	if ((allowTiltCollision == TRUE) && ((in->tilt == TRUE) || (in->collision == TRUE))) {
		safety_state = RTE_SAFETY_FAULT;
		safety_cause = (in->collision == TRUE) ? RTE_ESTOP_COLLISION : RTE_ESTOP_TILT;
		return TRUE;
	}
	return FALSE;
}


/* INIT: 대기 시간이 지나면 고장 여부에 따라 READY 또는 FAULT */
static void safety_step_init(const safety_InputType *in)
{
	safety_initElapsedMs += SAFETYMGR_PERIOD_MS;
	if (safety_initElapsedMs < SAFETYMGR_INIT_TIME_MS) {
		return;
	}
	if (safety_enter_fault(in, FALSE) == FALSE) {
		safety_state = RTE_SAFETY_READY;
	}
}


/* READY: 주행 명령 + 하트비트 정상 + 비상정지 원인 없음이면 DRIVE */
static void safety_step_ready(const safety_InputType *in)
{
	if (safety_enter_fault(in, FALSE) == TRUE) {
		return;
	}
	if ((in->cmdDrive == TRUE) && (safety_estop_cause(in) == RTE_ESTOP_NONE)) {
		safety_state = RTE_SAFETY_DRIVE;
	}
}


/* DRIVE: 고장·기울어짐이면 FAULT, 비상정지 원인이면 ESTOP, STOP 명령·명령 끊김이면 READY */
static void safety_step_drive(const safety_InputType *in)
{
	Rte_EstopCauseType cause;

	if (safety_enter_fault(in, TRUE) == TRUE) {
		return;
	}
	cause = safety_estop_cause(in);
	if (cause != RTE_ESTOP_NONE) {
		safety_state = RTE_SAFETY_ESTOP;
		safety_cause = cause;
	}
	else if (in->cmdDrive == FALSE) {
		safety_state = RTE_SAFETY_READY;
	}
	else {
		/* 주행 유지 */
	}
}


/* ESTOP: 원인이 모두 해소되고 STOP 명령(해제)이 와야 READY */
static void safety_step_estop(const safety_InputType *in)
{
	if (safety_enter_fault(in, FALSE) == TRUE) {
		return;
	}
	if ((safety_estop_cause(in) == RTE_ESTOP_NONE) && (in->cmdStop == TRUE)) {
		safety_state = RTE_SAFETY_READY;
		safety_cause = RTE_ESTOP_NONE;
	}
}


/* FAULT: 고장코드가 지워지고 고장·기울어짐이 모두 해소되어야 READY */
static void safety_step_fault(const safety_InputType *in)
{
	boolean stored = TRUE;

	(void)Rte_Read_FaultStored(&stored);
	if ((stored == FALSE) && (in->sensorFault == FALSE) && (in->tilt == FALSE) && (in->collision == FALSE)) {
		safety_state = RTE_SAFETY_READY;
		safety_cause = RTE_ESTOP_NONE;
	}
}


/* 안전 상태를 DBC EcuState로 변환 (READY·DRIVE는 NORMAL, DBC.md 8절 합의 전 임시 대응) */
static Rte_EcuStateType safety_to_ecu_state(Rte_SafetyStateType state)
{
	switch (state) {
	case RTE_SAFETY_INIT:
		return RTE_ECUSTATE_INIT;
	case RTE_SAFETY_READY:
	case RTE_SAFETY_DRIVE:
		return RTE_ECUSTATE_NORMAL;
	case RTE_SAFETY_ESTOP:
		return RTE_ECUSTATE_SAFE_STOP;
	default:
		return RTE_ECUSTATE_FAULT;
	}
}


/* 상태 출력: 안전 상태, 비상정지 상태(ESTOP 또는 기울어짐·충돌 FAULT일 때 활성), ECU 상태 */
static void safety_write_outputs(void)
{
	Rte_EstopStatusType estop;

	estop.active = ((safety_state == RTE_SAFETY_ESTOP)
		|| ((safety_state == RTE_SAFETY_FAULT) && (safety_cause != RTE_ESTOP_NONE))) ? TRUE : FALSE;
	estop.cause = (estop.active == TRUE) ? safety_cause : RTE_ESTOP_NONE;

	(void)Rte_Write_SafetyState(safety_state);
	(void)Rte_Write_EstopStatus(&estop);
	(void)Rte_Write_EcuState(safety_to_ecu_state(safety_state));
}


/* INIT 상태로 시작 */
void SafetyMgr_Init(void)
{
	safety_state = RTE_SAFETY_INIT;
	safety_cause = RTE_ESTOP_NONE;
	safety_initElapsedMs = 0u;
	safety_obstacle = FALSE;
	safety_clearMs = 0u;
	safety_hbEverOk = FALSE;
	safety_write_outputs();
}


/* 10ms 태스크 */
void SafetyMgr_Run10ms(void)
{
	safety_InputType in;

	safety_read_inputs(&in);

	switch (safety_state) {
	case RTE_SAFETY_INIT:
		safety_step_init(&in);
		break;
	case RTE_SAFETY_READY:
		safety_step_ready(&in);
		break;
	case RTE_SAFETY_DRIVE:
		safety_step_drive(&in);
		break;
	case RTE_SAFETY_ESTOP:
		safety_step_estop(&in);
		break;
	case RTE_SAFETY_FAULT:
		safety_step_fault(&in);
		break;
	default:
		/* 알 수 없는 상태는 안전한 쪽으로 */
		safety_state = RTE_SAFETY_FAULT;
		safety_cause = RTE_ESTOP_NONE;
		break;
	}
	safety_write_outputs();
}
