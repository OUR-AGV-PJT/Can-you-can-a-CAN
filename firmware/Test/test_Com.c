/* Com 단위 시험: 가짜 Can·가짜 시계로 수신 해석, 범위 처리, 카운터, 주기 송신 확인 */
#include "unity.h"
#include "Com.h"
#include "Com_Cbk.h"
#include "Mcal_Can.h"
#include "control.h"
#include "Dem.h"

#define FAKE_TX_MAX			(256u)	// 기록할 송신 프레임 수
#define FAKE_MAILBOX_COUNT	(3u)	// bxCAN 송신 메일박스 수
#define FAKE_MAILBOX_NO_LIMIT	(255u)	// 메일박스 제한 없음

static uint32 fake_nowMs;		// 가짜 시계

// fake_txId[i], fake_txData[i], fake_txMs[i] : i번째로 송신된 프레임의 ID, 데이터, 송신 시각
static Can_IdType fake_txId[FAKE_TX_MAX];
static uint8 fake_txData[FAKE_TX_MAX][CAN_DATA_LENGTH_MAX];
static uint32 fake_txMs[FAKE_TX_MAX];

static uint32 fake_txCount;		// 송신된 프레임 수
static uint8 fake_mailboxFree;	// 비어 있는 송신 메일박스 수


/* 가짜 Gpt */
uint32 Gpt_GetTickMs(void)
{
	return fake_nowMs;
}


/* 가짜 Can_Write: 빈 메일박스가 없으면 실패, 있으면 보낸 프레임을 기록 */
Std_ReturnType Can_Write(const Can_PduType *pdu)
{
	uint8 i;

	if (fake_mailboxFree == 0u) {
		return E_NOT_OK;
	}
	if (fake_mailboxFree != FAKE_MAILBOX_NO_LIMIT) {
		fake_mailboxFree--;
	}
	if (fake_txCount < FAKE_TX_MAX) {
		fake_txId[fake_txCount] = pdu->id;
		fake_txMs[fake_txCount] = fake_nowMs;
		for (i = 0u; i < pdu->length; i++) {
			fake_txData[fake_txCount][i] = pdu->sdu[i];
		}
	}
	fake_txCount++;
	return E_OK;
}


/* 가짜 Can_IsBusOff: 항상 정상 */
boolean Can_IsBusOff(void)
{
	return FALSE;
}


/* 가짜 Dem: 보고만 받음 */
Std_ReturnType Dem_ReportEventStatus(Dem_EventIdType eventId, Dem_EventStatusType status)
{
	COMPILER_UNUSED(eventId);
	COMPILER_UNUSED(status);
	return E_OK;
}


/* DRIVE_CMD 한 프레임을 포장해 수신 알림으로 넣음 */
static void feed_drive_cmd(sint8 speed, sint8 steering, uint8 mode, uint8 counter)
{
	struct control_drive_cmd_t msg = { speed, steering, mode, counter };
	uint8 buf[CAN_DATA_LENGTH_MAX];

	(void)control_drive_cmd_pack(buf, &msg, sizeof(buf));
	Com_RxIndication(CONTROL_DRIVE_CMD_FRAME_ID, buf, CONTROL_DRIVE_CMD_LENGTH);
}


/* 하트비트 한 프레임을 넣음 */
static void feed_heartbeat(uint8 counter, uint8 state)
{
	struct control_jetson_heartbeat_t msg = { counter, state };
	uint8 buf[CAN_DATA_LENGTH_MAX];

	(void)control_jetson_heartbeat_pack(buf, &msg, sizeof(buf));
	Com_RxIndication(CONTROL_JETSON_HEARTBEAT_FRAME_ID, buf, CONTROL_JETSON_HEARTBEAT_LENGTH);
}


/* id 프레임이 몇 번 송신됐는지 셈 */
static uint32 count_tx(Can_IdType id)
{
	uint32 i;
	uint32 n = 0u;

	for (i = 0u; (i < fake_txCount) && (i < FAKE_TX_MAX); i++) {
		if (fake_txId[i] == id) {
			n++;
		}
	}
	return n;
}


/* 10ms 송신 주기 n번: 호출 사이에 메일박스가 모두 비워져 매번 mailboxes개를 쓸 수 있음 */
static void run_tx(uint32 n, uint8 mailboxes)
{
	uint32 i;

	for (i = 0u; i < n; i++) {
		fake_mailboxFree = mailboxes;
		Com_MainFunctionTx();
		fake_nowMs += 10u;
	}
}


/* id 프레임이 count번, 매번 정확히 periodMs 간격으로 송신됐는지 확인 */
static void assert_tx_period(Can_IdType id, uint32 count, uint32 periodMs)
{
	uint32 lastMs = 0u;
	uint32 n = 0u;
	uint32 i;

	TEST_ASSERT_TRUE(fake_txCount <= FAKE_TX_MAX);
	for (i = 0u; i < fake_txCount; i++) {
		if (fake_txId[i] == id) {
			if (n > 0u) {
				TEST_ASSERT_EQUAL_UINT32(periodMs, fake_txMs[i] - lastMs);
			}
			lastMs = fake_txMs[i];
			n++;
		}
	}
	TEST_ASSERT_EQUAL_UINT32(count, n);
}


