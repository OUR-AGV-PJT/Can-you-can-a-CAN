/* Os 태스크 표 설정 (README 5.2 STM32 태스크 구성) */
#ifndef OS_CFG_H
#define OS_CFG_H

#include "Os.h"

#define OS_TASK_COUNT	(3u)	// 등록된 주기 태스크 수

/* 주기 태스크 표 (Os_Cfg.c에서 정의) */
extern const Os_TaskConfigType Os_TaskTable[OS_TASK_COUNT];

#endif /* OS_CFG_H */
