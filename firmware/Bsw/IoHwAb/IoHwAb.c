/* IoHwAb — 장치 추상화 (BSW) */
#include <math.h>
#include "IoHwAb.h"
#include "IoHwAb_Cfg.h"
#include "Pca9685.h"
#include "Mpu6050.h"
#include "Mcal_Icu.h"

#define IOHWAB_PERCENT_MAX		(100)
#define IOHWAB_RAD_TO_DECI_DEG	(572.957795f)	// 180 / pi x 10
#define IOHWAB_HALF_TURN_DECI	(1800)			// 180도 (0.1 deg)
#define IOHWAB_FULL_TURN_DECI	(3600)			// 360도 (0.1 deg)

/* 모터 한 개의 채널 배치 */
typedef struct {
	uint8	pwmCh;		// 속도 PWM 채널
	uint8	inFwdCh;	// 전진 방향 채널
	uint8	inRevCh;	// 후진 방향 채널
	uint8	aCh;		// 전진 PWM 채널
	uint8	bCh;		// 후진 PWM 채널
	boolean	invert;
} iohwab_MotorCfgType;

// iohwab_motorCfg[i] : 0 왼쪽, 1 오른쪽 모터의 채널
static const iohwab_MotorCfgType iohwab_motorCfg[2] = {
	{ IOHWAB_LEFT_PWM_CH,  IOHWAB_LEFT_IN_FWD_CH,  IOHWAB_LEFT_IN_REV_CH,
		IOHWAB_LEFT_A_CH,  IOHWAB_LEFT_B_CH,  (IOHWAB_LEFT_INVERT != 0u) },
	{ IOHWAB_RIGHT_PWM_CH, IOHWAB_RIGHT_IN_FWD_CH, IOHWAB_RIGHT_IN_REV_CH,
		IOHWAB_RIGHT_A_CH, IOHWAB_RIGHT_B_CH, (IOHWAB_RIGHT_INVERT != 0u) },
};

// iohwab_appliedPct[i] : i번 모터에 마지막으로 적용된 출력 (%)
static sint8 iohwab_appliedPct[2];

static boolean iohwab_motorValid;		// 적용값이 실제 칩 상태와 같은지 (오류 뒤 FALSE → 다시 씀)
static uint8 iohwab_motorFailCount;		// 모터 쓰기 연속 실패 횟수 (0이 아니면 다음에 칩 설정부터 다시)
static uint8 iohwab_refreshCount;		// 같은 값 재전송까지 남은 횟수
static uint8 iohwab_ultraCycle;			// 초음파 측정 간격 계산
static uint8 iohwab_ultraFailCount;		// 초음파 연속 고장 횟수
static uint16 iohwab_distanceMm;		// 최근 정상 거리
static boolean iohwab_imuReady;			// IMU 초기화 성공 여부
static uint8 iohwab_imuFailCount;		// IMU 연속 실패 횟수
static IoHwAb_ImuDataType iohwab_imu;	// 최근 IMU 값
static boolean iohwab_imuValid;			// IMU 값을 한 번이라도 읽었는지


/* 회전 방향이 같은지 (둘 다 전진, 둘 다 후진, 둘 다 정지) */
static boolean iohwab_is_same_dir(sint8 a, sint8 b)
{
	return (((a > 0) == (b > 0)) && ((a < 0) == (b < 0))) ? TRUE : FALSE;
}


/*
 * 모터 한 개를 출력 %로 설정 (Jetson motor.py와 같은 채널 조합, 0%면 5개 모두 끔)
 * writeAll이 FALSE면 방향이 그대로라는 뜻이므로 듀티 채널 2개만 써서 I2C 시간을 줄임
 */
