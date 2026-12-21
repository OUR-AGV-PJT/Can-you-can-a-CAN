/* Dcm 단위 시험: 프레임 검사(CRC·길이·순번), UDS 응답, 삭제 조건 (#58), 한 주기 수신 상한 (#12) */
#include "unity.h"
#include "Dcm.h"
#include "Dcm_Cfg.h"
#include "Dem.h"
#include "Mcal_Uart.h"
#include "IoHwAb.h"
#include "Com.h"

#define FAKE_BUF_SIZE	(256u)

// fake_rx[i] : Dcm이 Uart_Read로 받을 바이트
static uint8 fake_rx[FAKE_BUF_SIZE];

// fake_tx[i] : Dcm이 Uart_Write로 보낸 바이트
static uint8 fake_tx[FAKE_BUF_SIZE];

static uint16 fake_rxLen;
static uint16 fake_rxPos;
static uint16 fake_txLen;
static uint32 fake_txCalls;
static uint32 fake_nowMs;
static boolean fake_motorStopped;


/* 가짜 Gpt·Uart·IoHwAb·Com */
uint32 Gpt_GetTickMs(void)
{
	return fake_nowMs;
}


uint16 Uart_Read(uint8 *data, uint16 maxLength)
{
	uint16 n = 0u;

	while ((n < maxLength) && (fake_rxPos < fake_rxLen)) {
		data[n] = fake_rx[fake_rxPos];
		n++;
		fake_rxPos++;
	}
	return n;
}


Std_ReturnType Uart_Write(const uint8 *data, uint16 length)
{
	uint16 i;

	for (i = 0u; (i < length) && (i < FAKE_BUF_SIZE); i++) {
		fake_tx[i] = data[i];
	}
	fake_txLen = length;
	fake_txCalls++;
	return E_OK;
}


boolean IoHwAb_IsMotorStopped(void)
{
	return fake_motorStopped;
}


void Com_SetActiveDtcCount(uint8 count)
{
	COMPILER_UNUSED(count);
}


/* 고장 기록 스냅샷용: 거리 350mm, IMU 없음, 하트비트 205ms */
Std_ReturnType IoHwAb_GetFrontDistanceMm(uint16 *distanceMm)
{
	*distanceMm = 350u;
	return E_OK;
}


Std_ReturnType IoHwAb_GetImuData(IoHwAb_ImuDataType *data)
{
	COMPILER_UNUSED(data);
	return E_NOT_OK;
}


Std_ReturnType Com_GetHeartbeatAgeMs(uint32 *ageMs)
{
	*ageMs = 205u;
	return E_OK;
}


/* 요청 데이터를 프레임으로 만들어 수신 버퍼 끝에 붙임 (crcXor로 일부러 손상 가능) */
static void push_request(uint8 seq, const uint8 *data, uint8 length, uint16 crcXor)
{
	uint8 head[70];
	uint16 crc;
	uint8 i;

	head[0] = length;
	head[1] = seq;
	for (i = 0u; i < length; i++) {
		head[2u + i] = data[i];
	}
	crc = (uint16)(Dcm_Crc16(head, (uint16)(length + 2u)) ^ crcXor);
	fake_rx[fake_rxLen++] = 0xA5u;
	for (i = 0u; i < (uint8)(length + 2u); i++) {
		fake_rx[fake_rxLen++] = head[i];
	}
	fake_rx[fake_rxLen++] = (uint8)(crc >> 8);
	fake_rx[fake_rxLen++] = (uint8)(crc & 0xFFu);
}


/* 보낸 응답 프레임의 CRC가 맞는지 확인하고 데이터 시작 위치 반환 */
static const uint8 *response_data(void)
{
	uint16 crc;
	uint8 len = fake_tx[1];

	TEST_ASSERT_EQUAL_HEX8(0xA5u, fake_tx[0]);
	crc = Dcm_Crc16(&fake_tx[1], (uint16)(len + 2u));
	TEST_ASSERT_EQUAL_HEX8((uint8)(crc >> 8), fake_tx[3u + len]);
	TEST_ASSERT_EQUAL_HEX8((uint8)(crc & 0xFFu), fake_tx[4u + len]);
	return &fake_tx[3];
}


