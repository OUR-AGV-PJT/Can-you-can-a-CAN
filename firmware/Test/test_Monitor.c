/* Monitor 단위 시험: 기울기 지속 판단, 충격, IMU 고장, SENSOR_STATUS 값 (#55, #56) */
#include "unity.h"
#include "fake_Rte.h"
#include "Monitor.h"
#include "Monitor_Cfg.h"

#define CONFIRM_CYCLES	(MONITOR_TILT_CONFIRM_MS / MONITOR_PERIOD_MS)


/* n번(10ms 단위) 실행 */
static void run(uint32 n)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		Monitor_Run10ms();
	}
}


void setUp(void)
{
	fake_rte_reset();
	Monitor_Init();
}


void tearDown(void)
{
}


/* 수평이면 이상 없음, SENSOR_STATUS에 거리·자세 반영 */
static void test_normal(void)
{
	fake_rte.imu.attitude.rollDeci = 50;
	run(1u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.tilt);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.imuFault);
	TEST_ASSERT_EQUAL_UINT16(2000u, fake_rte.outSensor.frontDistanceMm);
	TEST_ASSERT_EQUAL_INT16(50, fake_rte.outSensor.attitude.rollDeci);
}


/* 30도 초과가 0.5초 이어져야 기울기 확정 */
static void test_tilt_confirm_time(void)
{
	fake_rte.imu.attitude.pitchDeci = -(MONITOR_TILT_ON_DECI + 1);
	run(CONFIRM_CYCLES - 1u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.tilt);
	run(1u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.tilt);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_TILT]);
}


/* 순간적인 기울기는 무시 */
static void test_short_tilt_ignored(void)
{
	fake_rte.imu.attitude.rollDeci = 400;
	run(CONFIRM_CYCLES / 2u);
	fake_rte.imu.attitude.rollDeci = 0;
	run(1u);
	fake_rte.imu.attitude.rollDeci = 400;
	run(CONFIRM_CYCLES / 2u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.tilt);
}


/* 25도 미만이 0.5초 이어져야 기울기 해소 (25~30도 사이는 유지) */
static void test_tilt_release(void)
{
	fake_rte.imu.attitude.rollDeci = 400;
	run(CONFIRM_CYCLES);
	fake_rte.imu.attitude.rollDeci = 270;
	run(CONFIRM_CYCLES * 2u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.tilt);
	fake_rte.imu.attitude.rollDeci = 100;
	run(CONFIRM_CYCLES);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.tilt);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.reported[RTE_FAULT_TILT]);
}


/* 3g 충격이 2회 이어지면 충돌, 1초 유지 뒤 해소 */
static void test_collision_hold(void)
{
	fake_rte.imu.accelMilliG = 3000u;
	run(MONITOR_SHOCK_CONFIRM_COUNT - 1u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
	run(1u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.collision);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_COLLISION]);

	fake_rte.imu.accelMilliG = 1000u;
	run((MONITOR_COLLISION_HOLD_MS / MONITOR_PERIOD_MS) - 1u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.collision);
	run(1u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
}


/* 값 하나만 튀면 여러 번 나와도 충돌 아님 (실차에서 멈춘 차가 충돌로 잠긴 문제) */
static void test_single_spike_ignored(void)
{
	uint32 i;

	for (i = 0u; i < 20u; i++) {
		fake_rte.imu.accelMilliG = 8000u;
		run(1u);
		TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
		TEST_ASSERT_EQUAL_INT8(0, fake_rte.reported[RTE_FAULT_COLLISION]);
		fake_rte.imu.accelMilliG = 1000u;
		run(1u);
		TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
	}
}


/* 튄 값 사이에 IMU 읽기 실패가 끼면 횟수를 처음부터 셈 */
static void test_shock_count_reset_on_imu_fault(void)
{
	fake_rte.imu.accelMilliG = 3000u;
	run(1u);
	fake_rte.hasImu = FALSE;
	run(1u);
	fake_rte.hasImu = TRUE;
	run(1u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
	run(1u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.collision);
}


/* 2.4g(차이 1.4g)는 이어져도 충격 아님 */
static void test_below_shock_threshold(void)
{
	fake_rte.imu.accelMilliG = 2400u;
	run(MONITOR_SHOCK_CONFIRM_COUNT * 5u);
	TEST_ASSERT_FALSE(fake_rte.outMonitor.collision);
}


/* IMU 응답 없음: 고장 보고 */
static void test_imu_fault(void)
{
	fake_rte.hasImu = FALSE;
	run(1u);
	TEST_ASSERT_TRUE(fake_rte.outMonitor.imuFault);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_IMU]);
}


/* 초음파 고장이면 SENSOR_STATUS 거리 0 */
static void test_distance_fault_reports_zero(void)
{
	fake_rte.hasDist = FALSE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT16(0u, fake_rte.outSensor.frontDistanceMm);
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_normal);
	RUN_TEST(test_tilt_confirm_time);
	RUN_TEST(test_short_tilt_ignored);
	RUN_TEST(test_tilt_release);
	RUN_TEST(test_collision_hold);
	RUN_TEST(test_single_spike_ignored);
	RUN_TEST(test_shock_count_reset_on_imu_fault);
	RUN_TEST(test_below_shock_threshold);
	RUN_TEST(test_imu_fault);
	RUN_TEST(test_distance_fault_reports_zero);
	return UNITY_END();
}