static Std_ReturnType iohwab_drive_motor(const iohwab_MotorCfgType *cfg, sint8 pct, boolean writeAll)
{
	sint16 value = (cfg->invert == TRUE) ? (sint16)(-pct) : (sint16)pct;
	uint16 duty = (uint16)(((uint32)((value > 0) ? value : -value) * PCA9685_PWM_MAX) / IOHWAB_PERCENT_MAX);
	uint8 onCh = (value > 0) ? cfg->aCh : cfg->bCh;				// 듀티를 넣을 채널
	uint8 offCh = (value > 0) ? cfg->bCh : cfg->aCh;			// 0으로 둘 채널
	uint8 inOnCh = (value > 0) ? cfg->inFwdCh : cfg->inRevCh;	// 켤 방향 채널
	uint8 inOffCh = (value > 0) ? cfg->inRevCh : cfg->inFwdCh;	// 끌 방향 채널
	Std_ReturnType ret = E_OK;

	/* 끌 쪽을 먼저 0으로 써서 양쪽 방향이 동시에 켜지는 순간을 없앰 */
	if (writeAll == TRUE) {
		ret |= Pca9685_SetDuty(IOHWAB_PCA9685_ADDR, inOffCh, 0u);
		ret |= Pca9685_SetDuty(IOHWAB_PCA9685_ADDR, offCh, 0u);

		/* 못 껐으면 반대쪽을 켜지 않고 다음 주기에 다시 시도, 정지는 나머지 채널도 계속 끔 */
		if ((ret != E_OK) && (duty != 0u)) {
			return E_NOT_OK;
		}
	}
	ret |= Pca9685_SetDuty(IOHWAB_PCA9685_ADDR, cfg->pwmCh, duty);
	ret |= Pca9685_SetDuty(IOHWAB_PCA9685_ADDR, onCh, duty);
	if (writeAll == TRUE) {
		ret |= Pca9685_SetDuty(IOHWAB_PCA9685_ADDR, inOnCh, (duty != 0u) ? PCA9685_PWM_MAX : 0u);
	}
	return (ret == E_OK) ? E_OK : E_NOT_OK;
}


/* -100 ~ 100 %로 자름 */
static sint8 iohwab_clamp(sint8 pct)
{
	if (pct > IOHWAB_PERCENT_MAX) {
		return (sint8)IOHWAB_PERCENT_MAX;
	}
	else if (pct < -IOHWAB_PERCENT_MAX) {
		return (sint8)(-IOHWAB_PERCENT_MAX);
	}
	return pct;
}


/* 초음파: 60ms마다 직전 결과를 정리하고 새 측정 시작 */
static void iohwab_ultrasonic_step(void)
{
	uint16 mm;
	Icu_ResultType result;

	iohwab_ultraCycle++;
	if (iohwab_ultraCycle < IOHWAB_ULTRASONIC_PERIOD_CYCLES) {
		return;
	}
	iohwab_ultraCycle = 0u;

	Icu_StartMeasurement();
	result = Icu_GetDistanceMm(&mm);

	/* Echo 자체가 없으면 연속 횟수로 고장 확정, 측정되면 횟수 초기화 */
	if (result == ICU_RESULT_FAULT) {
		if (iohwab_ultraFailCount < IOHWAB_FAULT_CONFIRM_COUNT) {
			iohwab_ultraFailCount++;
		}
	}
	else {
		iohwab_ultraFailCount = 0u;

		/* 물체가 너무 가까우면 반사파를 못 받아 "멀다"로 나올 수 있으므로, 가까웠던 거리는 다시 측정될 때까지 유지 */
		if ((result == ICU_RESULT_OK) || (iohwab_distanceMm >= IOHWAB_ULTRASONIC_NEAR_MM)) {
			iohwab_distanceMm = mm;
		}
	}
}


/* 센서 각도에서 장착 각도를 빼고 -180 ~ 180도로 맞춤 (0.1 deg, 결과는 항상 sint16 범위 안) */
static sint16 iohwab_remove_mount(sint32 sensorDeci, sint32 mountDeci)
{
	sint32 deci = sensorDeci - mountDeci;

	if (deci > IOHWAB_HALF_TURN_DECI) {
		deci -= IOHWAB_FULL_TURN_DECI;
	}
	else if (deci < -IOHWAB_HALF_TURN_DECI) {
		deci += IOHWAB_FULL_TURN_DECI;
	}
	return (sint16)deci;
}


