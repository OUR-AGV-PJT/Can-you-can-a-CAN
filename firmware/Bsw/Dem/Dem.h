/*
 * Dem — 고장 이벤트·고장코드 관리 (BSW, RAM 기록, README F10 일부)
 *
 * 각 모듈이 고장 발생(FAILED)·해소(PASSED)를 보고하면 고장코드(DTC) 상태를 관리합니다.
 * 상태 비트는 ISO 14229 DTC 상태 바이트의 일부를 따릅니다.
 *   0x01 testFailed    : 지금 고장 중
 *   0x08 confirmedDTC  : 한 번이라도 고장이 났음 (삭제 전까지 유지)
 * 내부 플래시 저장(NvM)과 인증 삭제는 후속 과제입니다.
 */
#ifndef DEM_H
#define DEM_H

#include "Std_Types.h"

/* 고장 이벤트 번호 */
typedef uint8 Dem_EventIdType;
#define DEM_EVENT_HB_TIMEOUT		(0u)	// Jetson 하트비트 끊김
#define DEM_EVENT_ULTRASONIC_FAULT	(1u)	// 초음파 센서 이상
#define DEM_EVENT_IMU_FAULT			(2u)	// IMU 응답 없음
#define DEM_EVENT_MOTOR_DRV_FAULT	(3u)	// 모터 드라이버(PCA9685) 통신 이상
#define DEM_EVENT_TILT				(4u)	// 기울어짐
#define DEM_EVENT_COLLISION			(5u)	// 충돌 충격
#define DEM_EVENT_CAN_BUSOFF		(6u)	// CAN 버스오프
#define DEM_EVENT_COUNT				(7u)

/* 보고 값 */
typedef uint8 Dem_EventStatusType;
#define DEM_EVENT_STATUS_PASSED		(0u)	// 정상 (고장 해소)
#define DEM_EVENT_STATUS_FAILED		(1u)	// 고장

#define DEM_STATUS_TEST_FAILED		(0x01u)
#define DEM_STATUS_CONFIRMED		(0x08u)
#define DEM_STATUS_AVAILABILITY		(DEM_STATUS_TEST_FAILED | DEM_STATUS_CONFIRMED)	// 이 ECU가 쓰는 상태 비트

/* 고장코드 한 개 */
typedef struct {
	uint32	dtc;			// 3바이트 고장코드 (예: 0xC10000 = U0100)
	uint8	status;			// 상태 바이트
	uint8	occurrence;		// 발생 횟수 (정상 → 고장 전환 수, 255에서 멈춤)
} Dem_DtcRecordType;

/* 고장 기록 한 줄: 고장이 나거나 풀린 순간의 시각과 측정값 (#83) */
#define DEM_LOG_NO_U16		(0xFFFFu)			// 측정값 없음 (uint16 항목)
#define DEM_LOG_NO_S16		((sint16)0x7FFF)	// 측정값 없음 (sint16 항목)

typedef struct {
	uint16	seq;				// 기록 순번 (1부터 1씩 증가, 65535 다음은 0)
	uint32	timeMs;				// 부팅 후 경과 시간 (ms)
	uint8	eventId;			// 고장 이벤트 번호 (발생 위치)
	boolean	failed;				// TRUE: 발생, FALSE: 해소
	uint16	distanceMm;			// 전방 거리 (mm)
	sint16	rollDeci;			// 롤 (0.1 deg)
	sint16	pitchDeci;			// 피치 (0.1 deg)
	uint16	accelMilliG;		// 가속도 크기 (1/1000 g)
	uint16	heartbeatAgeMs;		// 마지막 Jetson 하트비트 뒤 경과 시간 (ms, 65534 이상은 65534)
} Dem_LogEntryType;

/* 모든 기록 비움 */
void Dem_Init(void);


/* 고장 발생·해소 보고 */
Std_ReturnType Dem_ReportEventStatus(Dem_EventIdType eventId, Dem_EventStatusType status);


/* 100ms 태스크: 활성 고장코드 개수를 ECU_STATUS에 반영 */
void Dem_MainFunction(void);


/* 이벤트가 지금 고장 중인지 */
boolean Dem_IsEventFailed(Dem_EventIdType eventId);


/* 지금 고장 중인 고장코드 수 */
uint8 Dem_GetActiveCount(void);


/* 상태 바이트가 statusMask와 겹치는 고장코드를 index번째부터 찾아 기록 (없으면 E_NOT_OK) */
Std_ReturnType Dem_GetNextDtc(uint8 statusMask, uint8 *index, Dem_DtcRecordType *record);


/* 고장코드 전체 삭제 (지금 고장 중인 것이 있으면 E_NOT_OK) */
Std_ReturnType Dem_ClearAll(void);


/* 삭제되지 않은 기록이 있는지 (confirmed 비트) */
boolean Dem_HasStoredDtc(void);


/* 이벤트의 3바이트 고장코드 (없는 이벤트는 0) */
uint32 Dem_GetDtcCode(Dem_EventIdType eventId);


/* 순번이 fromSeq 이상인 고장 기록 중 가장 오래된 것 (없으면 E_NOT_OK)
 * 기록은 DEM_LOG_SIZE개까지 보관하고, 넘치면 가장 오래된 것부터 지웁니다. 고장코드 삭제와 무관하게 남습니다. */
Std_ReturnType Dem_GetLogEntry(uint16 fromSeq, Dem_LogEntryType *entry);

#endif /* DEM_H */
