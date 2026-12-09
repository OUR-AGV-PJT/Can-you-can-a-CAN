/* DBC 생성 C 코드 시험: Python cantools 인코딩 결과(codec_vectors.h)와 바이트가 같은지 확인 (#46) */
#include "unity.h"
#include "control.h"
#include "codec_vectors.h"

#define BUF_SIZE	(8u)	// CAN 최대 데이터 길이


/* C로 포장한 바이트가 Python 결과와 같은지 비교 */
static void assert_bytes(const uint8_t *expected, const uint8_t *actual, int length)
{
	TEST_ASSERT_TRUE(length > 0);
	TEST_ASSERT_EQUAL_HEX8_ARRAY(expected, actual, length);
}


/* ESTOP_STATUS 포장 */
static void test_estop_status_pack(void)
{
	const uint8_t v0[] = VEC_ESTOP_STATUS_0;
	const uint8_t v1[] = VEC_ESTOP_STATUS_1;
	struct control_estop_status_t m0 = { 0u, 0u, 0u };
	struct control_estop_status_t m1 = { 1u, 5u, 15u };
	uint8_t buf[BUF_SIZE];

	assert_bytes(v0, buf, control_estop_status_pack(buf, &m0, sizeof(buf)));
	assert_bytes(v1, buf, control_estop_status_pack(buf, &m1, sizeof(buf)));
}


/* JETSON_HEARTBEAT 해석 */
static void test_jetson_heartbeat_unpack(void)
{
	const uint8_t v1[] = VEC_JETSON_HEARTBEAT_1;
	struct control_jetson_heartbeat_t m;

	TEST_ASSERT_EQUAL_INT(0, control_jetson_heartbeat_unpack(&m, v1, sizeof(v1)));
	TEST_ASSERT_EQUAL_UINT8(15u, m.hb_counter);
	TEST_ASSERT_EQUAL_UINT8(3u, m.jetson_state);
}


/* DRIVE_CMD 해석 (부호 있는 값 포함) */
static void test_drive_cmd_unpack(void)
{
	const uint8_t v0[] = VEC_DRIVE_CMD_0;
	const uint8_t v1[] = VEC_DRIVE_CMD_1;
	struct control_drive_cmd_t m;

	TEST_ASSERT_EQUAL_INT(0, control_drive_cmd_unpack(&m, v0, sizeof(v0)));
	TEST_ASSERT_EQUAL_INT8(50, m.target_speed);
	TEST_ASSERT_EQUAL_INT8(-20, m.steering);
	TEST_ASSERT_EQUAL_UINT8(2u, m.drive_mode);
	TEST_ASSERT_EQUAL_UINT8(7u, m.drive_counter);

	TEST_ASSERT_EQUAL_INT(0, control_drive_cmd_unpack(&m, v1, sizeof(v1)));
	TEST_ASSERT_EQUAL_INT8(-100, m.target_speed);
	TEST_ASSERT_EQUAL_INT8(100, m.steering);
	TEST_ASSERT_EQUAL_UINT8(3u, m.drive_mode);
	TEST_ASSERT_EQUAL_UINT8(15u, m.drive_counter);
}


/* STOP_REQUEST 해석 */
static void test_stop_request_unpack(void)
{
	const uint8_t v0[] = VEC_STOP_REQUEST_0;
	struct control_stop_request_t m;

	TEST_ASSERT_EQUAL_INT(0, control_stop_request_unpack(&m, v0, sizeof(v0)));
	TEST_ASSERT_EQUAL_UINT8(1u, m.stop_request);
	TEST_ASSERT_EQUAL_UINT8(3u, m.stop_reason);
	TEST_ASSERT_EQUAL_UINT8(9u, m.stop_counter);
}


/* MOTOR_STATUS 포장 */
static void test_motor_status_pack(void)
{
	const uint8_t v0[] = VEC_MOTOR_STATUS_0;
	struct control_motor_status_t m = { -100, 100, 15u };
	uint8_t buf[BUF_SIZE];

	assert_bytes(v0, buf, control_motor_status_pack(buf, &m, sizeof(buf)));
}


/* SENSOR_STATUS 포장 (0.1 deg 단위 원시값: -180.0 → -1800) */
static void test_sensor_status_pack(void)
{
	const uint8_t v0[] = VEC_SENSOR_STATUS_0;
	const uint8_t v1[] = VEC_SENSOR_STATUS_1;
	struct control_sensor_status_t m0 = { 4000u, -1800, 1800, 1u };
	struct control_sensor_status_t m1 = { 123u, 123, -1, 0u };
	uint8_t buf[BUF_SIZE];

	assert_bytes(v0, buf, control_sensor_status_pack(buf, &m0, sizeof(buf)));
	assert_bytes(v1, buf, control_sensor_status_pack(buf, &m1, sizeof(buf)));
}


/* ECU_STATUS 포장 */
static void test_ecu_status_pack(void)
{
	const uint8_t v0[] = VEC_ECU_STATUS_0;
	struct control_ecu_status_t m = { 3u, 15u, 255u };
	uint8_t buf[BUF_SIZE];

	assert_bytes(v0, buf, control_ecu_status_pack(buf, &m, sizeof(buf)));
}


/* LOG_DATA 포장 (8바이트 전체) */
static void test_log_data_pack(void)
{
	const uint8_t v0[] = VEC_LOG_DATA_0;
	struct control_log_data_t m;
	uint8_t buf[BUF_SIZE];

	(void)control_log_data_init(&m);
	m.log_seq = 255u;
	m.log_age = 65535u;
	m.log_motor_left = -100;
	m.log_motor_right = 100;
	m.log_front_distance = 4000u;
	m.log_estop_active = 1u;
	m.log_hb_lost = 1u;
	m.log_last = 1u;
	assert_bytes(v0, buf, control_log_data_pack(buf, &m, sizeof(buf)));
}


void setUp(void)
{
}


void tearDown(void)
{
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_estop_status_pack);
	RUN_TEST(test_jetson_heartbeat_unpack);
	RUN_TEST(test_drive_cmd_unpack);
	RUN_TEST(test_stop_request_unpack);
	RUN_TEST(test_motor_status_pack);
	RUN_TEST(test_sensor_status_pack);
	RUN_TEST(test_ecu_status_pack);
	RUN_TEST(test_log_data_pack);
	return UNITY_END();
}