void setUp(void)
{
	fake_rxLen = 0u;
	fake_rxPos = 0u;
	fake_txLen = 0u;
	fake_txCalls = 0u;
	fake_nowMs = 0u;
	fake_motorStopped = TRUE;
	Dem_Init();
	Dcm_Init();
}


void tearDown(void)
{
}


/* CRC-16/CCITT-FALSE 표준 확인값: "123456789" → 0x29B1 */
static void test_crc_check_value(void)
{
	const uint8 s[9] = { '1', '2', '3', '4', '5', '6', '7', '8', '9' };

	TEST_ASSERT_EQUAL_HEX16(0x29B1u, Dcm_Crc16(s, 9u));
}


/* TesterPresent → 7E 00, 응답 SEQ는 요청과 같음 */
static void test_tester_present(void)
{
	const uint8 req[2] = { 0x3Eu, 0x00u };
	const uint8 *resp;

	push_request(7u, req, 2u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_UINT8(7u, fake_tx[2]);
	TEST_ASSERT_EQUAL_HEX8(0x7Eu, resp[0]);
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[1]);
}


/* 고장코드 목록: 59 02 09 C1 00 00 09 */
static void test_read_dtc_list(void)
{
	const uint8 req[3] = { 0x19u, 0x02u, 0xFFu };
	const uint8 *resp;

	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_FAILED);
	push_request(1u, req, 3u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_UINT8(7u, fake_tx[1]);
	TEST_ASSERT_EQUAL_HEX8(0x59u, resp[0]);
	TEST_ASSERT_EQUAL_HEX8(0x02u, resp[1]);
	TEST_ASSERT_EQUAL_HEX8(0x09u, resp[2]);
	TEST_ASSERT_EQUAL_HEX8(0xC1u, resp[3]);
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[4]);
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[5]);
	TEST_ASSERT_EQUAL_HEX8(0x09u, resp[6]);
}


/* 고장코드 개수: 59 01 09 01 00 02 */
static void test_read_dtc_count(void)
{
	const uint8 req[3] = { 0x19u, 0x01u, 0xFFu };
	const uint8 *resp;

	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_IMU_FAULT, DEM_EVENT_STATUS_FAILED);
	push_request(2u, req, 3u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_HEX8(0x59u, resp[0]);
	TEST_ASSERT_EQUAL_HEX8(0x01u, resp[3]);
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[4]);
	TEST_ASSERT_EQUAL_HEX8(0x02u, resp[5]);
}


/* CRC가 틀린 프레임은 응답 없이 버림 */
static void test_bad_crc_ignored(void)
{
	const uint8 req[2] = { 0x3Eu, 0x00u };

	push_request(3u, req, 2u, 0x0001u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT32(0u, fake_txCalls);
}


/* 같은 SEQ·같은 내용 재요청은 다시 실행하지 않고 직전 응답을 그대로 재전송 */
static void test_duplicate_seq_not_executed(void)
{
	const uint8 clr[4] = { 0x14u, 0xFFu, 0xFFu, 0xFFu };

	push_request(9u, clr, 4u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x54u, response_data()[0]);

	/* 삭제 뒤 새 고장이 생겼어도 같은 SEQ 재요청이면 지우지 않음 */
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_PASSED);
	push_request(9u, clr, 4u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT32(2u, fake_txCalls);
	TEST_ASSERT_TRUE(Dem_HasStoredDtc());
}


/* SEQ가 같아도 요청 내용이 다르면 새 요청으로 실행 */
static void test_same_seq_different_request(void)
{
	const uint8 read[3] = { 0x19u, 0x02u, 0xFFu };
	const uint8 clr[4] = { 0x14u, 0xFFu, 0xFFu, 0xFFu };

	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_PASSED);
	push_request(8u, read, 3u, 0u);
	Dcm_MainFunction();
	push_request(8u, clr, 4u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x54u, response_data()[0]);
	TEST_ASSERT_FALSE(Dem_HasStoredDtc());
}


