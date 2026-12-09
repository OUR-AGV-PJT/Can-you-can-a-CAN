/* Os 태스크 표와 태스크 본문 (README 5.2 STM32 태스크 구성) */
#include "Os_Cfg.h"
#include "Mcal_Can.h"
#include "Com.h"

/* 1ms 태스크: 스케줄러 기준 시간 관리 */
static void Task_1ms(void)
{
	Can_MainFunction_Read();	// PC용 수신 폴링 (보드는 빈 함수)
}


/*
 * 10ms 태스크: CAN 수신 처리, 초음파·하트비트 판단, 안전 상태 갱신,
 * 모터 출력 명령, 상태 메시지 송신
 */
static void Task_10ms(void)
{
	Com_MainFunctionRx();	// 수신 메시지 해석
	/* 추가 예정: SafetyMgr_Run10ms, DriveCtrl_Run10ms (#49, #51, #52) */
	Com_MainFunctionTx();	// 상태 메시지 송신
}


/* 100ms 태스크: 진단, 고장코드 갱신, 최근 상태 보관, ECU 상태 송신, 워치독 갱신 */
static void Task_100ms(void)
{
	/* 추가 예정: Dcm_MainFunction, Dem_MainFunction, LogMgr_Run100ms, Wdg_Trigger */
}


// Os_TaskTable[i] : i번째 태스크의 함수, 주기(ms), 첫 실행 지연(ms)
const Os_TaskConfigType Os_TaskTable[OS_TASK_COUNT] = {
	{ Task_1ms,     1u, 0u },
	{ Task_10ms,   10u, 1u },	// 1ms 태스크와 같은 시각에 겹치지 않게 1ms 늦춤
	{ Task_100ms, 100u, 5u },	// 10ms 태스크와 겹치지 않게 5ms 늦춤
};
