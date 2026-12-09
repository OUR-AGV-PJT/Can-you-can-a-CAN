/* Gpt — 시간 기준, PC용 (clock_gettime) */
#define _POSIX_C_SOURCE 200809L
#include <time.h>
#include "Mcal_Gpt.h"

static uint64 gpt_startMs;	// Gpt_Init 시각 (ms), 보드처럼 0부터 시작하게 기준으로 뺌


/* OS 단조 시계를 ms로 읽음 */
static uint64 gpt_monotonic_ms(void)
{
	struct timespec ts;

	(void)clock_gettime(CLOCK_MONOTONIC, &ts);
	return ((uint64)ts.tv_sec * 1000u) + ((uint64)ts.tv_nsec / 1000000u);
}


/* 시작 시각 기록 */
void Gpt_Init(void)
{
	gpt_startMs = gpt_monotonic_ms();
}


/* 시작 후 경과 시간 (ms), 보드와 같이 uint32 범위에서 0으로 돌아감 */
uint32 Gpt_GetTickMs(void)
{
	return (uint32)(gpt_monotonic_ms() - gpt_startMs);
}
