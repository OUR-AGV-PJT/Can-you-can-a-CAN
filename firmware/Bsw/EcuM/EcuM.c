/* EcuM — ECU 시작 관리 (BSW) */
#include "EcuM.h"
#include "Mcal_Gpt.h"
#include "Mcal_Can.h"
#include "Mcal_Uart.h"
#include "IoHwAb.h"
#include "Com.h"
#include "Dem.h"
#include "Dcm.h"
#include "Os.h"
#include "SafetyMgr.h"
#include "DriveCtrl.h"
#include "Monitor.h"

/* 모든 층 초기화 */
Std_ReturnType EcuM_Init(void)
{
	Std_ReturnType ret = E_OK;

	Gpt_Init();

	/* README F5: 시작하면 가장 먼저 모터 정지 명령 */
	IoHwAb_Init();

	Dem_Init();
	Com_Init();
	if (Can_Init() != E_OK) {
		ret = E_NOT_OK;
	}
	(void)Uart_Init();
	Dcm_Init();

	SafetyMgr_Init();
	DriveCtrl_Init();
	Monitor_Init();

	Os_Init();
	return ret;
}
