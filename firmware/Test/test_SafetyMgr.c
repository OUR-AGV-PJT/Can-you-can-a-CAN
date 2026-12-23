/* SafetyMgr 단위 시험: 상태 전이, 하트비트 경계값, 장애물, 해제 조건, 고장 (#53, #66) */
#include "unity.h"
#include "fake_Rte.h"
#include "SafetyMgr.h"
#include "SafetyMgr_Cfg.h"

#define CLEAR_RUNS	(SAFETYMGR_CLEAR_TIME_MS / SAFETYMGR_PERIOD_MS)	// 장애물 해소에 걸리는 호출 횟수


/* n번(10ms 단위) 실행 */
static void run(uint32 n)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		fake_rte.nowMs += SAFETYMGR_PERIOD_MS;
		SafetyMgr_Run10ms();
	}
}


/* INIT을 지나 READY까지 */
static void go_ready(void)
{
	run(SAFETYMGR_INIT_TIME_MS / SAFETYMGR_PERIOD_MS);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


/* READY에서 주행 명령을 줘서 DRIVE까지 */
static void go_drive(void)
{
	go_ready();
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	fake_rte.cmd.speedPct = 50;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);
}


void setUp(void)
{
	fake_rte_reset();
	SafetyMgr_Init();
}


void tearDown(void)
{
}


/* 시작은 INIT, 300ms 뒤 READY, ECU 상태는 INIT → NORMAL */
static void test_init_to_ready(void)
{
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_INIT, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ECUSTATE_INIT, fake_rte.outEcu);
	run((SAFETYMGR_INIT_TIME_MS / SAFETYMGR_PERIOD_MS) - 1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_INIT, fake_rte.outSafety);
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ECUSTATE_NORMAL, fake_rte.outEcu);
}


/* INIT 중 센서 고장이면 FAULT */
static void test_init_sensor_fault(void)
{
	fake_rte.faultActive[RTE_FAULT_IMU] = TRUE;
	run(SAFETYMGR_INIT_TIME_MS / SAFETYMGR_PERIOD_MS);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ECUSTATE_FAULT, fake_rte.outEcu);
}


/* 하트비트가 없으면 주행 명령이 있어도 DRIVE로 가지 않음 */
static void test_no_drive_without_heartbeat(void)
{
	go_ready();
	fake_rte.hasHb = FALSE;
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	run(5u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


/* 하트비트 경계값: 199ms는 주행 유지, 200ms는 ESTOP(하트비트 끊김) + 고장 보고 */
static void test_heartbeat_boundary(void)
{
	go_drive();
	fake_rte.hbAgeMs = SAFETYMGR_HB_TIMEOUT_MS - 1u;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);

	fake_rte.hbAgeMs = SAFETYMGR_HB_TIMEOUT_MS;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	TEST_ASSERT_TRUE(fake_rte.outEstop.active);
	TEST_ASSERT_EQUAL_UINT8(RTE_ESTOP_HEARTBEAT_TIMEOUT, fake_rte.outEstop.cause);
	TEST_ASSERT_EQUAL_UINT8(RTE_ECUSTATE_SAFE_STOP, fake_rte.outEcu);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_HB_TIMEOUT]);
}


/* 부팅 후 하트비트를 한 번도 못 받은 것은 고장으로 기록하지 않음 */
static void test_no_heartbeat_at_boot_is_not_fault(void)
{
	fake_rte.hasHb = FALSE;
	go_ready();
	TEST_ASSERT_NOT_EQUAL(1, fake_rte.reported[RTE_FAULT_HB_TIMEOUT]);
}


/* 장애물 경계값: 50mm는 주행 유지, 49mm는 ESTOP(장애물) */
static void test_obstacle_boundary(void)
{
	go_drive();
	fake_rte.distMm = SAFETYMGR_STOP_DIST_MM;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);

	fake_rte.distMm = SAFETYMGR_STOP_DIST_MM - 1u;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ESTOP_OBSTACLE, fake_rte.outEstop.cause);
}


