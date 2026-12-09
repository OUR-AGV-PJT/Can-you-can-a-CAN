/*
 * Os — 주기 스케줄러 (BSW)
 *
 * Config/Os_Cfg.h의 태스크 표에 등록된 함수를 정해진 주기(1/10/100ms)로 호출합니다.
 * 스레드 없이 한 루프에서 Gpt_GetTickMs()를 보고 차례가 된 태스크를 실행합니다.
 *
 * 다음 실행 시각은 next += period 로 구합니다.
 * 실행이 조금 늦어도(지터) 누적 오차(드리프트)는 생기지 않습니다.
 */
#ifndef OS_H
#define OS_H

#include "Std_Types.h"

/* 주기 태스크로 등록할 함수 형태 (인자·반환값 없음) */
typedef void (*Os_TaskFuncType)(void);

/* 태스크 표 한 줄 */
typedef struct {
	Os_TaskFuncType	func;		// 호출할 함수 (App·Bsw의 MainFunction, RunXms)
	uint32			periodMs;	// 호출 주기 (ms)
	uint32			offsetMs;	// 첫 호출 지연 (ms), 같은 시각에 몰리지 않게 분산
} Os_TaskConfigType;

/* 태스크 표를 읽어 각 태스크의 첫 실행 시각 설정 */
void Os_Init(void);


/* 스케줄러 시작: 내부 while(1)에서 Os_RunOnce()를 반복하며 돌아오지 않음 */
void Os_Start(void);


/* 차례가 된 태스크를 한 번씩 실행 (단위 테스트·SIL에서 한 단계씩 진행할 때 사용) */
void Os_RunOnce(void);


/* 주기를 넘긴 횟수 (태스크 실행이 다음 차례까지 끝나지 않은 경우) */
uint32 Os_GetOverrunCount(void);


/* 부팅 후 경과 시간 (ms), 위층(Rte)이 Gpt를 직접 부르지 않도록 전달 */
uint32 Os_GetTimeMs(void);

#endif /* OS_H */
