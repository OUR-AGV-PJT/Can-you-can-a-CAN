/*
 * ecu_sim — PC(SIL)용 시작점
 *
 * 보드 main.c와 같은 순서로 초기화하고 스케줄러를 돌립니다.
 * 보드와 다른 점: Os_Start 대신 Os_RunOnce를 반복해 Ctrl+C로 끝낼 수 있고, 1초마다 상태를 출력합니다.
 *
 * 실행: ./ecu_sim            (vcan0)
 *       ECU_CAN_IF=vcan1 ./ecu_sim
 */
#define _DEFAULT_SOURCE
#include <signal.h>
#include <stdio.h>
#include <time.h>
#include "Std_Types.h"
#include "Mcal_Gpt.h"
#include "Com.h"
#include "Os.h"
#include "EcuM.h"
#include "Rte.h"

#define SIM_LOOP_SLEEP_US	(200u)		// 한 바퀴 쉬는 시간 (CPU 점유 방지, 1ms보다 짧게)
#define SIM_PRINT_PERIOD_MS	(1000u)		// 상태 출력 주기

static volatile sig_atomic_t sim_running = 1;	// Ctrl+C로 0이 됨


/* Ctrl+C 처리 */
static void sim_on_signal(int sig)
{
	(void)sig;
	sim_running = 0;
}


/* 짧게 쉼 */
static void sim_sleep_us(uint32 us)
{
	struct timespec ts = { 0, (long)us * 1000L };

	(void)nanosleep(&ts, NULL);
}


/* 수신 상태 한 줄 출력 (SIL 확인용) */
static void sim_print_status(void)
{
	Com_DriveCmdType cmd;
	uint32 hbAge;
	uint8 jetson;

	// stateName[s] : 안전 상태 s의 이름 (Rte.h RTE_SAFETY_*)
	static const char *const stateName[] = { "INIT", "READY", "DRIVE", "ESTOP", "FAULT" };
	Rte_SafetyStateType state = RTE_SAFETY_INIT;
	Rte_EstopStatusType estop = { FALSE, RTE_ESTOP_NONE };

	(void)Rte_Read_SafetyState(&state);
	(void)Rte_Read_EstopStatus(&estop);
	printf("[%6u ms] STATE=%s estop=%u cause=%u | ", (unsigned)Gpt_GetTickMs(),
		(state <= RTE_SAFETY_FAULT) ? stateName[state] : "?", (unsigned)estop.active, (unsigned)estop.cause);
	if (Com_GetDriveCmd(&cmd) == E_OK) {
		printf("DRIVE speed=%d%% steer=%d%% mode=%u | ", cmd.targetSpeedPct, cmd.steeringPct, cmd.driveMode);
	}
	else {
		printf("DRIVE 없음 | ");
	}
	if ((Com_GetHeartbeatAgeMs(&hbAge) == E_OK) && (Com_GetJetsonState(&jetson) == E_OK)) {
		printf("HB age=%ums state=%u | ", (unsigned)hbAge, jetson);
	}
	else {
		printf("HB 없음 | ");
	}
	printf("cntErr=%u ovf=%u overrun=%u\n", (unsigned)Com_GetCounterErrorCount(),
		(unsigned)Com_GetRxOverflowCount(), (unsigned)Os_GetOverrunCount());
	fflush(stdout);
}


int main(void)
{
	uint32 lastPrintMs;

	(void)signal(SIGINT, sim_on_signal);
	(void)signal(SIGTERM, sim_on_signal);

	if (EcuM_Init() != E_OK) {
		return 1;
	}
	Rte_Start();

	lastPrintMs = Gpt_GetTickMs();
	while (sim_running != 0) {
		Os_RunOnce();

		/* 1초마다 상태 출력 */
		if ((Gpt_GetTickMs() - lastPrintMs) >= SIM_PRINT_PERIOD_MS) {
			lastPrintMs += SIM_PRINT_PERIOD_MS;
			sim_print_status();
		}
		sim_sleep_us(SIM_LOOP_SLEEP_US);
	}
	printf("ecu_sim 종료\n");
	return 0;
}