void setUp(void)
{
	fake_nowMs = 0u;
	fake_txCount = 0u;
	fake_mailboxFree = FAKE_MAILBOX_NO_LIMIT;
	Com_Init();
}


void tearDown(void)
{
}


/* 받기 전에는 E_NOT_OK */
static void test_nothing_received_returns_not_ok(void)
{
	Com_DriveCmdType cmd;
	uint32 age;

	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Com_GetDriveCmd(&cmd));
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Com_GetHeartbeatAgeMs(&age));
}


/* DRIVE_CMD를 받으면 값이 그대로 나옴 */
static void test_drive_cmd_is_decoded(void)
{
	Com_DriveCmdType cmd;

	feed_drive_cmd(50, -20, 2u, 7u);
	Com_MainFunctionRx();

	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetDriveCmd(&cmd));
	TEST_ASSERT_EQUAL_INT8(50, cmd.targetSpeedPct);
	TEST_ASSERT_EQUAL_INT8(-20, cmd.steeringPct);
	TEST_ASSERT_EQUAL_UINT8(2u, cmd.driveMode);
}


/* ±100 %를 넘는 출력은 잘리고, 정의 안 된 모드는 STOP */
static void test_out_of_range_is_made_safe(void)
{
	Com_DriveCmdType cmd;

	feed_drive_cmd(127, -128, 9u, 0u);
	Com_MainFunctionRx();

	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetDriveCmd(&cmd));
	TEST_ASSERT_EQUAL_INT8(100, cmd.targetSpeedPct);
	TEST_ASSERT_EQUAL_INT8(-100, cmd.steeringPct);
	TEST_ASSERT_EQUAL_UINT8(0u, cmd.driveMode);
}


/* 하트비트 경과 시간은 마지막 수신부터 셈 */
static void test_heartbeat_age(void)
{
	uint32 age;
	uint8 state;

	fake_nowMs = 1000u;
	feed_heartbeat(0u, 1u);
	Com_MainFunctionRx();
	fake_nowMs = 1199u;

	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetHeartbeatAgeMs(&age));
	TEST_ASSERT_EQUAL_UINT32(199u, age);
	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetJetsonState(&state));
	TEST_ASSERT_EQUAL_UINT8(1u, state);
}


/* 카운터가 15 → 0으로 넘어가는 것은 정상, 건너뛰면 오류 */
static void test_rolling_counter_check(void)
{
	feed_heartbeat(14u, 1u);
	feed_heartbeat(15u, 1u);
	feed_heartbeat(0u, 1u);
	Com_MainFunctionRx();
	TEST_ASSERT_EQUAL_UINT32(0u, Com_GetCounterErrorCount());

	feed_heartbeat(2u, 1u);
	Com_MainFunctionRx();
	TEST_ASSERT_EQUAL_UINT32(1u, Com_GetCounterErrorCount());
}


/* 같은 카운터가 반복되면 새 하트비트로 인정하지 않음 (송신 쪽 멈춤) */
static void test_repeated_counter_is_stale(void)
{
	uint32 age;

	fake_nowMs = 1000u;
	feed_heartbeat(5u, 1u);
	Com_MainFunctionRx();
	fake_nowMs = 1150u;
	feed_heartbeat(5u, 1u);
	Com_MainFunctionRx();
	fake_nowMs = 1200u;

	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetHeartbeatAgeMs(&age));
	TEST_ASSERT_EQUAL_UINT32(200u, age);
	TEST_ASSERT_EQUAL_UINT32(1u, Com_GetCounterErrorCount());
}


/* 주행 명령 경과 시간 */
static void test_drive_cmd_age(void)
{
	uint32 age;

	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Com_GetDriveCmdAgeMs(&age));
	fake_nowMs = 500u;
	feed_drive_cmd(10, 0, 2u, 0u);
	Com_MainFunctionRx();
	fake_nowMs = 650u;
	TEST_ASSERT_EQUAL_UINT8(E_OK, Com_GetDriveCmdAgeMs(&age));
	TEST_ASSERT_EQUAL_UINT32(150u, age);
}


/* 대기열이 가득 차면 넘친 프레임 수를 셈 */
static void test_rx_queue_overflow(void)
{
	uint8 i;

	for (i = 0u; i < 20u; i++) {
		feed_heartbeat((uint8)(i & 0x0Fu), 1u);
	}
	TEST_ASSERT_TRUE(Com_GetRxOverflowCount() > 0u);
}


