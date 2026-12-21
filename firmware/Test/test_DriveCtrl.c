/* DriveCtrl 단위 시험: 램프, 상한, 후진 상한, 조향 변환, 즉시 정지, 모터 드라이버 고장 보고 (#49) */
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


/* 후진 상한 경계: -상한은 그대로, -상한-1은 -상한으로 잘림 */
static void test_reverse_limit_boundary(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = (sint8)(-DRIVECTRL_REVERSE_MAX_PCT);
	run(30u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.rightPct);
	fake_rte.cmd.speedPct = (sint8)(-DRIVECTRL_REVERSE_MAX_PCT - 1);
	run(5u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.rightPct);
}


/* 후진 -100% 명령도 후진 상한까지만, 상한 안쪽(-20%)은 그대로 */
static void test_reverse_limit(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = -100;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.rightPct);
	fake_rte.cmd.speedPct = -20;
	run(5u);
	TEST_ASSERT_EQUAL_INT8(-20, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-20, fake_rte.outMotor.rightPct);
}


/* 후진 + 조향 +40%: 좌 = -상한 + 20 (그대로), 우 = -상한 - 20 → -상한으로 잘림 */
static void test_reverse_steering_limit(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = (sint8)(-DRIVECTRL_REVERSE_MAX_PCT);
	fake_rte.cmd.steeringPct = 40;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT + 20, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.rightPct);
}


/* 제자리 회전(속도 0, 조향 +100%): 앞으로 도는 바퀴는 50, 뒤로 도는 바퀴는 후진 상한 */
static void test_spin_reverse_wheel_limit(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 0;
	fake_rte.cmd.steeringPct = 100;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(50, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.rightPct);
}


/* 전진은 후진 상한과 무관: 60%(후진 상한 30%보다 큼)는 그대로, 100%는 기존 출력 상한 */
static void test_forward_keeps_output_limit(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 60;
	run(20u);
	TEST_ASSERT_EQUAL_INT8(60, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(60, fake_rte.outMotor.rightPct);
	fake_rte.cmd.speedPct = 100;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(DRIVECTRL_OUTPUT_MAX_PCT, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(DRIVECTRL_OUTPUT_MAX_PCT, fake_rte.outMotor.rightPct);
}


/* 전진 50%에서 후진 명령으로 바꾸면 램프로 0을 지나 후진 상한까지 내려감 (방향 급전환 없음) */
static void test_forward_to_reverse_ramp(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = 50;
	run(20u);
	fake_rte.cmd.speedPct = -100;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(50 - DRIVECTRL_RAMP_STEP_PCT, fake_rte.outMotor.leftPct);
	run(9u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
	run(30u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.leftPct);
}


/* 후진 중 ESTOP·FAULT가 되면 램프 없이 바로 0 */
static void test_reverse_estop_immediate_stop(void)
{
	fake_rte.safety = RTE_SAFETY_DRIVE;
	fake_rte.cmd.speedPct = -100;
	run(30u);
	TEST_ASSERT_EQUAL_INT8(-DRIVECTRL_REVERSE_MAX_PCT, fake_rte.outMotor.leftPct);
	fake_rte.safety = RTE_SAFETY_ESTOP;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.rightPct);
	run(5u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);

	fake_rte.safety = RTE_SAFETY_DRIVE;
	run(30u);
	fake_rte.safety = RTE_SAFETY_FAULT;
	run(1u);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.leftPct);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.outMotor.rightPct);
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
	RUN_TEST(test_reverse_limit_boundary);
	RUN_TEST(test_reverse_limit);
	RUN_TEST(test_reverse_steering_limit);
	RUN_TEST(test_spin_reverse_wheel_limit);
	RUN_TEST(test_forward_keeps_output_limit);
	RUN_TEST(test_forward_to_reverse_ramp);
	RUN_TEST(test_reverse_estop_immediate_stop);
	RUN_TEST(test_motor_driver_fault_report);
	return UNITY_END();
}
