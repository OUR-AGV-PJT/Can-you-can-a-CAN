/*
 * ecu_sim — PC(SIL)용 시작점
 *
 * 보드 main.c와 같은 순서로 초기화하고 스케줄러를 돌립니다.
 * 보드와 다른 점: Os_Start 대신 Os_RunOnce를 반복해 Ctrl+C로 끝낼 수 있고, 1초마다 상태를 출력합니다.
 *
 * 실행: ./ecu_sim            (vcan0)
 *       ECU_CAN_IF=vcan1 ./ecu_sim
 *       ECU_FAULT_LOG=/tmp/fault_log.txt ./ecu_sim   (고장 기록 파일, 기본 fault_log.txt)
 *
 * 고장 기록(#85): 보드는 파일 시스템이 없어 PC 도구가 블루투스로 가져가 저장하지만,
 * SIL은 PC에서 돌므로 Dem 기록을 바로 txt 파일에 한 줄씩 덧붙입니다. 형식은 tools/diag/agv_diag.py log와 같습니다.
 */
#define _DEFAULT_SOURCE
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>
#include "Std_Types.h"
#include "Mcal_Gpt.h"
#include "Com.h"
#include "Os.h"
#include "Dem.h"
#include "EcuM.h"
#include "Rte.h"

#define SIM_LOOP_SLEEP_US	(200u)		// 한 바퀴 쉬는 시간 (CPU 점유 방지, 1ms보다 짧게)
#define SIM_PRINT_PERIOD_MS	(1000u)		// 상태 출력 주기
#define SIM_FAULT_LOG_DEFAULT	"fault_log.txt"	// 고장 기록 파일 기본 이름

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


// sim_faultText[e] : Dem 이벤트 e의 발생 위치와 원인 (tools/diag/agv_diag.py FAULT_TEXT와 같음)
static const char *const sim_faultText[DEM_EVENT_COUNT][2] = {
	{ "Jetson 통신(CAN)", "하트비트 끊김" },
	{ "초음파 센서(HC-SR04)", "Echo 응답 없음" },
	{ "IMU(MPU-6050)", "I2C 응답 없음" },
	{ "모터 드라이버(PCA9685)", "I2C 쓰기 실패" },
	{ "IMU(MPU-6050)", "기울어짐 지속" },
	{ "IMU(MPU-6050)", "충돌 충격" },
	{ "CAN 컨트롤러", "버스오프" },
};

static uint16 sim_logNextSeq = 1u;		// 다음에 파일로 옮길 Dem 기록 순번


/* 3바이트 고장코드 → U0100 같은 표기 */
static void sim_dtc_text(uint32 dtc, char *out, size_t size)
{
	static const char sys[4] = { 'P', 'C', 'B', 'U' };
	uint8 hi = (uint8)((dtc >> 16) & 0xFFu);

	(void)snprintf(out, size, "%c%X%X%02X", sys[(hi >> 6) & 0x3u], (unsigned)((hi >> 4) & 0x3u),
		(unsigned)(hi & 0xFu), (unsigned)((dtc >> 8) & 0xFFu));
}


/* 측정값 한 줄 (없는 값은 "-") */
static void sim_values_text(const Dem_LogEntryType *e, char *out, size_t size)
{
	char d[16] = "-";
	char r[16] = "-";
	char p[16] = "-";
	char a[16] = "-";
	char h[16] = "-";

	if (e->distanceMm != DEM_LOG_NO_U16) { (void)snprintf(d, sizeof(d), "%umm", (unsigned)e->distanceMm); }
	if (e->rollDeci != DEM_LOG_NO_S16) { (void)snprintf(r, sizeof(r), "%.1fdeg", e->rollDeci / 10.0); }
	if (e->pitchDeci != DEM_LOG_NO_S16) { (void)snprintf(p, sizeof(p), "%.1fdeg", e->pitchDeci / 10.0); }
	if (e->accelMilliG != DEM_LOG_NO_U16) { (void)snprintf(a, sizeof(a), "%umg", (unsigned)e->accelMilliG); }
	if (e->heartbeatAgeMs != DEM_LOG_NO_U16) { (void)snprintf(h, sizeof(h), "%ums", (unsigned)e->heartbeatAgeMs); }
	(void)snprintf(out, size, "거리=%s 롤=%s 피치=%s 가속도=%s 하트비트경과=%s", d, r, p, a, h);
}


/* 새 Dem 고장 기록을 txt 파일 끝에 한 줄씩 덧붙임 (#85) */
static void sim_flush_fault_log(void)
{
	Dem_LogEntryType e;
	FILE *f = NULL;
	const char *path = getenv("ECU_FAULT_LOG");

	while (Dem_GetLogEntry(sim_logNextSeq, &e) == E_OK) {
		struct timeval tv;
		struct tm tmv;
		char when[32];
		char dtc[8];
		char values[128];
		const char *where = (e.eventId < DEM_EVENT_COUNT) ? sim_faultText[e.eventId][0] : "?";
		const char *why = (e.eventId < DEM_EVENT_COUNT) ? sim_faultText[e.eventId][1] : "?";

		if (f == NULL) {
			f = fopen((path != NULL) ? path : SIM_FAULT_LOG_DEFAULT, "a");
			if (f == NULL) {
				return;
			}
		}
		(void)gettimeofday(&tv, NULL);
		(void)localtime_r(&tv.tv_sec, &tmv);
		(void)strftime(when, sizeof(when), "%Y-%m-%d %H:%M:%S", &tmv);
		sim_dtc_text(Dem_GetDtcCode(e.eventId), dtc, sizeof(dtc));
		sim_values_text(&e, values, sizeof(values));
		(void)fprintf(f, "%s.%03ld | +%ums | #%u | %s | %s | %s | %s | %s\n", when, (long)(tv.tv_usec / 1000),
			(unsigned)e.timeMs, (unsigned)e.seq, dtc, (e.failed == TRUE) ? "발생" : "해소", where, why, values);
		sim_logNextSeq = (uint16)(e.seq + 1u);
	}
	if (f != NULL) {
		(void)fclose(f);
	}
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
		sim_flush_fault_log();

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
