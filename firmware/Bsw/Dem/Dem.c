/* Dem — 고장 이벤트·고장코드 관리 (BSW, RAM) */
#include "Dem.h"
#include "Com.h"

#define DEM_OCCURRENCE_MAX	(255u)

// dem_dtcCode[e] : 이벤트 e의 고장코드 (U: 통신, C: 섀시·센서)
static const uint32 dem_dtcCode[DEM_EVENT_COUNT] = {
	0xC10000u,	// U0100 Jetson 통신 끊김
	0x500100u,	// C1001 초음파 센서 이상
	0x500200u,	// C1002 IMU 응답 없음
	0x500300u,	// C1003 모터 드라이버 통신 이상
	0x500400u,	// C1004 기울어짐
	0x500500u,	// C1005 충돌 충격
	0xC07300u,	// U0073 CAN 버스오프
};

// dem_records[e] : 이벤트 e의 상태 바이트와 발생 횟수
static Dem_DtcRecordType dem_records[DEM_EVENT_COUNT];


/* 모든 기록 비움 */
void Dem_Init(void)
{
	uint8 e;

	for (e = 0u; e < DEM_EVENT_COUNT; e++) {
		dem_records[e].dtc = dem_dtcCode[e];
		dem_records[e].status = 0u;
		dem_records[e].occurrence = 0u;
	}
}


/* 고장 발생·해소 보고 */
Std_ReturnType Dem_ReportEventStatus(Dem_EventIdType eventId, Dem_EventStatusType status)
{
	Dem_DtcRecordType *rec;

	if (eventId >= DEM_EVENT_COUNT) {
		return E_NOT_OK;
	}
	rec = &dem_records[eventId];

	/* 정상 → 고장으로 바뀔 때만 발생 횟수 증가, 해소되면 testFailed만 내림 (confirmed는 유지) */
	if (status == DEM_EVENT_STATUS_FAILED) {
		if ((rec->status & DEM_STATUS_TEST_FAILED) == 0u) {
			if (rec->occurrence < DEM_OCCURRENCE_MAX) {
				rec->occurrence++;
			}
		}
		rec->status |= (uint8)(DEM_STATUS_TEST_FAILED | DEM_STATUS_CONFIRMED);
	}
	else if (status == DEM_EVENT_STATUS_PASSED) {
		rec->status &= (uint8)~DEM_STATUS_TEST_FAILED;
	}
	else {
		return E_NOT_OK;
	}
	return E_OK;
}


/* 100ms 태스크 */
void Dem_MainFunction(void)
{
	Com_SetActiveDtcCount(Dem_GetActiveCount());
}


/* 이벤트가 지금 고장 중인지 */
boolean Dem_IsEventFailed(Dem_EventIdType eventId)
{
	if (eventId >= DEM_EVENT_COUNT) {
		return FALSE;
	}
	return ((dem_records[eventId].status & DEM_STATUS_TEST_FAILED) != 0u) ? TRUE : FALSE;
}


/* 지금 고장 중인 고장코드 수 */
uint8 Dem_GetActiveCount(void)
{
	uint8 e;
	uint8 n = 0u;

	for (e = 0u; e < DEM_EVENT_COUNT; e++) {
		if ((dem_records[e].status & DEM_STATUS_TEST_FAILED) != 0u) {
			n++;
		}
	}
	return n;
}


/* statusMask와 겹치는 고장코드를 *index부터 찾음, 찾으면 *index를 다음 위치로 옮김 */
Std_ReturnType Dem_GetNextDtc(uint8 statusMask, uint8 *index, Dem_DtcRecordType *record)
{
	if ((index == NULL_PTR) || (record == NULL_PTR)) {
		return E_NOT_OK;
	}
	while (*index < DEM_EVENT_COUNT) {
		const Dem_DtcRecordType *rec = &dem_records[*index];

		(*index)++;
		if ((rec->status & statusMask & DEM_STATUS_AVAILABILITY) != 0u) {
			*record = *rec;
			return E_OK;
		}
	}
	return E_NOT_OK;
}


/* 고장코드 전체 삭제 (지금 고장 중이면 거부) */
Std_ReturnType Dem_ClearAll(void)
{
	uint8 e;

	if (Dem_GetActiveCount() > 0u) {
		return E_NOT_OK;
	}
	for (e = 0u; e < DEM_EVENT_COUNT; e++) {
		dem_records[e].status = 0u;
		dem_records[e].occurrence = 0u;
	}
	return E_OK;
}


/* 삭제되지 않은 기록이 있는지 */
boolean Dem_HasStoredDtc(void)
{
	uint8 e;

	for (e = 0u; e < DEM_EVENT_COUNT; e++) {
		if ((dem_records[e].status & DEM_STATUS_CONFIRMED) != 0u) {
			return TRUE;
		}
	}
	return FALSE;
}
