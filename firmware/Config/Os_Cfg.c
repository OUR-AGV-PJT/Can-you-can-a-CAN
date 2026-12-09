/* Os 태스크 표와 태스크 본문 (README 5.2 STM32 태스크 구성) */
#include "Os_Cfg.h"
#include "Mcal_Can.h"
#include "Mcal_Wdg.h"
#include "Com.h"
#include "Dem.h"
#include "Dcm.h"
#include "IoHwAb.h"
#include "SafetyMgr.h"
#include "DriveCtrl.h"
#include "Monitor.h"

/* 1ms 태스크: CAN 수신 폴링 (PC용, 보드는 인터럽트라 빈 함수) */
static void Task_1ms(void)
{
	Can_MainFunction_Read();
}


/*
 * 10ms 태스크: 수신 해석 → 센서 측정 → 감시 → 안전 판단 → 모터 출력 → 상태 송신
 * 순서가 바뀌면 한 주기 늦은 값으로 판단하므로 이 순서를 유지
 */
static void Task_10ms(void)
{
	Com_MainFunctionRx();		// CAN 명령·하트비트 해석
	IoHwAb_MainFunction();		// 초음파 측정 진행, IMU 읽기
	Monitor_Run10ms();			// 기울기·충격 판단, SENSOR_STATUS 값
	SafetyMgr_Run10ms();		// 안전 상태 전이, ESTOP·ECU 상태
	DriveCtrl_Run10ms();		// 모터 출력 (램프·즉시 정지)
	Com_MainFunctionTx();		// 상태 메시지 송신
}


/* 100ms 태스크: 진단 요청 처리, 고장코드 개수 반영, 워치독 갱신 */
static void Task_100ms(void)
{
	Dcm_MainFunction();			// BLE 진단 요청 처리
	Dem_MainFunction();			// 활성 고장코드 개수 → ECU_STATUS
	Wdg_Trigger();				// 워치독 갱신 (0.8초 안에 다시 와야 함)
}


// Os_TaskTable[i] : i번째 태스크의 함수, 주기(ms), 첫 실행 지연(ms)
const Os_TaskConfigType Os_TaskTable[OS_TASK_COUNT] = {
	{ Task_1ms,     1u, 0u },
	{ Task_10ms,   10u, 1u },	// 1ms 태스크와 같은 시각에 겹치지 않게 1ms 늦춤
	{ Task_100ms, 100u, 5u },	// 10ms 태스크와 겹치지 않게 5ms 늦춤
};
