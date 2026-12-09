/* Os — 주기 스케줄러 (BSW) */
#include "Os.h"
#include "Os_Cfg.h"
#include "Mcal_Gpt.h"

// os_nextRunMs[i] : i번째 태스크의 다음 실행 시각 (ms)
static uint32 os_nextRunMs[OS_TASK_COUNT];

static uint32 os_overrunCount;	// 주기를 넘긴 누적 횟수


/* 현재 시각이 예정 시각에 도달했는지 확인 (Gpt 값이 0으로 돌아가도 맞게 차이로 비교) */
static boolean os_is_due(uint32 now, uint32 due)
{
	return ((sint32)(now - due) >= 0) ? TRUE : FALSE;
}


/* 태스크 표를 읽어 각 태스크의 첫 실행 시각 설정 */
void Os_Init(void)
{
	uint32 now = Gpt_GetTickMs();
	uint8 i;

	for (i = 0u; i < OS_TASK_COUNT; i++) {
		os_nextRunMs[i] = now + Os_TaskTable[i].offsetMs;
	}
	os_overrunCount = 0u;
}


/* 스케줄러 시작: 돌아오지 않음 */
void Os_Start(void)
{
	while (TRUE) {
		Os_RunOnce();
	}
}


/* 차례가 된 태스크를 한 번씩 실행 */
void Os_RunOnce(void)
{
	uint8 i;

	for (i = 0u; i < OS_TASK_COUNT; i++) {
		const Os_TaskConfigType *task = &Os_TaskTable[i];

		/* 아직 차례가 아니면 다음 태스크로 */
		if (os_is_due(Gpt_GetTickMs(), os_nextRunMs[i]) == FALSE) {
			continue;
		}

		task->func();

		/* 다음 실행 시각은 예정 시각 기준으로 더해 누적 오차(드리프트) 방지 */
		os_nextRunMs[i] += task->periodMs;

		/* 실행이 길어져 다음 차례도 이미 지났으면 넘김으로 기록하고, 몰아서 돌지 않게 현재 시각 기준으로 다시 맞춤 */
		if (os_is_due(Gpt_GetTickMs(), os_nextRunMs[i]) == TRUE) {
			os_overrunCount++;
			os_nextRunMs[i] = Gpt_GetTickMs() + task->periodMs;
		}
	}
}


/* 주기를 넘긴 누적 횟수 */
uint32 Os_GetOverrunCount(void)
{
	return os_overrunCount;
}


/* 부팅 후 경과 시간 (ms) */
uint32 Os_GetTimeMs(void)
{
	return Gpt_GetTickMs();
}