/* IMU: 가속도를 읽어 차체 롤·피치(장착 각도 보정)와 크기 계산 */
static void iohwab_imu_step(void)
{
	sint16 x;
	sint16 y;
	sint16 z;
	float32 fx;
	float32 fy;
	float32 fz;

	/* 초기화에 실패했으면 다시 시도 (전원이 늦게 들어온 경우) */
	if (iohwab_imuReady == FALSE) {
		iohwab_imuReady = (Mpu6050_Init(IOHWAB_MPU6050_ADDR) == E_OK) ? TRUE : FALSE;
	}
	if ((iohwab_imuReady == FALSE) || (Mpu6050_ReadAccelMilliG(IOHWAB_MPU6050_ADDR, &x, &y, &z) != E_OK)) {
		if (iohwab_imuFailCount < IOHWAB_FAULT_CONFIRM_COUNT) {
			iohwab_imuFailCount++;
		}
		iohwab_imuReady = FALSE;
		return;
	}
	iohwab_imuFailCount = 0u;

	fx = (float32)x;
	fy = (float32)y;
	fz = (float32)z;
	iohwab_imu.rollDeci = iohwab_remove_mount(
		(sint32)(atan2f(fy, fz) * IOHWAB_RAD_TO_DECI_DEG), IOHWAB_IMU_MOUNT_ROLL_DECI);
	iohwab_imu.pitchDeci = iohwab_remove_mount(
		(sint32)(atan2f(-fx, sqrtf((fy * fy) + (fz * fz))) * IOHWAB_RAD_TO_DECI_DEG), IOHWAB_IMU_MOUNT_PITCH_DECI);
	iohwab_imu.accelMilliG = (uint16)sqrtf((fx * fx) + (fy * fy) + (fz * fz));
	iohwab_imuValid = TRUE;
}


/* 가장 먼저 모터 정지, 초음파 측정 시작, IMU 초기화 */
void IoHwAb_Init(void)
{
	/* README F5: 시작하면 가장 먼저 PCA9685에 정지 명령 */
	iohwab_appliedPct[0] = 0;
	iohwab_appliedPct[1] = 0;
	iohwab_motorValid = FALSE;
	iohwab_motorFailCount = 0u;
	if (Pca9685_Init(IOHWAB_PCA9685_ADDR, IOHWAB_PCA9685_PRESCALE) == E_OK) {
		(void)IoHwAb_SetMotorOutput(0, 0);
	}
	else {
		iohwab_motorFailCount = 1u;		// 첫 출력 때 칩 설정부터 다시
	}
	iohwab_refreshCount = IOHWAB_MOTOR_REFRESH_CYCLES;

	Icu_Init();
	iohwab_ultraCycle = IOHWAB_ULTRASONIC_PERIOD_CYCLES - 1u;	// 첫 10ms 호출에 바로 측정 시작
	iohwab_ultraFailCount = 0u;
	iohwab_distanceMm = ICU_DISTANCE_MAX_MM;	// 첫 측정 전 (SafetyMgr INIT 시간 동안에는 판단에 쓰지 않음)

	iohwab_imuReady = (Mpu6050_Init(IOHWAB_MPU6050_ADDR) == E_OK) ? TRUE : FALSE;
	iohwab_imuFailCount = 0u;
	iohwab_imuValid = FALSE;
}


/* 10ms 태스크 */
void IoHwAb_MainFunction(void)
{
	iohwab_ultrasonic_step();
	iohwab_imu_step();
}


/* 쓰기 실패 뒤 복구: 모두 끄고, 전원이 끊겼다 돌아온 칩일 수 있어 설정도 다시 함 */
static Std_ReturnType iohwab_motor_recover(void)
{
	/* 응답이 없으면 한 번만 써 보고 끝내서 10ms 태스크가 밀리지 않게 함 */
	if (Pca9685_AllOff(IOHWAB_PCA9685_ADDR) != E_OK) {
		return E_NOT_OK;
	}
	return Pca9685_Init(IOHWAB_PCA9685_ADDR, IOHWAB_PCA9685_PRESCALE);
}


