/* Dem 단위 시험: 상태 비트, 발생 횟수, 활성 개수, 목록 조회, 삭제 조건 (#57) */
#include "unity.h"
#include "Dem.h"

static uint8 fake_activeCountSent;	// Com_SetActiveDtcCount로 보낸 값


/* 가짜 Com: ECU_STATUS로 보낼 활성 개수 기록 */
void Com_SetActiveDtcCount(uint8 count)
{
	fake_activeCountSent = count;
}


void setUp(void)
{
	fake_activeCountSent = 0xFFu;
	Dem_Init();
}


void tearDown(void)
{
}


/* 고장 → testFailed·confirmed, 해소 → confirmed만 남음 */
static void test_status_bits(void)
{
	Dem_DtcRecordType rec;
	uint8 idx = 0u;

	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_FAILED);
	TEST_ASSERT_TRUE(Dem_IsEventFailed(DEM_EVENT_HB_TIMEOUT));
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetNextDtc(0xFFu, &idx, &rec));
	TEST_ASSERT_EQUAL_HEX32(0xC10000u, rec.dtc);
	TEST_ASSERT_EQUAL_HEX8(0x09u, rec.status);

	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_PASSED);
	idx = 0u;
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetNextDtc(0xFFu, &idx, &rec));
	TEST_ASSERT_EQUAL_HEX8(0x08u, rec.status);
	TEST_ASSERT_FALSE(Dem_IsEventFailed(DEM_EVENT_HB_TIMEOUT));
	TEST_ASSERT_TRUE(Dem_HasStoredDtc());
}


/* 발생 횟수는 정상 → 고장 전환마다 1 증가 (고장 반복 보고는 세지 않음) */
static void test_occurrence_counter(void)
{
	Dem_DtcRecordType rec;
	uint8 idx = 0u;

	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_PASSED);
	(void)Dem_ReportEventStatus(DEM_EVENT_TILT, DEM_EVENT_STATUS_FAILED);
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetNextDtc(0xFFu, &idx, &rec));
	TEST_ASSERT_EQUAL_UINT8(2u, rec.occurrence);
}


/* 활성 개수가 MainFunction에서 ECU_STATUS로 나감 */
static void test_active_count_to_com(void)
{
	(void)Dem_ReportEventStatus(DEM_EVENT_IMU_FAULT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_COLLISION, DEM_EVENT_STATUS_FAILED);
	Dem_MainFunction();
	TEST_ASSERT_EQUAL_UINT8(2u, fake_activeCountSent);
}


/* 마스크 0x01(지금 고장)로 조회하면 해소된 것은 빠짐 */
static void test_mask_filter(void)
{
	Dem_DtcRecordType rec;
	uint8 idx = 0u;
	uint8 n = 0u;

	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_FAILED);
	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_PASSED);
	(void)Dem_ReportEventStatus(DEM_EVENT_IMU_FAULT, DEM_EVENT_STATUS_FAILED);
	while (Dem_GetNextDtc(DEM_STATUS_TEST_FAILED, &idx, &rec) == E_OK) {
		n++;
		TEST_ASSERT_EQUAL_HEX32(0x500200u, rec.dtc);
	}
	TEST_ASSERT_EQUAL_UINT8(1u, n);
}


/* 지금 고장 중이면 삭제 거부, 해소되면 삭제 */
static void test_clear_conditions(void)
{
	(void)Dem_ReportEventStatus(DEM_EVENT_ULTRASONIC_FAULT, DEM_EVENT_STATUS_FAILED);
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Dem_ClearAll());
	(void)Dem_ReportEventStatus(DEM_EVENT_ULTRASONIC_FAULT, DEM_EVENT_STATUS_PASSED);
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_ClearAll());
	TEST_ASSERT_FALSE(Dem_HasStoredDtc());
}


/* 잘못된 이벤트 번호는 거부 */
static void test_invalid_event(void)
{
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Dem_ReportEventStatus(DEM_EVENT_COUNT, DEM_EVENT_STATUS_FAILED));
	TEST_ASSERT_FALSE(Dem_IsEventFailed(DEM_EVENT_COUNT));
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_status_bits);
	RUN_TEST(test_occurrence_counter);
	RUN_TEST(test_active_count_to_com);
	RUN_TEST(test_mask_filter);
	RUN_TEST(test_clear_conditions);
	RUN_TEST(test_invalid_event);
	return UNITY_END();
}
