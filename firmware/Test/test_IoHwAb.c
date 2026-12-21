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

// fake_pca[r] : 모의 PCA9685의 r번 레지스터
static uint8 fake_pca[256];

// fake_mpu[r] : 모의 MPU-6050의 r번 레지스터 (읽기용)
static uint8 fake_mpu[256];

static uint32 fake_pcaWriteCount;			// PCA9685 쓰기 호출 수
static boolean fake_pcaFail;				// TRUE: PCA9685 응답 없음
static boolean fake_mpuFail;				// TRUE: MPU-6050 응답 없음
static uint8 fake_pcaMode1History[8];		// fake_pcaMode1History[i] : i번째로 쓴 MODE1 값
static uint8 fake_pcaMode1Count;
static Icu_ResultType fake_icuResult;		// 모의 초음파 결과
static uint16 fake_icuMm;


/* 모의 I2C 쓰기 */
Std_ReturnType I2c_Write(uint8 devAddr, uint8 reg, const uint8 *data, uint8 length)
{
	uint8 i;

	if (devAddr == IOHWAB_PCA9685_ADDR) {
		if (fake_pcaFail == TRUE) {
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


/* 10ms 주기 n번 */
static void run(uint32 n)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		IoHwAb_MainFunction();
	}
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
	fake_mpuFail = FALSE;
	fake_icuResult = ICU_RESULT_OK;
	fake_icuMm = 1234u;
	IoHwAb_Init();
}


void tearDown(void)
{
}


/* 시작: 잠자기 → 주파수(3) → 자동 증가로 깨움 → 전체 끔 → 양쪽 정지 (채널 0~3 모두 0) */
static void test_init_sequence_stops_motors(void)
{
	TEST_ASSERT_EQUAL_HEX8(0x10u, fake_pcaMode1History[0]);
	TEST_ASSERT_EQUAL_HEX8(0x20u, fake_pcaMode1History[1]);
	TEST_ASSERT_EQUAL_UINT8(IOHWAB_PCA9685_PRESCALE, fake_pca[PCA_PRESCALE]);
	TEST_ASSERT_EQUAL_HEX8(FULL_BIT, fake_pca[PCA_ALL_OFF_H]);
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(IOHWAB_LEFT_A_CH));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(IOHWAB_LEFT_B_CH));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(IOHWAB_RIGHT_A_CH));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(IOHWAB_RIGHT_B_CH));
	TEST_ASSERT_TRUE(IoHwAb_IsMotorStopped());
}


/* Jetson motor.py와 같은 채널: 왼쪽 전진 50% → 채널1 2047·채널0 0 / 오른쪽 후진 25% → 채널2 0·채널3 1023 */
static void test_forward_reverse_registers(void)
{
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(50, -25));

	TEST_ASSERT_EQUAL_UINT16(2047u, pca_duty(1u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(0u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(2u));
	TEST_ASSERT_EQUAL_UINT16(1023u, pca_duty(3u));
	TEST_ASSERT_FALSE(IoHwAb_IsMotorStopped());

	/* 다시 0%: 네 채널 모두 0 */
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(0, 0));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(0u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(1u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(2u));
	TEST_ASSERT_EQUAL_UINT16(0u, pca_duty(3u));
}


/* 같은 값이면 다시 쓰지 않음 (10ms마다 I2C 부담 줄임) */
static void test_write_only_on_change(void)
{
	uint32 before;

	(void)IoHwAb_SetMotorOutput(30, 30);
	before = fake_pcaWriteCount;
	(void)IoHwAb_SetMotorOutput(30, 30);
	TEST_ASSERT_EQUAL_UINT32(before, fake_pcaWriteCount);
	(void)IoHwAb_SetMotorOutput(30, 31);
	TEST_ASSERT_EQUAL_UINT32(before + 2u, fake_pcaWriteCount);	// 오른쪽 모터 2채널만
}


/* I2C 실패는 E_NOT_OK, 복구 뒤 같은 값이라도 다시 씀 */
static void test_failure_then_rewrite(void)
{
	uint32 before;

	fake_pcaFail = TRUE;
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, IoHwAb_SetMotorOutput(20, 20));
	fake_pcaFail = FALSE;
	before = fake_pcaWriteCount;
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_SetMotorOutput(20, 20));
	TEST_ASSERT_EQUAL_UINT32(before + 4u, fake_pcaWriteCount);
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


/* IMU: 오른쪽으로 30도 기울이면 롤 약 300 (0.1deg), 가속도 크기 약 1000 */
static void test_imu_roll(void)
{
	IoHwAb_ImuDataType imu;

	set_accel(0, 500, 866);
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(E_OK, IoHwAb_GetImuData(&imu));
	TEST_ASSERT_INT16_WITHIN(5, 300, imu.rollDeci);
	TEST_ASSERT_INT16_WITHIN(5, 0, imu.pitchDeci);
	TEST_ASSERT_UINT16_WITHIN(10u, 1000u, imu.accelMilliG);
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
	RUN_TEST(test_forward_reverse_registers);
	RUN_TEST(test_write_only_on_change);
	RUN_TEST(test_failure_then_rewrite);
	RUN_TEST(test_ultrasonic_distance_and_fault);
	RUN_TEST(test_imu_roll);
	RUN_TEST(test_imu_fault_and_recovery);
	return UNITY_END();
}
