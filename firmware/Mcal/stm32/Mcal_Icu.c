/* Icu — 초음파 거리 측정, 보드용 (PB4 Trig, TIM3 CH2 입력 캡처 1us 단위) */
#include "Mcal_Icu.h"
#include "stm32f1xx_hal.h"
#include "main.h"		// CubeMX 생성: US_TRIG 핀 정의
#include "tim.h"		// CubeMX 생성: TIM 핸들 htim3 선언

#define ICU_TRIG_PULSE_US		(10u)		// HC-SR04 Trig 최소 펄스 폭
#define ICU_US_TO_MM_NUM		(343u)		// 거리(mm) = 펄스(us) x 343 / 2000 (음속 343m/s, 왕복)
#define ICU_US_TO_MM_DEN		(2000u)

/* 입력 캡처 진행 단계 */
typedef enum {
	ICU_EDGE_WAIT_RISING = 0,	// Echo 시작 기다림
	ICU_EDGE_WAIT_FALLING,		// Echo 끝 기다림
	ICU_EDGE_DONE				// 펄스 폭 측정 끝
} icu_EdgeStateType;

static volatile icu_EdgeStateType icu_edgeState;	// 인터럽트와 공유: 현재 단계
static volatile uint16 icu_riseTicks;				// 인터럽트와 공유: 상승 에지 시각 (us)
static volatile uint16 icu_widthUs;				// 인터럽트와 공유: 펄스 폭 (us)
static Icu_ResultType icu_lastResult = ICU_RESULT_FAULT;	// 직전 측정 결과
static uint16 icu_lastDistanceMm = ICU_DISTANCE_MAX_MM;	// 직전 측정 거리
static boolean icu_started = FALSE;				// 측정을 한 번이라도 시작했는지


/* 직전 측정의 캡처 결과를 거리로 정리 */
static void icu_finish_previous(void)
{
	uint32 mm;

	if (icu_started == FALSE) {
		return;
	}

	/* Echo가 끝까지 측정된 경우만 거리 계산, 시작만 됐으면 범위 밖, 시작도 안 됐으면 고장 */
	if (icu_edgeState == ICU_EDGE_DONE) {
		mm = ((uint32)icu_widthUs * ICU_US_TO_MM_NUM) / ICU_US_TO_MM_DEN;
		if (mm > ICU_DISTANCE_MAX_MM) {
			icu_lastResult = ICU_RESULT_NO_ECHO;
			icu_lastDistanceMm = ICU_DISTANCE_MAX_MM;
		}
		else {
			icu_lastResult = ICU_RESULT_OK;
			icu_lastDistanceMm = (uint16)mm;
		}
	}
	else if (icu_edgeState == ICU_EDGE_WAIT_FALLING) {
		icu_lastResult = ICU_RESULT_NO_ECHO;
		icu_lastDistanceMm = ICU_DISTANCE_MAX_MM;
	}
	else {
		icu_lastResult = ICU_RESULT_FAULT;
	}
}


/* Trig 핀에 10us 펄스 (TIM3 카운터로 시간 측정) */
static void icu_trigger_pulse(void)
{
	uint16 start = (uint16)__HAL_TIM_GET_COUNTER(&htim3);

	HAL_GPIO_WritePin(US_TRIG_GPIO_Port, US_TRIG_Pin, GPIO_PIN_SET);
	while ((uint16)((uint16)__HAL_TIM_GET_COUNTER(&htim3) - start) < ICU_TRIG_PULSE_US) {
		/* 10us 대기 */
	}
	HAL_GPIO_WritePin(US_TRIG_GPIO_Port, US_TRIG_Pin, GPIO_PIN_RESET);
}


/* 입력 캡처 시작 */
void Icu_Init(void)
{
	icu_edgeState = ICU_EDGE_WAIT_RISING;
	(void)HAL_TIM_IC_Start_IT(&htim3, TIM_CHANNEL_2);
}


/* 직전 측정을 정리하고 새 측정 시작 (HC-SR04는 60ms 이상 간격 필요) */
void Icu_StartMeasurement(void)
{
	icu_finish_previous();

	icu_edgeState = ICU_EDGE_WAIT_RISING;
	__HAL_TIM_SET_CAPTUREPOLARITY(&htim3, TIM_CHANNEL_2, TIM_INPUTCHANNELPOLARITY_RISING);
	icu_trigger_pulse();
	icu_started = TRUE;
}


/* 직전 측정 결과 */
Icu_ResultType Icu_GetDistanceMm(uint16 *distanceMm)
{
	if (distanceMm != NULL_PTR) {
		*distanceMm = icu_lastDistanceMm;
	}
	return icu_lastResult;
}


/* HAL 입력 캡처 콜백 (인터럽트 문맥): 상승 에지면 시각 저장 후 하강 에지로 전환, 하강이면 폭 계산 */
void HAL_TIM_IC_CaptureCallback(TIM_HandleTypeDef *timHandle)
{
	uint16 now;

	if ((timHandle->Instance != TIM3) || (timHandle->Channel != HAL_TIM_ACTIVE_CHANNEL_2)) {
		return;
	}
	now = (uint16)HAL_TIM_ReadCapturedValue(timHandle, TIM_CHANNEL_2);

	if (icu_edgeState == ICU_EDGE_WAIT_RISING) {
		icu_riseTicks = now;
		icu_edgeState = ICU_EDGE_WAIT_FALLING;
		__HAL_TIM_SET_CAPTUREPOLARITY(timHandle, TIM_CHANNEL_2, TIM_INPUTCHANNELPOLARITY_FALLING);
	}
	else if (icu_edgeState == ICU_EDGE_WAIT_FALLING) {
		icu_widthUs = (uint16)(now - icu_riseTicks);	// 16비트 카운터가 넘어가도 뺄셈으로 맞음
		icu_edgeState = ICU_EDGE_DONE;
		__HAL_TIM_SET_CAPTUREPOLARITY(timHandle, TIM_CHANNEL_2, TIM_INPUTCHANNELPOLARITY_RISING);
	}
	else {
		/* 측정 끝난 뒤 들어온 에지는 무시 */
	}
}
