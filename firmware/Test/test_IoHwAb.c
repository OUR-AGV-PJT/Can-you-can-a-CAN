/* IoHwAb 단위 시험: 모의 I2C로 PCA9685 레지스터 쓰기 값, 초음파 고장, IMU 각도 확인 (#50) */
#include <math.h>
#include "unity.h"
#include "IoHwAb.h"
#include "IoHwAb_Cfg.h"
#include "Mcal_I2c.h"
#include "Mcal_Icu.h"

#define PCA_MODE1		(0x00u)
#define PCA_PRESCALE	(0xFEu)
#define PCA_ALL_OFF_H	(0xFDu)
#define FULL_BIT		(0x10u)

/* 실차에서 잰 IMU 장착 각도 (0.1 deg, 설정값과 따로 적어 설정이 바뀌면 시험이 알려 줌) */
#define MOUNT_ROLL		(-24)
#define MOUNT_PITCH		(195)
#define DECI_TO_RAD		(3.14159265358979 / 1800.0)

// fake_pca[r] : 모의 PCA9685의 r번 레지스터
static uint8 fake_pca[256];

// fake_mpu[r] : 모의 MPU-6050의 r번 레지스터 (읽기용)
static uint8 fake_mpu[256];

static uint32 fake_pcaWriteCount;			// PCA9685 쓰기 호출 수
static boolean fake_pcaFail;				// TRUE: PCA9685 응답 없음
static uint8 fake_pcaFailReg;				// 이 레지스터로 시작하는 쓰기만 실패 (0: 없음)
static boolean fake_bothDirOn;				// TRUE: 한 모터의 전진·후진 채널이 동시에 켜진 순간이 있었음
static boolean fake_mpuFail;				// TRUE: MPU-6050 응답 없음
static uint8 fake_pcaMode1History[8];		// fake_pcaMode1History[i] : i번째로 쓴 MODE1 값
static uint8 fake_pcaMode1Count;
static Icu_ResultType fake_icuResult;		// 모의 초음파 결과
static uint16 fake_icuMm;


/* 채널 ch의 (ON_H, OFF_L, OFF_H) 확인 */
static uint16 pca_duty(uint8 ch)
{
	uint8 base = (uint8)(0x06u + (4u * ch));

	if ((fake_pca[base + 1u] & FULL_BIT) != 0u) {
		return 4095u;
	}
	if ((fake_pca[base + 3u] & FULL_BIT) != 0u) {
		return 0u;
	}
	return (uint16)(((uint16)(fake_pca[base + 3u] & 0x0Fu) << 8) | fake_pca[base + 2u]);
}


/* 전진 채널과 후진 채널이 함께 켜져 있는지 (왼쪽 9·1과 10·0, 오른쪽 12·2와 11·3) */
static boolean is_both_dir_on(void)
{
	boolean left = ((pca_duty(9u) + pca_duty(1u)) > 0u) && ((pca_duty(10u) + pca_duty(0u)) > 0u);
	boolean right = ((pca_duty(12u) + pca_duty(2u)) > 0u) && ((pca_duty(11u) + pca_duty(3u)) > 0u);

	return (left || right) ? TRUE : FALSE;
}


/* 모의 I2C 쓰기 */
Std_ReturnType I2c_Write(uint8 devAddr, uint8 reg, const uint8 *data, uint8 length)
{
	uint8 i;

	if (devAddr == IOHWAB_PCA9685_ADDR) {
		if ((fake_pcaFail == TRUE) || ((fake_pcaFailReg != 0u) && (reg == fake_pcaFailReg))) {
			return E_NOT_OK;
		}
		fake_pcaWriteCount++;
		if ((reg == PCA_MODE1) && (fake_pcaMode1Count < 8u)) {
			fake_pcaMode1History[fake_pcaMode1Count] = data[0];
			fake_pcaMode1Count++;
		}
		for (i = 0u; i < length; i++) {
			fake_pca[(uint8)(reg + i)] = data[i];
		}
		if (is_both_dir_on() == TRUE) {
			fake_bothDirOn = TRUE;
		}
		return E_OK;
	}
	if ((devAddr == IOHWAB_MPU6050_ADDR) && (fake_mpuFail == FALSE)) {
		return E_OK;
	}
	return E_NOT_OK;
}


/* 모의 I2C 읽기 */
Std_ReturnType I2c_Read(uint8 devAddr, uint8 reg, uint8 *data, uint8 length)
{
	uint8 i;

	if ((devAddr != IOHWAB_MPU6050_ADDR) || (fake_mpuFail == TRUE)) {
		return E_NOT_OK;
	}
	for (i = 0u; i < length; i++) {
		data[i] = fake_mpu[(uint8)(reg + i)];
	}
	return E_OK;
}


