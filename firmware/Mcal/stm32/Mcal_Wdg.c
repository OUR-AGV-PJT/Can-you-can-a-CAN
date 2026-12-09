/* Wdg — 워치독, 보드용 (IWDG 약 0.8초) */
#include "Mcal_Wdg.h"
#include "stm32f1xx_hal.h"
#include "iwdg.h"		// CubeMX 생성: IWDG 핸들 hiwdg 선언

/* 워치독 갱신 */
void Wdg_Trigger(void)
{
	(void)HAL_IWDG_Refresh(&hiwdg);
}
