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


/* 앞 물체가 가까우면 전진 출력을 줄임 (10cm에서 그대로, 5cm로 갈수록 빠른 쪽 바퀴가 30%까지)
 * 좌우를 같은 비율로 줄여 도는 정도를 유지. 후진과 제자리 회전(한쪽이라도 뒤로 도는 경우)은 줄이지 않음 */
static void drive_slow_near_obstacle(sint16 *left, sint16 *right)
{
	uint16 dist;
	sint32 fast = (*left > *right) ? *left : *right;
	sint32 limit;

	if ((*left < 0) || (*right < 0) || (fast <= DRIVECTRL_SLOW_MIN_PCT)) {
		return;
	}

	/* 거리를 모르면 가장 느리게 (초음파 고장 정지는 SafetyMgr가 처리) */
	if ((Rte_Read_FrontDistanceMm(&dist) != E_OK) || (dist < DRIVECTRL_SLOW_END_MM)) {
		dist = DRIVECTRL_SLOW_END_MM;
	}
	if (dist >= DRIVECTRL_SLOW_START_MM) {
		return;
	}
	limit = DRIVECTRL_SLOW_MIN_PCT + (((fast - DRIVECTRL_SLOW_MIN_PCT) * (sint32)(dist - DRIVECTRL_SLOW_END_MM))
		/ (sint32)(DRIVECTRL_SLOW_START_MM - DRIVECTRL_SLOW_END_MM));
	*left = (sint16)((*left * limit) / fast);
	*right = (sint16)((*right * limit) / fast);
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
			drive_slow_near_obstacle(&targetLeft, &targetRight);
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