/* 모의 Icu */
void Icu_Init(void)
{
}


void Icu_StartMeasurement(void)
{
}


Icu_ResultType Icu_GetDistanceMm(uint16 *distanceMm)
{
	*distanceMm = fake_icuMm;
	return fake_icuResult;
}


/* 왼쪽 모터 채널 상태 확인: 속도(8), 전진 방향(9), 후진 방향(10), 전진 PWM(1), 후진 PWM(0) */
static void assert_left(uint16 pwm, uint16 inFwd, uint16 inRev, uint16 fwd, uint16 rev)
{
	TEST_ASSERT_EQUAL_UINT16(pwm, pca_duty(8u));
	TEST_ASSERT_EQUAL_UINT16(inFwd, pca_duty(9u));
	TEST_ASSERT_EQUAL_UINT16(inRev, pca_duty(10u));
	TEST_ASSERT_EQUAL_UINT16(fwd, pca_duty(1u));
	TEST_ASSERT_EQUAL_UINT16(rev, pca_duty(0u));
}


/* 오른쪽 모터 채널 상태 확인: 속도(13), 전진 방향(12), 후진 방향(11), 전진 PWM(2), 후진 PWM(3) */
static void assert_right(uint16 pwm, uint16 inFwd, uint16 inRev, uint16 fwd, uint16 rev)
{
	TEST_ASSERT_EQUAL_UINT16(pwm, pca_duty(13u));
	TEST_ASSERT_EQUAL_UINT16(inFwd, pca_duty(12u));
	TEST_ASSERT_EQUAL_UINT16(inRev, pca_duty(11u));
	TEST_ASSERT_EQUAL_UINT16(fwd, pca_duty(2u));
	TEST_ASSERT_EQUAL_UINT16(rev, pca_duty(3u));
}


/* 가속도(1/1000 g)를 ±8g 원시값으로 MPU 레지스터에 기록 */
static void set_accel(sint32 xMg, sint32 yMg, sint32 zMg)
{
	// v[i] : X, Y, Z 원시값
	sint32 v[3] = { (xMg * 4096) / 1000, (yMg * 4096) / 1000, (zMg * 4096) / 1000 };
	uint8 i;

	for (i = 0u; i < 3u; i++) {
		fake_mpu[0x3Bu + (2u * i)] = (uint8)(((uint32)v[i] >> 8) & 0xFFu);
		fake_mpu[0x3Cu + (2u * i)] = (uint8)((uint32)v[i] & 0xFFu);
	}
}


/* 센서가 롤·피치(0.1 deg, 장착 각도 포함)만큼 기울었을 때의 1g 가속도 기록 */
static void set_sensor_angle(sint32 rollDeci, sint32 pitchDeci)
{
	double roll = (double)rollDeci * DECI_TO_RAD;
	double pitch = (double)pitchDeci * DECI_TO_RAD;

	set_accel((sint32)lround(-sin(pitch) * 1000.0), (sint32)lround(sin(roll) * cos(pitch) * 1000.0),
		(sint32)lround(cos(roll) * cos(pitch) * 1000.0));
}


/* 10ms 주기 n번 */
static void run(uint32 n)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		IoHwAb_MainFunction();
	}
}


/* 센서 각도를 넣고 IoHwAb가 내보내는 차체 롤·피치 확인 (±0.5도, 가속도 크기는 보정과 무관하게 1g) */
static void assert_body_angle(sint32 sensorRoll, sint32 sensorPitch, sint16 bodyRoll, sint16 bodyPitch)
{
	IoHwAb_ImuDataType imu;

	set_sensor_angle(sensorRoll, sensorPitch);
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetImuData(&imu));
	TEST_ASSERT_INT16_WITHIN(5, bodyRoll, imu.rollDeci);
	TEST_ASSERT_INT16_WITHIN(5, bodyPitch, imu.pitchDeci);
	TEST_ASSERT_UINT16_WITHIN(10u, 1000u, imu.accelMilliG);
}


void setUp(void)
{
	uint16 i;

	for (i = 0u; i < 256u; i++) {
		fake_pca[i] = 0u;
		fake_mpu[i] = 0u;
	}
	fake_mpu[0x75] = 0x68u;		// WHO_AM_I
	set_accel(0, 0, 1000);
	fake_pcaWriteCount = 0u;
	fake_pcaMode1Count = 0u;
	fake_pcaFail = FALSE;
	fake_pcaFailReg = 0u;
	fake_bothDirOn = FALSE;
	fake_mpuFail = FALSE;
	fake_icuResult = ICU_RESULT_OK;
	fake_icuMm = 1234u;
	IoHwAb_Init();
}