/* 100ms 동안 주기대로 송신: ESTOP 10ms, MOTOR 20ms, SENSOR 50ms, ECU 100ms */
static void test_tx_periods(void)
{
	uint8 i;

	for (i = 0u; i < 10u; i++) {
		Com_MainFunctionTx();
	}
	TEST_ASSERT_EQUAL_UINT32(10u, count_tx(CONTROL_ESTOP_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT32(5u, count_tx(CONTROL_MOTOR_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT32(2u, count_tx(CONTROL_SENSOR_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT32(1u, count_tx(CONTROL_ECU_STATUS_FRAME_ID));
}


/* 송신 값과 롤링 카운터가 프레임에 실림 */
static void test_tx_values_and_counter(void)
{
	struct control_estop_status_t first;
	struct control_estop_status_t second;

	Com_SetEstopStatus(TRUE, 2u);
	Com_MainFunctionTx();
	Com_MainFunctionTx();

	(void)control_estop_status_unpack(&first, fake_txData[0], CONTROL_ESTOP_STATUS_LENGTH);
	TEST_ASSERT_EQUAL_UINT8(1u, first.estop_active);
	TEST_ASSERT_EQUAL_UINT8(2u, first.estop_cause);
	TEST_ASSERT_EQUAL_UINT8(0u, first.estop_counter);

	/* 두 번째 ESTOP 프레임 찾기 (첫 호출에는 다른 메시지도 함께 나감) */
	(void)control_estop_status_unpack(&second, fake_txData[4], CONTROL_ESTOP_STATUS_LENGTH);
	TEST_ASSERT_EQUAL_UINT16(CONTROL_ESTOP_STATUS_FRAME_ID, fake_txId[4]);
	TEST_ASSERT_EQUAL_UINT8(1u, second.estop_counter);
}


/* 메일박스 3개: 네 메시지가 겹치는 100ms마다 밀린 ECU_STATUS가 다음 10ms에 나가고, 모든 주기는 그대로 */
static void test_tx_three_mailboxes_keep_periods(void)
{
	struct control_ecu_status_t ecu;
	uint8 expected = 0u;
	uint32 i;

	run_tx(100u, FAKE_MAILBOX_COUNT);

	assert_tx_period(CONTROL_ESTOP_STATUS_FRAME_ID, 100u, 10u);
	assert_tx_period(CONTROL_MOTOR_STATUS_FRAME_ID, 50u, 20u);
	assert_tx_period(CONTROL_SENSOR_STATUS_FRAME_ID, 20u, 50u);
	assert_tx_period(CONTROL_ECU_STATUS_FRAME_ID, 10u, 100u);

	/* 실패한 시도에서는 롤링 카운터가 오르지 않아 받는 쪽에서 0부터 1씩 늘어남 */
	for (i = 0u; i < fake_txCount; i++) {
		if (fake_txId[i] == CONTROL_ECU_STATUS_FRAME_ID) {
			(void)control_ecu_status_unpack(&ecu, fake_txData[i], CONTROL_ECU_STATUS_LENGTH);
			TEST_ASSERT_EQUAL_UINT8(expected, ecu.ecu_counter);
			expected++;
		}
	}
}


/* 메일박스가 오래 막혀도 밀린 메시지는 한 개만 남고, 풀리면 그때의 최신 값으로 나감 */
static void test_tx_retry_sends_latest_once(void)
{
	struct control_ecu_status_t ecu;

	Com_SetEcuState(1u);
	run_tx(25u, 0u);
	TEST_ASSERT_EQUAL_UINT32(0u, fake_txCount);

	/* 250ms에 풀림: 첫 호출에 앞의 세 메시지, 다음 호출에 ESTOP과 ECU_STATUS */
	Com_SetEcuState(2u);
	run_tx(2u, FAKE_MAILBOX_COUNT);
	TEST_ASSERT_EQUAL_UINT32(2u, count_tx(CONTROL_ESTOP_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT32(1u, count_tx(CONTROL_SENSOR_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT32(1u, count_tx(CONTROL_ECU_STATUS_FRAME_ID));
	TEST_ASSERT_EQUAL_UINT16(CONTROL_ECU_STATUS_FRAME_ID, fake_txId[fake_txCount - 1u]);
	(void)control_ecu_status_unpack(&ecu, fake_txData[fake_txCount - 1u], CONTROL_ECU_STATUS_LENGTH);
	TEST_ASSERT_EQUAL_UINT8(2u, ecu.ecu_state);
	TEST_ASSERT_EQUAL_UINT8(0u, ecu.ecu_counter);

	/* 밀렸던 만큼 몰아서 나가지 않음 (300ms 예정분이 나가기 전까지 추가 송신 없음) */
	run_tx(3u, FAKE_MAILBOX_COUNT);
	TEST_ASSERT_EQUAL_UINT32(1u, count_tx(CONTROL_ECU_STATUS_FRAME_ID));
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_nothing_received_returns_not_ok);
	RUN_TEST(test_drive_cmd_is_decoded);
	RUN_TEST(test_out_of_range_is_made_safe);
	RUN_TEST(test_heartbeat_age);
	RUN_TEST(test_rolling_counter_check);
	RUN_TEST(test_repeated_counter_is_stale);
	RUN_TEST(test_drive_cmd_age);
	RUN_TEST(test_rx_queue_overflow);
	RUN_TEST(test_tx_periods);
	RUN_TEST(test_tx_values_and_counter);
	RUN_TEST(test_tx_three_mailboxes_keep_periods);
	RUN_TEST(test_tx_retry_sends_latest_once);
	return UNITY_END();
}
