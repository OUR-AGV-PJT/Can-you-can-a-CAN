/* Gpt — 시간 기준, 보드용 (SysTick 1ms) */
#include "Mcal_Gpt.h"
#include "stm32f1xx_hal.h"

/* 시간 기준 초기화 (SysTick은 HAL_Init에서 이미 시작되므로 할 일 없음) */
void Gpt_Init(void)
{
}


/* 부팅 후 경과 시간 (ms) */
uint32 Gpt_GetTickMs(void)
{
	return (uint32)HAL_GetTick();
}