/* 원인 해소 전에는 해제 명령(STOP)이 와도 복귀하지 않음, 5~7cm 사이도 해소가 아님 */
static void test_no_release_before_cause_cleared(void)
{
	go_drive();
	fake_rte.distMm = 40u;
	run(1u);
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	run(5u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);

	fake_rte.distMm = SAFETYMGR_CLEAR_DIST_MM - 1u;
	run(5u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
}


/* 해소 거리(70mm)도 200ms 이어져야 해소, 멀다는 값이 한 번(60ms) 튀면 처음부터 다시 */
static void test_obstacle_clear_needs_time(void)
{
	go_drive();
	fake_rte.distMm = 40u;
	run(1u);
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	fake_rte.distMm = 2224u;
	run(6u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	fake_rte.distMm = 60u;
	run(1u);
	fake_rte.distMm = SAFETYMGR_CLEAR_DIST_MM;
	run(CLEAR_RUNS - 1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


/* 원인이 해소돼도 Jetson이 계속 주행 명령을 보내면 임의 재출발하지 않음 */
static void test_no_auto_restart(void)
{
	go_drive();
	fake_rte.distMm = 40u;
	run(1u);
	fake_rte.distMm = 2000u;
	run(20u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
}


/* 정상 → ESTOP → 복귀: 원인 해소 + STOP 명령이면 READY, 다시 주행 명령이면 DRIVE */
static void test_estop_release_and_resume(void)
{
	go_drive();
	fake_rte.distMm = 40u;
	run(1u);
	fake_rte.distMm = 2000u;
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	run(CLEAR_RUNS);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
	TEST_ASSERT_FALSE(fake_rte.outEstop.active);

	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);
}


/* 통신 단절 복귀: 하트비트가 다시 오고 STOP 명령이 와야 READY */
static void test_heartbeat_recovery(void)
{
	go_drive();
	fake_rte.hbAgeMs = 500u;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);

	fake_rte.hbAgeMs = 10u;
	run(3u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_INT8(0, fake_rte.reported[RTE_FAULT_HB_TIMEOUT]);

	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


/* Jetson 정지 요청이면 ESTOP(정지 요청) */
static void test_stop_request(void)
{
	go_drive();
	fake_rte.hasStop = TRUE;
	fake_rte.stop.active = TRUE;
	fake_rte.stop.reason = RTE_STOPREASON_STOP_SIGN;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_ESTOP, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ESTOP_STOP_REQUEST, fake_rte.outEstop.cause);
}


/* 주행 명령이 200ms 끊기면 READY (명령 경계값 199ms 유지) */
static void test_command_timeout(void)
{
	go_drive();
	fake_rte.cmdAgeMs = SAFETYMGR_CMD_TIMEOUT_MS - 1u;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);
	fake_rte.cmdAgeMs = SAFETYMGR_CMD_TIMEOUT_MS;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


/* 초음파 고장: 고장 보고 후 FAULT */
static void test_ultrasonic_fault(void)
{
	go_drive();
	fake_rte.hasDist = FALSE;
	run(2u);
	TEST_ASSERT_EQUAL_INT8(1, fake_rte.reported[RTE_FAULT_ULTRASONIC]);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
}


/* 주행 중 기울어짐이면 FAULT, 비상정지 원인은 TILT */
static void test_tilt_in_drive(void)
{
	go_drive();
	fake_rte.monitor.tilt = TRUE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	TEST_ASSERT_TRUE(fake_rte.outEstop.active);
	TEST_ASSERT_EQUAL_UINT8(RTE_ESTOP_TILT, fake_rte.outEstop.cause);
}


/* FAULT 해제: 원인 해소만으로는 안 되고 고장코드가 지워져야 READY */
static void test_fault_requires_clear(void)
{
	go_drive();
	fake_rte.monitor.collision = TRUE;
	fake_rte.faultStored = TRUE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);

	fake_rte.monitor.collision = FALSE;
	run(5u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);

	fake_rte.faultStored = FALSE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}


static void collision_fault(void)
{
	go_drive();
	fake_rte.faultStored = TRUE;
	fake_rte.monitor.collision = TRUE;
	run(1u);
	fake_rte.monitor.collision = FALSE;
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	fake_rte.cmd.speedPct = 0;
	run(5u);
}

static void press_release(void)
{
	fake_rte.pressed = TRUE;
	run(205u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.pressed = FALSE;
	run(8u);
}

static void test_manual_recovery_requires_new_command(void)
{
	collision_fault();
	fake_rte.stop.active = TRUE;
	fake_rte.hasStop = TRUE;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
	TEST_ASSERT_EQUAL_UINT8(RTE_ECUSTATE_NORMAL, fake_rte.outEcu);
	TEST_ASSERT_FALSE(fake_rte.outEstop.active);
	TEST_ASSERT_TRUE(fake_rte.faultStored);
	run(50u);
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
	fake_rte.stop.active = FALSE;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_DRIVE, fake_rte.outSafety);
}

static void test_button_edges_and_fresh_stop(void)
{
	fake_rte.pressed = TRUE;
	collision_fault();
	press_release(); /* 고장 전부터 눌린 버튼 */
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.pressed = TRUE;
	run(199u); /* 1990ms에 손을 뗌 */
	fake_rte.pressed = FALSE;
	run(6u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.pressed = TRUE;
	run(201u);
	fake_rte.pressed = FALSE;
	run(2u);
	fake_rte.pressed = TRUE;
	run(2u);
	fake_rte.pressed = FALSE;
	run(4u);
	fake_rte.cmdAgeMs = 80u;
	run(7u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.cmdAgeMs = 0u;
	run(1u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
}

static void test_button_rejects_unsafe_inputs(void)
{
	collision_fault();
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	fake_rte.hbAgeMs = 200u;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.hbAgeMs = 0u;
	fake_rte.distMm = 49u;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.distMm = 500u;
	run(30u);
	fake_rte.imu.attitude.rollDeci = 260;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.imu.attitude.rollDeci = 0;
	run(5u);
	fake_rte.faultActive[RTE_FAULT_MOTOR_DRV] = TRUE;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
}

static void test_button_cancel_on_interruption(void)
{
	collision_fault();
	fake_rte.pressed = TRUE;
	run(150u);
	fake_rte.hasImu = FALSE;
	run(1u);
	fake_rte.hasImu = TRUE;
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
	fake_rte.pressed = TRUE;
	run(201u);
	fake_rte.pressed = FALSE;
	run(4u);
	fake_rte.cmd.mode = RTE_DRIVEMODE_LANE_KEEP;
	run(10u);
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
}

static void test_button_tilt_and_sensor_fault(void)
{
	test_tilt_in_drive();
	fake_rte.faultStored = TRUE;
	fake_rte.monitor.tilt = FALSE;
	fake_rte.cmd.mode = RTE_DRIVEMODE_STOP;
	fake_rte.cmd.speedPct = 0;
	run(5u);
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_READY, fake_rte.outSafety);
	fake_rte.faultActive[RTE_FAULT_IMU] = TRUE;
	run(1u);
	fake_rte.faultActive[RTE_FAULT_IMU] = FALSE;
	run(5u);
	press_release();
	TEST_ASSERT_EQUAL_UINT8(RTE_SAFETY_FAULT, fake_rte.outSafety);
}

int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_init_to_ready);
	RUN_TEST(test_init_sensor_fault);
	RUN_TEST(test_no_drive_without_heartbeat);
	RUN_TEST(test_heartbeat_boundary);
	RUN_TEST(test_no_heartbeat_at_boot_is_not_fault);
	RUN_TEST(test_obstacle_boundary);
	RUN_TEST(test_no_release_before_cause_cleared);
	RUN_TEST(test_obstacle_clear_needs_time);
	RUN_TEST(test_no_auto_restart);
	RUN_TEST(test_estop_release_and_resume);
	RUN_TEST(test_heartbeat_recovery);
	RUN_TEST(test_stop_request);
	RUN_TEST(test_command_timeout);
	RUN_TEST(test_ultrasonic_fault);
	RUN_TEST(test_tilt_in_drive);
	RUN_TEST(test_fault_requires_clear);
	RUN_TEST(test_manual_recovery_requires_new_command);
	RUN_TEST(test_button_edges_and_fresh_stop);
	RUN_TEST(test_button_rejects_unsafe_inputs);
	RUN_TEST(test_button_cancel_on_interruption);
	RUN_TEST(test_button_tilt_and_sensor_fault);
	return UNITY_END();
}