void tearDown(void)
{
}


/* 시작: 잠자기 → 주파수(3) → 자동 증가로 깨움 → 전체 끔 → 양쪽 정지 (모터 채널 10개 모두 0) */
static void test_init_sequence_stops_motors(void)
{
	TEST_ASSERT_EQUAL_HEX8(0x10u, fake_pcaMode1History[0]);
	TEST_ASSERT_EQUAL_HEX8(0x20u, fake_pcaMode1History[1]);
	TEST_ASSERT_EQUAL_UINT8(IOHWAB_PCA9685_PRESCALE, fake_pca[PCA_PRESCALE]);
	TEST_ASSERT_EQUAL_HEX8(FULL_BIT, fake_pca[PCA_ALL_OFF_H]);
	assert_left(0u, 0u, 0u, 0u, 0u);
	assert_right(0u, 0u, 0u, 0u, 0u);
	TEST_ASSERT_TRUE(IoHwAb_IsMotorStopped());
}


/* 전진 (실기 확인 조합): 왼쪽 8·1 듀티 + 9 켬, 오른쪽 13·2 듀티 + 12 켬 */
static void test_forward_channels(void)
{
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(50, 25));
	assert_left(2047u, 4095u, 0u, 2047u, 0u);
	assert_right(1023u, 4095u, 0u, 1023u, 0u);
	TEST_ASSERT_FALSE(IoHwAb_IsMotorStopped());

	/* 같은 방향에서 속도만 바뀌어도 방향 채널은 유지 */
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(25, 50));
	assert_left(1023u, 4095u, 0u, 1023u, 0u);
	assert_right(2047u, 4095u, 0u, 2047u, 0u);
}


/* 후진: 왼쪽 8·0 듀티 + 10 켬, 오른쪽 13·3 듀티 + 11 켬 */
static void test_reverse_channels(void)
{
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(-50, -25));
	assert_left(2047u, 0u, 4095u, 0u, 2047u);
	assert_right(1023u, 0u, 4095u, 0u, 1023u);
}


/* 전진·후진 어느 쪽에서든 0%면 모터 채널을 모두 끔 */
static void test_stop_turns_all_channels_off(void)
{
	(void)IoHwAb_SetMotorOutput(50, -50);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(0, 0));
	assert_left(0u, 0u, 0u, 0u, 0u);
	assert_right(0u, 0u, 0u, 0u, 0u);
	TEST_ASSERT_TRUE(IoHwAb_IsMotorStopped());
}


/* 정지를 거치지 않고 방향이 바뀌어도 양쪽 방향이 동시에 켜지는 순간이 없음 */
static void test_direction_change_never_overlaps(void)
{
	(void)IoHwAb_SetMotorOutput(3, -3);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(-2, 2));
	assert_left(81u, 0u, 4095u, 0u, 81u);
	assert_right(81u, 4095u, 0u, 81u, 0u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(3, -3));
	assert_left(122u, 4095u, 0u, 122u, 0u);
	assert_right(122u, 0u, 4095u, 0u, 122u);
	TEST_ASSERT_FALSE(fake_bothDirOn);
}


/* 끌 채널(왼쪽 전진 방향 9)을 못 껐으면 반대 방향을 켜지 않고, 복구되면 다음 호출에 모두 다시 씀 */
static void test_direction_off_failure_blocks_on(void)
{
	(void)IoHwAb_SetMotorOutput(30, 30);
	fake_pcaFailReg = 0x06u + (4u * 9u);
	(void)IoHwAb_SetMotorOutput(-30, 30);
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(10u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(0u));
	TEST_ASSERT_FALSE(fake_bothDirOn);

	fake_pcaFailReg = 0u;
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(-30, 30));
	assert_left(1228u, 0u, 4095u, 0u, 1228u);
	TEST_ASSERT_FALSE(fake_bothDirOn);
}