/* 삭제 조건: 모터가 돌고 있거나 고장 중이면 7F 14 22 */
static void test_clear_conditions(void)
{
	const uint8 clr[4] = { 0x14u, 0xFFu, 0xFFu, 0xFFu };
	const uint8 *resp;

	fake_motorStopped = FALSE;
	push_request(1u, clr, 4u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_HEX8(0x7Fu, resp[0]);
	TEST_ASSERT_EQUAL_HEX8(0x14u, resp[1]);
	TEST_ASSERT_EQUAL_HEX8(0x22u, resp[2]);

	fake_motorStopped = TRUE;
	(void)Dem_ReportEventStatus(DEM_EVENT_IMU_FAULT, DEM_EVENT_STATUS_FAILED);
	push_request(2u, clr, 4u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x22u, response_data()[2]);
}


/* 지원 안 하는 서비스 7F xx 11, 하위 기능 7F 19 12, 길이 오류 7F 3E 13 */
static void test_negative_responses(void)
{
	const uint8 unknown[1] = { 0x22u };
	const uint8 badSub[3] = { 0x19u, 0x0Au, 0xFFu };
	const uint8 badLen[1] = { 0x3Eu };

	push_request(1u, unknown, 1u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x11u, response_data()[2]);

	push_request(2u, badSub, 3u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x12u, response_data()[2]);

	push_request(3u, badLen, 1u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_HEX8(0x13u, response_data()[2]);
}


/* 프레임이 두 번에 나눠 와도 합쳐서 처리 (BLE 20바이트 분할) */
static void test_split_frame(void)
{
	const uint8 req[2] = { 0x3Eu, 0x00u };

	push_request(4u, req, 2u, 0u);
	fake_rxLen = 3u;				// 앞 3바이트만 먼저 도착
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT32(0u, fake_txCalls);
	fake_rxLen = 7u;				// 나머지 도착
	fake_nowMs = 100u;
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT32(1u, fake_txCalls);
}


/* 프레임 중간에 500ms 끊기면 버리고 새 프레임을 받음 */
static void test_frame_timeout(void)
{
	const uint8 req[2] = { 0x3Eu, 0x00u };

	push_request(5u, req, 2u, 0u);
	fake_rxLen = 3u;
	Dcm_MainFunction();
	fake_nowMs = 600u;
	fake_rxLen = 7u;
	fake_rxPos = 7u;				// 첫 프레임의 남은 바이트는 끝내 오지 않음
	push_request(6u, req, 2u, 0u);
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT32(1u, fake_txCalls);
	TEST_ASSERT_EQUAL_UINT8(6u, fake_tx[2]);
}


/* 0xBA 고장 기록 읽기: 한 번에 3줄, 다음 순번으로 이어 읽기 */
static void test_read_fault_log(void)
{
	const uint8 req1[3] = { 0xBAu, 0x00u, 0x00u };
	const uint8 req2[3] = { 0xBAu, 0x00u, 0x04u };
	const uint8 *resp;
	uint8 i;

	fake_nowMs = 0x01020304u;
	for (i = 0u; i < 4u; i++) {
		(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, ((i % 2u) == 0u) ? DEM_EVENT_STATUS_FAILED : DEM_EVENT_STATUS_PASSED);
	}
	push_request(1u, req1, 3u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_UINT8(64u, fake_tx[1]);			// 머리 4 + 3줄 x 20
	TEST_ASSERT_EQUAL_HEX8(0xFAu, resp[0]);
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[1]);
	TEST_ASSERT_EQUAL_HEX8(0x04u, resp[2]);			// 다음 순번 4
	TEST_ASSERT_EQUAL_UINT8(3u, resp[3]);
	TEST_ASSERT_EQUAL_HEX8(0x01u, resp[5]);			// 첫 줄 순번 1
	TEST_ASSERT_EQUAL_HEX8(0x01u, resp[6]);			// 시각 0x01020304
	TEST_ASSERT_EQUAL_HEX8(0x04u, resp[9]);
	TEST_ASSERT_EQUAL_HEX8(0xC1u, resp[10]);			// U0100
	TEST_ASSERT_EQUAL_HEX8(0x01u, resp[13]);			// 발생
	TEST_ASSERT_EQUAL_HEX8(0x01u, resp[14]);			// 거리 350 = 0x015E
	TEST_ASSERT_EQUAL_HEX8(0x5Eu, resp[15]);
	TEST_ASSERT_EQUAL_HEX8(0x7Fu, resp[16]);			// 롤 없음 0x7FFF
	TEST_ASSERT_EQUAL_HEX8(0xFFu, resp[20]);			// 가속도 없음 0xFFFF
	TEST_ASSERT_EQUAL_HEX8(0xCDu, resp[23]);			// 하트비트 205
	TEST_ASSERT_EQUAL_HEX8(0x00u, resp[33]);			// 둘째 줄: 해소

	push_request(2u, req2, 3u, 0u);
	Dcm_MainFunction();
	resp = response_data();
	TEST_ASSERT_EQUAL_UINT8(24u, fake_tx[1]);
	TEST_ASSERT_EQUAL_UINT8(1u, resp[3]);
	TEST_ASSERT_EQUAL_HEX8(0x05u, resp[2]);			// 다음 순번 5
}


/* 진단 요청이 몰려도 한 주기에 DCM_RX_READ_MAX(64)바이트만 꺼내 처리하고 나머지는 다음 주기로 넘김 (#12)
 * → 100ms 태스크 한 번의 처리량이 정해져 있어 10ms 제어 주기를 막지 않음 */
static void test_rx_read_limit_per_cycle(void)
{
	const uint8 req[2] = { 0x3Eu, 0x00u };
	uint8 i;

	/* TesterPresent 프레임(7바이트) 20개 = 140바이트가 한꺼번에 도착 */
	for (i = 0u; i < 20u; i++) {
		push_request(i, req, 2u, 0u);
	}
	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT16(DCM_RX_READ_MAX, fake_rxPos);		// 64바이트만 꺼냄
	TEST_ASSERT_EQUAL_UINT32(9u, fake_txCalls);					// 완성된 프레임 9개(63바이트)만 처리

	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT16(2u * DCM_RX_READ_MAX, fake_rxPos);
	TEST_ASSERT_EQUAL_UINT32(18u, fake_txCalls);				// 10번째 프레임의 남은 6바이트 + 8개

	Dcm_MainFunction();
	TEST_ASSERT_EQUAL_UINT16(140u, fake_rxPos);
	TEST_ASSERT_EQUAL_UINT32(20u, fake_txCalls);				// 남은 12바이트로 2개, 빠진 요청 없음
	TEST_ASSERT_EQUAL_UINT8(19u, fake_tx[2]);					// 마지막 응답 순번
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_crc_check_value);
	RUN_TEST(test_tester_present);
	RUN_TEST(test_read_dtc_list);
	RUN_TEST(test_read_dtc_count);
	RUN_TEST(test_bad_crc_ignored);
	RUN_TEST(test_duplicate_seq_not_executed);
	RUN_TEST(test_same_seq_different_request);
	RUN_TEST(test_clear_conditions);
	RUN_TEST(test_negative_responses);
	RUN_TEST(test_split_frame);
	RUN_TEST(test_frame_timeout);
	RUN_TEST(test_read_fault_log);
	RUN_TEST(test_rx_read_limit_per_cycle);
	return UNITY_END();
}
