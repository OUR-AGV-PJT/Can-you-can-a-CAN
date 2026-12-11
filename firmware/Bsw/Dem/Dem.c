/* Dem — 고장 이벤트·고장코드 관리 (BSW, RAM) */
#include "Dem.h"
#include "Dem_Cfg.h"
#include "Com.h"
#include "IoHwAb.h"
#include "Mcal_Gpt.h"

#define DEM_OCCURRENCE_MAX	(255u)
#define DEM_HB_AGE_MAX		(65534u)	// 기록할 하트비트 경과 시간 상한 (65535는 "없음")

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

// dem_log[i] : 고장 기록 링 버퍼 (dem_logHead가 다음에 쓸 칸)
static Dem_LogEntryType dem_log[DEM_LOG_SIZE];
static uint8 dem_logHead;		// 다음에 쓸 칸
static uint8 dem_logCount;		// 들어 있는 줄 수
static uint16 dem_logNextSeq;	// 다음 기록 순번


/* 고장이 나거나 풀린 순간의 시각과 측정값을 한 줄 기록 (발생 위치·원인 확인용 스냅샷) */
static void dem_log_snapshot(Dem_EventIdType eventId, boolean failed)
{
	Dem_LogEntryType *e = &dem_log[dem_logHead];
	IoHwAb_ImuDataType imu;
	uint32 hbAge;

	e->seq = dem_logNextSeq;
	e->timeMs = Gpt_GetTickMs();
	e->eventId = eventId;
	e->failed = failed;
	if (IoHwAb_GetFrontDistanceMm(&e->distanceMm) != E_OK) {
		e->distanceMm = DEM_LOG_NO_U16;
	}
	if (IoHwAb_GetImuData(&imu) == E_OK) {
		e->rollDeci = imu.rollDeci;
		e->pitchDeci = imu.pitchDeci;
		e->accelMilliG = imu.accelMilliG;
	}
	else {
		e->rollDeci = DEM_LOG_NO_S16;
		e->pitchDeci = DEM_LOG_NO_S16;
		e->accelMilliG = DEM_LOG_NO_U16;
	}
	if (Com_GetHeartbeatAgeMs(&hbAge) == E_OK) {
		e->heartbeatAgeMs = (uint16)((hbAge > DEM_HB_AGE_MAX) ? DEM_HB_AGE_MAX : hbAge);
	}
	else {
		e->heartbeatAgeMs = DEM_LOG_NO_U16;
	}

	dem_logNextSeq++;
	dem_logHead = (uint8)((dem_logHead + 1u) % DEM_LOG_SIZE);
	if (dem_logCount < DEM_LOG_SIZE) {
		dem_logCount++;
	}
}


/* 모든 기록 비움 */
void Dem_Init(void)
{
	uint8 e;

	for (e = 0u; e < DEM_EVENT_COUNT; e++) {
		dem_records[e].dtc = dem_dtcCode[e];
		dem_records[e].status = 0u;
		dem_records[e].occurrence = 0u;
	}
	dem_logHead = 0u;
	dem_logCount = 0u;
	dem_logNextSeq = 1u;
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
			dem_log_snapshot(eventId, TRUE);
		}
		rec->status |= (uint8)(DEM_STATUS_TEST_FAILED | DEM_STATUS_CONFIRMED);
	}
	else if (status == DEM_EVENT_STATUS_PASSED) {
		if ((rec->status & DEM_STATUS_TEST_FAILED) != 0u) {
			dem_log_snapshot(eventId, FALSE);
		}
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


/* 이벤트의 3바이트 고장코드 */
uint32 Dem_GetDtcCode(Dem_EventIdType eventId)
{
	return (eventId < DEM_EVENT_COUNT) ? dem_dtcCode[eventId] : 0u;
}


/* 순번이 fromSeq 이상인 기록 중 가장 오래된 것 (순번이 한 바퀴 돌아도 맞도록 차이로 비교) */
Std_ReturnType Dem_GetLogEntry(uint16 fromSeq, Dem_LogEntryType *entry)
{
	uint8 i;
	uint8 oldest = (uint8)((dem_logHead + DEM_LOG_SIZE - dem_logCount) % DEM_LOG_SIZE);

	if (entry == NULL_PTR) {
		return E_NOT_OK;
	}
	for (i = 0u; i < dem_logCount; i++) {
		const Dem_LogEntryType *e = &dem_log[(oldest + i) % DEM_LOG_SIZE];

		if ((uint16)(e->seq - fromSeq) < 0x8000u) {
			*entry = *e;
			return E_OK;
		}
	}
	return E_NOT_OK;
}