/* 같은 값이면 쓰지 않고, 같은 방향이면 듀티 2채널만, 방향이 바뀌면 5채널 (10ms마다 I2C 부담 줄임) */
static void test_write_only_on_change(void)
{
	uint32 before;

	(void)IoHwAb_SetMotorOutput(30, 30);
	before = fake_pcaWriteCount;
	(void)IoHwAb_SetMotorOutput(30, 30);
	TEST_ASSERT_EQUAL_UINT32(before, fake_pcaWriteCount);
	(void)IoHwAb_SetMotorOutput(30, 31);
	TEST_ASSERT_EQUAL_UINT32(before + 2u, fake_pcaWriteCount);	// 오른쪽 모터 듀티 2채널만
	(void)IoHwAb_SetMotorOutput(30, -5);
	TEST_ASSERT_EQUAL_UINT32(before + 7u, fake_pcaWriteCount);	// 오른쪽 모터 방향 전환 5채널
}


/* 값이 같아도 1초(100회)마다 모터 채널 10개를 모두 다시 씀 */
static void test_periodic_refresh_rewrites_all(void)
{
	uint32 before;
	uint32 i;

	(void)IoHwAb_SetMotorOutput(30, -30);
	fake_pca[0x06u + (4u * 9u) + 1u] = 0u;		// 칩 값이 바뀐 상황 (채널 9 꺼짐)
	for (i = 0u; i < IOHWAB_MOTOR_REFRESH_CYCLES; i++) {
		(void)IoHwAb_SetMotorOutput(30, -30);
	}
	assert_left(1228u, 4095u, 0u, 1228u, 0u);
	assert_right(1228u, 0u, 4095u, 0u, 1228u);

	before = fake_pcaWriteCount;
	for (i = 0u; i < IOHWAB_MOTOR_REFRESH_CYCLES; i++) {
		(void)IoHwAb_SetMotorOutput(30, -30);
	}
	TEST_ASSERT_EQUAL_UINT32(before + 10u, fake_pcaWriteCount);
	TEST_ASSERT_FALSE(fake_bothDirOn);
}


/* 한 번 실패는 고장이 아니고, 복구되면 칩 설정(5회 + 확인 1회)과 모든 채널(10회)을 다시 씀 */
static void test_failure_then_rewrite(void)
{
	uint32 before;

	fake_pcaFail = TRUE;
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
	fake_pcaFail = FALSE;
	before = fake_pcaWriteCount;
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
	TEST_ASSERT_EQUAL_UINT32(before + 16u, fake_pcaWriteCount);
	assert_left(819u, 4095u, 0u, 819u, 0u);
	assert_right(819u, 4095u, 0u, 819u, 0u);
}


/* 모터 드라이버 3회 연속 실패면 E_NOT_OK, 성공하면 바로 복구되고 횟수도 처음부터 */
static void test_motor_fault_after_consecutive_failures(void)
{
	uint8 n;

	for (n = 0u; n < 2u; n++) {
		fake_pcaFail = TRUE;
		TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
		TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
		TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_SetMotorOutput(20, 20));
		TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_SetMotorOutput(0, 0));
		fake_pcaFail = FALSE;
		TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(0, 0));
	}
}


/* 실패한 정지 명령은 같은 0%라도 다음 호출에 다시 써서 실제로 멈춤 */
static void test_failed_stop_is_retried(void)
{
	(void)IoHwAb_SetMotorOutput(30, 30);
	fake_pcaFail = TRUE;
	(void)IoHwAb_SetMotorOutput(0, 0);
	assert_left(1228u, 4095u, 0u, 1228u, 0u);
	fake_pcaFail = FALSE;
	(void)IoHwAb_SetMotorOutput(0, 0);
	assert_left(0u, 0u, 0u, 0u, 0u);
	assert_right(0u, 0u, 0u, 0u, 0u);
}


/* 시작할 때 응답이 없던 칩: 계속 없으면 3회째 고장, 돌아오면 칩 설정부터 다시 함 */
static void test_motor_init_failure(void)
{
	fake_pcaFail = TRUE;
	IoHwAb_Init();
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(0, 0));
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_SetMotorOutput(0, 0));

	fake_pcaFail = FALSE;
	fake_pca[0] = 0x11u;		// 전원을 다시 켠 칩: 잠자기 상태
	fake_pca[PCA_PRESCALE] = 0x1Eu;
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
	TEST_ASSERT_EQUAL_HEX8(0x20u, fake_pca[0]);
	TEST_ASSERT_EQUAL_UINT8(IOHWAB_PCA9685_PRESCALE, fake_pca[PCA_PRESCALE]);
	assert_left(819u, 4095u, 0u, 819u, 0u);
}


/* 초음파: 60ms마다 측정, Echo 없음 3회 연속이면 고장 */
static void test_ultrasonic_distance_and_fault(void)
{
	uint16 mm = 0u;

	run(1u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetFrontDistanceMm(&mm));
	TEST_ASSERT_EQUAL_UINT16(1234u, mm);

	fake_icuResult = ICU_RESULT_FAULT;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES * 2u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetFrontDistanceMm(&mm));
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES);
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_GetFrontDistanceMm(&mm));

	fake_icuResult = ICU_RESULT_OK;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetFrontDistanceMm(&mm));
}


