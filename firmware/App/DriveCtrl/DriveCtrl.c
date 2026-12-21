/* DriveCtrl — 주행 출력 제어 (App) */
#include "DriveCtrl.h"
#include "DriveCtrl_Cfg.h"

static sint16 drive_leftPct;	// 현재 적용 중인 왼쪽 출력 (%)
static sint16 drive_rightPct;	// 현재 적용 중인 오른쪽 출력 (%)


/* 바퀴 하나의 출력을 -후진 상한 ~ +출력 상한으로 자름
 * 뒤쪽 장애물 센서가 없으므로 뒤로 도는 바퀴(음수)는 후진 상한(30%)까지만 허용.
 * 잘린 값은 실제 적용 출력으로 MOTOR_STATUS에 그대로 보고됨 */
static sint16 drive_limit(sint16 value)
{
	if (value > DRIVECTRL_OUTPUT_MAX_PCT) {
		return DRIVECTRL_OUTPUT_MAX_PCT;
	}
	else if (value < -DRIVECTRL_REVERSE_MAX_PCT) {
		return -DRIVECTRL_REVERSE_MAX_PCT;
	}
	return value;
}


/* 현재값을 목표값 쪽으로 한 단계(5%)만 움직임 */
static sint16 drive_ramp(sint16 current, sint16 target)
{
	if (target > (current + DRIVECTRL_RAMP_STEP_PCT)) {
		return (sint16)(current + DRIVECTRL_RAMP_STEP_PCT);
	}
	else if (target < (current - DRIVECTRL_RAMP_STEP_PCT)) {
		return (sint16)(current - DRIVECTRL_RAMP_STEP_PCT);
	}
	return target;
}


/* 명령의 속도·조향을 좌우 목표 출력으로 변환 (보정 후 바퀴마다 상한 적용, 조향이 섞여도 뒤로 도는 바퀴는 후진 상한) */
static void drive_target_from_cmd(const Rte_DriveCmdType *cmd, sint16 *left, sint16 *right)
{
	sint16 steer = (sint16)(cmd->steeringPct / DRIVECTRL_STEER_DIV);

	*left = drive_limit((sint16)((((sint32)cmd->speedPct + steer) * DRIVECTRL_LEFT_GAIN_PCT) / 100));
	*right = drive_limit((sint16)((((sint32)cmd->speedPct - steer) * DRIVECTRL_RIGHT_GAIN_PCT) / 100));
}


/* 출력 0으로 시작 */
void DriveCtrl_Init(void)
{
	drive_leftPct = 0;
	drive_rightPct = 0;
}


/* 10ms 태스크 */
void DriveCtrl_Run10ms(void)
{
	Rte_SafetyStateType state = RTE_SAFETY_INIT;
	Rte_DriveCmdType cmd;
	Rte_MotorOutputType out;
	sint16 targetLeft = 0;
	sint16 targetRight = 0;

	(void)Rte_Read_SafetyState(&state);

	/* DRIVE면 명령을 램프로, READY면 0까지 램프로, 그 밖(INIT·ESTOP·FAULT)은 즉시 0 */
	if (state == RTE_SAFETY_DRIVE) {
		if (Rte_Read_DriveCmd(&cmd) == E_OK) {
			drive_target_from_cmd(&cmd, &targetLeft, &targetRight);
		}
		drive_leftPct = drive_ramp(drive_leftPct, targetLeft);
		drive_rightPct = drive_ramp(drive_rightPct, targetRight);
	}
	else if (state == RTE_SAFETY_READY) {
		drive_leftPct = drive_ramp(drive_leftPct, 0);
		drive_rightPct = drive_ramp(drive_rightPct, 0);
	}
	else {
		drive_leftPct = 0;
		drive_rightPct = 0;
	}

	out.leftPct = (sint8)drive_leftPct;
	out.rightPct = (sint8)drive_rightPct;
	(void)Rte_Call_ReportFault(RTE_FAULT_MOTOR_DRV, (Rte_Write_MotorOutput(&out) != E_OK) ? TRUE : FALSE);
}
