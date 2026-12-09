/*
 * Icu — 초음파 거리 측정 (MCAL, HC-SR04)
 *
 * Trig 펄스와 Echo 펄스 폭 측정을 감추고 거리(mm)만 공개합니다.
 * - 보드용: PB4 Trig 10us, TIM3 CH2(PC7) 입력 캡처로 Echo 폭 측정 (1us 단위)
 * - PC용 : SIL 입력 파일의 distance_mm 값
 *
 * 측정은 Icu_StartMeasurement로 시작하고, 다음 호출 전에 Icu_GetDistanceMm로 결과를 읽습니다.
 */
#ifndef MCAL_ICU_H
#define MCAL_ICU_H

#include "Std_Types.h"

#define ICU_DISTANCE_MAX_MM		(4000u)		// HC-SR04 측정 상한 (DBC FrontDistance 상한과 같음)

/* 측정 결과 */
typedef enum {
	ICU_RESULT_OK = 0,		// 거리 측정됨
	ICU_RESULT_NO_ECHO,		// 반사파 없음 (측정 범위 밖, 거리는 상한값)
	ICU_RESULT_FAULT		// Echo가 아예 시작되지 않음 (센서 고장·배선 끊김)
} Icu_ResultType;

/* 입력 캡처 시작 */
void Icu_Init(void);


/* 새 측정 시작: Trig 펄스 출력 (10ms 태스크에서 호출) */
void Icu_StartMeasurement(void);


/* 직전 측정 결과 (거리는 mm) */
Icu_ResultType Icu_GetDistanceMm(uint16 *distanceMm);

#endif /* MCAL_ICU_H */