/* 가까웠던(100mm 미만) 물체의 반사파가 사라져도 "멀다"가 되지 않고 다시 측정될 때까지 유지, 멀리서 사라지면 상한값 */
static void test_ultrasonic_no_echo_near_object(void)
{
	uint16 mm = 0u;

	fake_icuMm = 40u;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES);
	fake_icuResult = ICU_RESULT_NO_ECHO;
	fake_icuMm = ICU_DISTANCE_MAX_MM;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES * 5u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetFrontDistanceMm(&mm));
	TEST_ASSERT_EQUAL_UINT16(40u, mm);

	fake_icuResult = ICU_RESULT_OK;
	fake_icuMm = 100u;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES);
	(void)IoHwAb_GetFrontDistanceMm(&mm);
	TEST_ASSERT_EQUAL_UINT16(100u, mm);
	fake_icuResult = ICU_RESULT_NO_ECHO;
	fake_icuMm = ICU_DISTANCE_MAX_MM;
	run(IOHWAB_ULTRASONIC_PERIOD_CYCLES);
	(void)IoHwAb_GetFrontDistanceMm(&mm);
	TEST_ASSERT_EQUAL_UINT16(ICU_DISTANCE_MAX_MM, mm);
}


/* IMU: 평평한 바닥(센서는 장착 각도만큼 기울어 있음)이면 차체 롤·피치 0 */
static void test_imu_mount_angle_is_level(void)
{
	assert_body_angle(MOUNT_ROLL, MOUNT_PITCH, 0, 0);
}


/* IMU: 차체를 좌우로 30도 기울이면 롤 약 ±300 (0.1deg), 피치는 그대로 0 */
static void test_imu_roll(void)
{
	assert_body_angle(MOUNT_ROLL + 300, MOUNT_PITCH, 300, 0);
	assert_body_angle(MOUNT_ROLL - 300, MOUNT_PITCH, -300, 0);
}


/* IMU: 차체 앞을 30도 들거나 내리면 피치 약 ±300 (0.1deg), 롤은 그대로 0 */
static void test_imu_pitch(void)
{
	assert_body_angle(MOUNT_ROLL, MOUNT_PITCH + 300, 0, 300);
	assert_body_angle(MOUNT_ROLL, MOUNT_PITCH - 300, 0, -300);
}


/* IMU: 보정한 롤이 180도를 넘으면 -180도 쪽으로 이어짐 (179.0 + 2.4 = 181.4 → -178.6) */
static void test_imu_roll_wrap(void)
{
	assert_body_angle(1770, MOUNT_PITCH, 1794, 0);
	assert_body_angle(1790, MOUNT_PITCH, -1786, 0);
	assert_body_angle(-1790, MOUNT_PITCH, -1766, 0);
}


/* IMU 3회 연속 실패면 E_NOT_OK, 다시 응답하면 복구 */
static void test_imu_fault_and_recovery(void)
{
	IoHwAb_ImuDataType imu;

	run(1u);
	fake_mpuFail = TRUE;
	run(IOHWAB_FAULT_CONFIRM_COUNT);
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_GetImuData(&imu));
	fake_mpuFail = FALSE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetImuData(&imu));
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_init_sequence_stops_motors);
	RUN_TEST(test_forward_channels);
	RUN_TEST(test_reverse_channels);
	RUN_TEST(test_stop_turns_all_channels_off);
	RUN_TEST(test_direction_change_never_overlaps);
	RUN_TEST(test_direction_off_failure_blocks_on);
	RUN_TEST(test_write_only_on_change);
	RUN_TEST(test_periodic_refresh_rewrites_all);
	RUN_TEST(test_failure_then_rewrite);
	RUN_TEST(test_motor_fault_after_consecutive_failures);
	RUN_TEST(test_failed_stop_is_retried);
	RUN_TEST(test_motor_init_failure);
	RUN_TEST(test_ultrasonic_distance_and_fault);
	RUN_TEST(test_ultrasonic_no_echo_near_object);
	RUN_TEST(test_imu_mount_angle_is_level);
	RUN_TEST(test_imu_roll);
	RUN_TEST(test_imu_pitch);
	RUN_TEST(test_imu_roll_wrap);
	RUN_TEST(test_imu_fault_and_recovery);
	return UNITY_END();
}
