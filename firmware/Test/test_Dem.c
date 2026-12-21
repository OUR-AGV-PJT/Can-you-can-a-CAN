/* Dem 단위 시험: 상태 비트, 발생 횟수, 활성 개수, 목록 조회, 삭제 조건 (#57) */
#include "unity.h"
#include "Dem.h"
#include "Dem_Cfg.h"
#include "IoHwAb.h"
#include "Com.h"
#include "Mcal_Gpt.h"

static uint8 fake_activeCountSent;	// Com_SetActiveDtcCount로 보낸 값
static uint32 fake_nowMs;			// Gpt 시각
static uint16 fake_distanceMm;		// 초음파 거리
static boolean fake_distanceOk;		// 초음파 정상 여부
static boolean fake_imuOk;			// IMU 정상 여부
static uint32 fake_hbAgeMs;			// 하트비트 경과


/* 가짜 Gpt·IoHwAb·Com: 고장 기록 스냅샷 값 */
uint32 Gpt_GetTickMs(void)
{
	return fake_nowMs;
}


Std_ReturnType IoHwAb_GetFrontDistanceMm(uint16 *distanceMm)
{
	*distanceMm = fake_distanceMm;
	return (fake_distanceOk == TRUE) ? E_OK : E_NOT_OK;
}


Std_ReturnType IoHwAb_GetImuData(IoHwAb_ImuDataType *data)
{
	data->rollDeci = -125;
	data->pitchDeci = 30;
	data->accelMilliG = 1002u;
	return (fake_imuOk == TRUE) ? E_OK : E_NOT_OK;
}


Std_ReturnType Com_GetHeartbeatAgeMs(uint32 *ageMs)
{
	*ageMs = fake_hbAgeMs;
	return E_OK;
}


/* 가짜 Com: ECU_STATUS로 보낼 활성 개수 기록 */
void Com_SetActiveDtcCount(uint8 count)
{
	fake_activeCountSent = count;
}


void setUp(void)
{
	fake_activeCountSent = 0xFFu;
	fake_nowMs = 1000u;
	fake_distanceMm = 350u;
	fake_distanceOk = TRUE;
	fake_imuOk = TRUE;
	fake_hbAgeMs = 20u;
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


/* 고장 기록: 발생·해소 순간에만 한 줄, 시각과 측정값 스냅샷 (#83) */
static void test_fault_log_snapshot(void)
{
	Dem_LogEntryType e;

	fake_nowMs = 5000u;
	fake_hbAgeMs = 205u;
	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_FAILED);
	fake_nowMs = 5010u;
	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_FAILED);	// 계속 고장: 기록 안 함
	fake_nowMs = 7000u;
	fake_hbAgeMs = 10u;
	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_PASSED);
	(void)Dem_ReportEventStatus(DEM_EVENT_HB_TIMEOUT, DEM_EVENT_STATUS_PASSED);	// 계속 정상: 기록 안 함

	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetLogEntry(0u, &e));
	TEST_ASSERT_EQUAL_UINT16(1u, e.seq);
	TEST_ASSERT_EQUAL_UINT32(5000u, e.timeMs);
	TEST_ASSERT_EQUAL_UINT8(DEM_EVENT_HB_TIMEOUT, e.eventId);
	TEST_ASSERT_TRUE(e.failed);
	TEST_ASSERT_EQUAL_UINT16(350u, e.distanceMm);
	TEST_ASSERT_EQUAL_INT16(-125, e.rollDeci);
	TEST_ASSERT_EQUAL_INT16(30, e.pitchDeci);
	TEST_ASSERT_EQUAL_UINT16(1002u, e.accelMilliG);
	TEST_ASSERT_EQUAL_UINT16(205u, e.heartbeatAgeMs);

	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetLogEntry(2u, &e));
	TEST_ASSERT_EQUAL_UINT16(2u, e.seq);
	TEST_ASSERT_EQUAL_UINT32(7000u, e.timeMs);
	TEST_ASSERT_FALSE(e.failed);
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Dem_GetLogEntry(3u, &e));
	TEST_ASSERT_EQUAL_HEX32(0xC10000u, Dem_GetDtcCode(DEM_EVENT_HB_TIMEOUT));
}


/* 측정값이 없으면 표시 값, 기록이 넘치면 오래된 것부터 지움, 고장코드 삭제와 무관하게 남음 */
static void test_fault_log_overflow_and_missing(void)
{
	Dem_LogEntryType e;
	uint16 i;

	fake_distanceOk = FALSE;
	fake_imuOk = FALSE;
	fake_hbAgeMs = 100000u;
	for (i = 0u; i < (DEM_LOG_SIZE + 2u); i++) {
		(void)Dem_ReportEventStatus(DEM_EVENT_IMU_FAULT,
			((i % 2u) == 0u) ? DEM_EVENT_STATUS_FAILED : DEM_EVENT_STATUS_PASSED);
	}
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_ClearAll());

	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetLogEntry(0u, &e));
	TEST_ASSERT_EQUAL_UINT16(3u, e.seq);					// 1, 2번은 밀려남
	TEST_ASSERT_EQUAL_UINT16(DEM_LOG_NO_U16, e.distanceMm);
	TEST_ASSERT_EQUAL_INT16(DEM_LOG_NO_S16, e.rollDeci);
	TEST_ASSERT_EQUAL_UINT16(DEM_LOG_NO_U16, e.accelMilliG);
	TEST_ASSERT_EQUAL_UINT16(65534u, e.heartbeatAgeMs);	// 상한으로 자름
	TEST_ASSERT_EQUAL_UINT8(E_OK, Dem_GetLogEntry((uint16)(DEM_LOG_SIZE + 2u), &e));
	TEST_ASSERT_EQUAL_UINT16((uint16)(DEM_LOG_SIZE + 2u), e.seq);
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Dem_GetLogEntry((uint16)(DEM_LOG_SIZE + 3u), &e));
	TEST_ASSERT_EQUAL_UINT8(E_NOT_OK, Dem_GetLogEntry(0u, NULL_PTR));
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
	RUN_TEST(test_fault_log_snapshot);
	RUN_TEST(test_fault_log_overflow_and_missing);
	return UNITY_END();
}
