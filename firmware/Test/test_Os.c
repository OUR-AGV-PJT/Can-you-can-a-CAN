/* Os 스케줄러 단위 시험: 가짜 시계와 가짜 태스크 표로 주기·시계 되돌아감·넘김 확인 */
#include "unity.h"
#include "Os.h"
#include "Os_Cfg.h"

static uint32 fake_nowMs;			// 가짜 시계 (Gpt_GetTickMs가 돌려줌)
static uint32 fake_busyMs;			// 10ms 태스크가 한 번 실행에 쓰는 시간

// fake_runCount[i] : i번째 태스크(1ms, 10ms, 100ms) 실행 횟수
static uint32 fake_runCount[OS_TASK_COUNT];


/* 가짜 Gpt: 시험이 정한 시각을 돌려줌 */
uint32 Gpt_GetTickMs(void)
{
	return fake_nowMs;
}


/* 가짜 1ms 태스크 */
static void fake_task_1ms(void)
{
	fake_runCount[0]++;
}


/* 가짜 10ms 태스크: fake_busyMs만큼 시간을 씀 */
static void fake_task_10ms(void)
{
	fake_runCount[1]++;
	fake_nowMs += fake_busyMs;
}


/* 가짜 100ms 태스크 */
static void fake_task_100ms(void)
{
	fake_runCount[2]++;
}


// Os_TaskTable[i] : 시험용 태스크 표 (Config/Os_Cfg.c 대신 사용)
const Os_TaskConfigType Os_TaskTable[OS_TASK_COUNT] = {
	{ fake_task_1ms,     1u, 0u },
	{ fake_task_10ms,   10u, 1u },
	{ fake_task_100ms, 100u, 5u },
};


/* 시작 시각부터 durationMs 동안 1ms씩 시계를 진행하며 스케줄러 실행 */
static void run_for(uint32 startMs, uint32 durationMs)
{
	uint32 t;

	fake_nowMs = startMs;
	Os_Init();
	for (t = 0u; t < durationMs; t++) {
		Os_RunOnce();
		fake_nowMs++;
	}
}


void setUp(void)
{
	uint8 i;

	fake_busyMs = 0u;
	for (i = 0u; i < OS_TASK_COUNT; i++) {
		fake_runCount[i] = 0u;
	}
}


void tearDown(void)
{
}


/* 1초 동안 각 태스크가 주기대로 실행됨 */
static void test_periods_are_kept(void)
{
	run_for(0u, 1000u);

	TEST_ASSERT_EQUAL_UINT32(1000u, fake_runCount[0]);
	TEST_ASSERT_EQUAL_UINT32(100u, fake_runCount[1]);
	TEST_ASSERT_EQUAL_UINT32(10u, fake_runCount[2]);
	TEST_ASSERT_EQUAL_UINT32(0u, Os_GetOverrunCount());
}


/* 시계가 0xFFFFFFFF에서 0으로 돌아가는 구간에서도 주기가 같음 */
static void test_tick_wraparound(void)
{
	run_for(0xFFFFFFFFu - 500u, 1000u);

	TEST_ASSERT_EQUAL_UINT32(1000u, fake_runCount[0]);
	TEST_ASSERT_EQUAL_UINT32(100u, fake_runCount[1]);
	TEST_ASSERT_EQUAL_UINT32(10u, fake_runCount[2]);
	TEST_ASSERT_EQUAL_UINT32(0u, Os_GetOverrunCount());
}


/* 첫 실행 지연(offset) 전에는 태스크가 실행되지 않음 */
static void test_offset_delays_first_run(void)
{
	run_for(0u, 5u);

	TEST_ASSERT_EQUAL_UINT32(1u, fake_runCount[1]);	// 1ms 시점에 첫 실행
	TEST_ASSERT_EQUAL_UINT32(0u, fake_runCount[2]);	// 5ms 시점 전이라 아직 없음
}


/* 태스크가 주기보다 오래 걸리면 넘김이 기록되고, 밀린 만큼 몰아서 실행하지 않음 */
static void test_overrun_is_counted(void)
{
	fake_busyMs = 15u;
	run_for(0u, 100u);

	TEST_ASSERT_TRUE(Os_GetOverrunCount() > 0u);
	TEST_ASSERT_TRUE(fake_runCount[1] <= 100u);
}


int main(void)
{
	UNITY_BEGIN();
	RUN_TEST(test_periods_are_kept);
	RUN_TEST(test_tick_wraparound);
	RUN_TEST(test_offset_delays_first_run);
	RUN_TEST(test_overrun_is_counted);
	return UNITY_END();
}
