/* Icu — 초음파 거리 측정, PC용 (SIL 입력 distance_mm, ultrasonic_fail) */
#include "Mcal_Icu.h"
#include "SimInput.h"

#define ICU_SIM_DEFAULT_MM	(2000)		// 입력이 없을 때 거리

static Icu_ResultType icu_lastResult = ICU_RESULT_FAULT;	// 직전 측정 결과
static uint16 icu_lastDistanceMm = ICU_DISTANCE_MAX_MM;	// 직전 측정 거리


/* 할 일 없음 */
void Icu_Init(void)
{
}


/* SIL 입력에서 이번 측정값을 정함 */
void Icu_StartMeasurement(void)
{
	sint32 mm = SimInput_Get("distance_mm", ICU_SIM_DEFAULT_MM);

	if (SimInput_Get("ultrasonic_fail", 0) != 0) {
		icu_lastResult = ICU_RESULT_FAULT;
	}
	else if ((mm < 0) || (mm > (sint32)ICU_DISTANCE_MAX_MM)) {
		icu_lastResult = ICU_RESULT_NO_ECHO;
		icu_lastDistanceMm = ICU_DISTANCE_MAX_MM;
	}
	else {
		icu_lastResult = ICU_RESULT_OK;
		icu_lastDistanceMm = (uint16)mm;
	}
}


/* 직전 측정 결과 */
Icu_ResultType Icu_GetDistanceMm(uint16 *distanceMm)
{
	if (distanceMm != NULL_PTR) {
		*distanceMm = icu_lastDistanceMm;
	}
	return icu_lastResult;
}