/* 좌우 모터 출력, 값이 바뀌었거나 재전송 시점이면 I2C로 씀 (3회 연속 실패면 E_NOT_OK) */
Std_ReturnType IoHwAb_SetMotorOutput(sint8 leftPct, sint8 rightPct)
{
	// pct[i] : 0 왼쪽, 1 오른쪽 요청 출력
	sint8 pct[2] = { iohwab_clamp(leftPct), iohwab_clamp(rightPct) };
	Std_ReturnType ret = E_OK;
	boolean recovered = TRUE;		// 이번에 채널을 써도 되는지
	boolean writeAll;
	uint8 i;

	if (iohwab_refreshCount > 0u) {
		iohwab_refreshCount--;
	}

	/* 칩 상태를 모르거나 1초가 지나면 같은 값이라도 다시 씀 */
	if ((iohwab_motorValid == FALSE) || (iohwab_refreshCount == 0u)) {
		iohwab_motorValid = FALSE;
		iohwab_refreshCount = IOHWAB_MOTOR_REFRESH_CYCLES;
	}
	if (iohwab_motorFailCount > 0u) {
		ret = iohwab_motor_recover();
		recovered = (ret == E_OK) ? TRUE : FALSE;
	}
	for (i = 0u; (i < 2u) && (recovered == TRUE); i++) {
		if ((iohwab_motorValid == FALSE) || (pct[i] != iohwab_appliedPct[i])) {
			/* 방향 채널은 방향이 바뀌거나 전체를 다시 쓸 때만 씀 */
			writeAll = ((iohwab_motorValid == FALSE)
				|| (iohwab_is_same_dir(pct[i], iohwab_appliedPct[i]) == FALSE)) ? TRUE : FALSE;
			if (iohwab_drive_motor(&iohwab_motorCfg[i], pct[i], writeAll) != E_OK) {
				ret = E_NOT_OK;
			}
		}
	}

	/* 실패하면 적용값을 모르므로 다음에 모두 다시 씀 */
	iohwab_motorValid = (ret == E_OK) ? TRUE : FALSE;
	iohwab_appliedPct[0] = pct[0];
	iohwab_appliedPct[1] = pct[1];

	/* 순간적인 접촉 불량은 다음 주기에 복구, 연속 실패만 고장으로 알림 */
	if (ret == E_OK) {
		iohwab_motorFailCount = 0u;
	}
	else if (iohwab_motorFailCount < IOHWAB_FAULT_CONFIRM_COUNT) {
		iohwab_motorFailCount++;
	}
	else {
		/* 이미 고장 확정 */
	}
	return (iohwab_motorFailCount >= IOHWAB_FAULT_CONFIRM_COUNT) ? E_NOT_OK : E_OK;
}


/* 마지막 적용 출력이 둘 다 0인지 */
boolean IoHwAb_IsMotorStopped(void)
{
	return ((iohwab_appliedPct[0] == 0) && (iohwab_appliedPct[1] == 0)) ? TRUE : FALSE;
}


/* 전방 거리 */
Std_ReturnType IoHwAb_GetFrontDistanceMm(uint16 *distanceMm)
{
	if ((distanceMm == NULL_PTR) || (iohwab_ultraFailCount >= IOHWAB_FAULT_CONFIRM_COUNT)) {
		return E_NOT_OK;
	}
	*distanceMm = iohwab_distanceMm;
	return E_OK;
}


/* IMU 측정값 */
Std_ReturnType IoHwAb_GetImuData(IoHwAb_ImuDataType *data)
{
	if ((data == NULL_PTR) || (iohwab_imuValid == FALSE) || (iohwab_imuFailCount >= IOHWAB_FAULT_CONFIRM_COUNT)) {
		return E_NOT_OK;
	}
	*data = iohwab_imu;
	return E_OK;
}
