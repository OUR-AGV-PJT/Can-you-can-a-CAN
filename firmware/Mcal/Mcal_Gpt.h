/*
 * Gpt — 시간 기준 (MCAL)
 *
 * 부팅 후 경과 시간을 ms 단위로 제공합니다. Os 스케줄러와 수신 시각 기록에 씁니다.
 * - 보드용: HAL_GetTick() (SysTick 1ms)
 * - PC용 : clock_gettime(CLOCK_MONOTONIC)
 *
 * 값은 약 49.7일마다 0으로 돌아갑니다. 경과 시간은 반드시 뺄셈으로 구합니다.
 *   예) elapsed = Gpt_GetTickMs() - startMs;
 */
#ifndef MCAL_GPT_H
#define MCAL_GPT_H

#include "Std_Types.h"

/* 시간 기준 초기화 (PC용: 시작 시각 기록) */
void Gpt_Init(void);


/* 부팅 후 경과 시간 (ms) */
uint32 Gpt_GetTickMs(void);

#endif /* MCAL_GPT_H */
