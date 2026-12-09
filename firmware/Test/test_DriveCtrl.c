/* DriveCtrl 단위 시험: 램프, 상한, 조향 변환, 즉시 정지, 모터 드라이버 고장 보고 (#49) */
#include "unity.h"
#include "fake_Rte.h"
#include "DriveCtrl.h"
#include "DriveCtrl_Cfg.h"


/* n번(10ms 단위) 실행 */
static void run(uint32 n)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		DriveCtrl_Run10ms();
	}
}


void setUp(void)
{
	fake_rte_reset();
	DriveCtrl_Init();
}


void tearDown(void)
{
}


/* 시작 시 출력 0 */
static void test_start_stopped(void)
{
	run(1u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.rightPct);
}


/* DRIVE에서 50% 명령은 10ms마다 5%씩 올라 100ms 뒤 50% */
static void test_ramp_up(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 50;
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(DRIVECTRL_RAMP_STEP_PCT, fake_rte.outMotor.leftPct);
	run(9u);
	TEST_ASSERT_EQUAL_INT8(50, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(50, fake_rte.outMotor.rightPct);
}


/* 100% 명령도 상한 80%까지만 */
static void test_output_limit(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 100;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(DRIVECTRL_OUTPUT_MAX_PCT, fake_rte.outMotor.leftPct);
}


/* 조향 +40%(오른쪽): 좌 = 40 + 20, 우 = 40 - 20 */
static void test_steering(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 40;
	fake_rte.cmd.steeringPct = 40;
	run(20u);
	TEST_ASSERT_EQUAL_INT8(60, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(20, fake_rte.outMotor.rightPct);
}


/* ESTOP이 되면 램프 없이 바로 0 */
static void test_estop_immediate_stop(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 60;
	run(20u);
	fake_rte.safety = RTE_SAFETY_ESTOP;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.rightPct);
}


/* READY(STOP 명령)는 램프로 감속 */
static void test_ready_ramp_down(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 60;
	run(20u);
	fake_rte.safety = RTE_SAFETY_READY;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(60 - DRIVECTRL_RAMP_STEP_PCT, fake_rte.outMotor.leftPct);
	run(20u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
}


/* 안전 상태를 모르면(아직 안 씀) 출력 0 */
static void test_unknown_state_stops(void)
{
	fake_rte.hasSafety = FALSE;
	fake_rte.cmd.speedPct = 60;
	run(5u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
}


/* 모터 드라이버 쓰기가 실패하면 고장 보고, 성공하면 해소 보고 */
static void test_motor_driver_fault_report(void)
{
	fake_rte.motorWriteResult = E_NOT_OK;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_MOTOR_DRV]);
	fake_rte.motorWriteResult = E_OK;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.reported[RTE_FAULT_MOTOR_DRV]);
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_start_stopped);
	RUN_TEST(test_ramp_up);
	RUN_TEST(test_output_limit);
	RUN_TEST(test_steering);
	RUN_TEST(test_estop_immediate_stop);
	RUN_TEST(test_ready_ramp_down);
	RUN_TEST(test_unknown_state_stops);
	RUN_TEST(test_motor_driver_fault_report);
	return UNITY_END();
}
