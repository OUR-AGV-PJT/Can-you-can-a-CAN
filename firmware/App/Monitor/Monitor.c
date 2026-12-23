/* Monitor — 센서·자세 감시 (App) */
#include "Monitor.h"
#include "Monitor_Cfg.h"

static boolean monitor_tilt;				// 기울어짐 확정
static uint32 monitor_tiltCandidateMs;		// 확정·해소 후보가 이어진 시간
static uint8 monitor_shockCount;			// 충격 기준을 연속으로 넘은 횟수
static uint32 monitor_collisionHoldMs;		// 충돌 상태 남은 유지 시간
static Rte_AttitudeType monitor_attitude;	// 최근 롤·피치 (SENSOR_STATUS용)


/* 절댓값 */
static sint16 monitor_abs(sint16 value)
{
	return (value < 0) ? (sint16)(-value) : value;
}


/* 기울어짐: 30도 초과가 0.5초 이어지면 확정, 25도 미만이 0.5초 이어지면 해소 */
static void monitor_update_tilt(const Rte_AttitudeType *att)
{
	sint16 maxAngle = monitor_abs(att->rollDeci);
	boolean candidate;

	if (monitor_abs(att->pitchDeci) > maxAngle) {
		maxAngle = monitor_abs(att->pitchDeci);
	}

	/* 지금 상태와 반대 방향의 조건이 이어지는 시간을 셈 */
	if (monitor_tilt == FALSE) {
		candidate = (maxAngle > MONITOR_TILT_ON_DECI) ? TRUE : FALSE;
	}
	else {
		candidate = (maxAngle < MONITOR_TILT_OFF_DECI) ? TRUE : FALSE;
	}
	if (candidate == TRUE) {
		monitor_tiltCandidateMs += MONITOR_PERIOD_MS;
		if (monitor_tiltCandidateMs >= MONITOR_TILT_CONFIRM_MS) {
			monitor_tilt = (monitor_tilt == TRUE) ? FALSE : TRUE;
			monitor_tiltCandidateMs = 0u;
		}
	}
	else {
		monitor_tiltCandidateMs = 0u;
	}
}


/* 충격: 가속도 크기가 1g에서 1.5g 넘게 벗어난 값이 2회(20ms) 이어지면 충돌, 이후 1초 동안 유지 */
static void monitor_update_collision(uint16 accelMilliG)
{
	sint32 diff = (sint32)accelMilliG - MONITOR_ONE_G_MILLI;

	if ((diff > MONITOR_SHOCK_MILLI_G) || (diff < -MONITOR_SHOCK_MILLI_G)) {
		if (monitor_shockCount < MONITOR_SHOCK_CONFIRM_COUNT) {
			monitor_shockCount++;
		}
	}
	else {
		monitor_shockCount = 0u;
	}

	if (monitor_shockCount >= MONITOR_SHOCK_CONFIRM_COUNT) {
		monitor_collisionHoldMs = MONITOR_COLLISION_HOLD_MS;
	}
	else if (monitor_collisionHoldMs >= MONITOR_PERIOD_MS) {
		monitor_collisionHoldMs -= MONITOR_PERIOD_MS;
	}
	else {
		monitor_collisionHoldMs = 0u;
	}
}


/* 판단 상태 초기화 */
void Monitor_Init(void)
{
	monitor_tilt = FALSE;
	monitor_tiltCandidateMs = 0u;
	monitor_shockCount = 0u;
	monitor_collisionHoldMs = 0u;
	monitor_attitude.rollDeci = 0;
	monitor_attitude.pitchDeci = 0;
}


/* 10ms 태스크 */
void Monitor_Run10ms(void)
{
	Rte_ImuDataType imu;
	Rte_MonitorStatusType status;
	Rte_SensorStatusType sensor;
	uint16 dist = 0u;

	/* IMU를 읽으면 기울기·충격 판단, 못 읽으면 고장 (이전 판단은 유지하지 않음) */
	status.imuFault = (Rte_Read_ImuData(&imu) != E_OK) ? TRUE : FALSE;
	if (status.imuFault == FALSE) {
		monitor_attitude = imu.attitude;
		monitor_update_tilt(&imu.attitude);
		monitor_update_collision(imu.accelMilliG);
	}
	else {
		monitor_tilt = FALSE;
		monitor_tiltCandidateMs = 0u;
		monitor_shockCount = 0u;
		monitor_collisionHoldMs = 0u;
	}
	status.tilt = monitor_tilt;
	status.collision = (monitor_collisionHoldMs > 0u) ? TRUE : FALSE;

	(void)Rte_Call_ReportFault(RTE_FAULT_IMU, status.imuFault);
	(void)Rte_Call_ReportFault(RTE_FAULT_TILT, status.tilt);
	(void)Rte_Call_ReportFault(RTE_FAULT_COLLISION, status.collision);
	(void)Rte_Write_MonitorStatus(&status);

	/* SENSOR_STATUS: 초음파가 고장이면 거리 0으로 보고 */
	if (Rte_Read_FrontDistanceMm(&dist) != E_OK) {
		dist = 0u;
	}
	sensor.frontDistanceMm = dist;
	sensor.attitude = monitor_attitude;
	(void)Rte_Write_SensorStatus(&sensor);
}
