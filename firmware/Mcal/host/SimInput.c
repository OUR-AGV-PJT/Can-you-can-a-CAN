/* SimInput — SIL 입력 파일 읽기 (PC 전용) */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "SimInput.h"

#define SIM_INPUT_DEFAULT_PATH	"/tmp/ecu_sim_input"
#define SIM_INPUT_MAX_ITEMS		(16u)		// 읽을 수 있는 항목 수
#define SIM_INPUT_NAME_LEN		(24u)		// 이름 최대 길이
#define SIM_INPUT_CHECK_MS		(50u)		// 파일 변경 확인 간격

/* 항목 한 개 */
typedef struct {
	char	name[SIM_INPUT_NAME_LEN];
	sint32	value;
} sim_ItemType;

// sim_items[i] : 파일에서 읽은 i번째 "이름=값"
static sim_ItemType sim_items[SIM_INPUT_MAX_ITEMS];

static uint8 sim_itemCount;		// 읽은 항목 수
static uint64 sim_lastCheckMs;	// 마지막 확인 시각


/* 단조 시계 (ms) */
static uint64 sim_now_ms(void)
{
	struct timespec ts;

	(void)clock_gettime(CLOCK_MONOTONIC, &ts);
	return ((uint64)ts.tv_sec * 1000u) + ((uint64)ts.tv_nsec / 1000000u);
}


/* 파일 전체를 다시 읽음 */
static void sim_load(const char *path)
{
	FILE *fp = fopen(path, "r");
	char line[64];
	char name[SIM_INPUT_NAME_LEN];
	long value;

	sim_itemCount = 0u;
	if (fp == NULL) {
		return;
	}
	while ((fgets(line, sizeof(line), fp) != NULL) && (sim_itemCount < SIM_INPUT_MAX_ITEMS)) {
		/* "이름=값" 형식만 받음 */
		if (sscanf(line, " %23[^= ] = %ld", name, &value) == 2) {
			(void)strncpy(sim_items[sim_itemCount].name, name, SIM_INPUT_NAME_LEN - 1u);
			sim_items[sim_itemCount].name[SIM_INPUT_NAME_LEN - 1u] = '\0';
			sim_items[sim_itemCount].value = (sint32)value;
			sim_itemCount++;
		}
	}
	(void)fclose(fp);
}


/* 50ms마다 파일을 다시 읽음 (파일이 작아 부담 없음, 없으면 모든 값이 기본값) */
static void sim_refresh(void)
{
	const char *path = getenv("ECU_SIM_INPUT");
	uint64 now = sim_now_ms();

	if ((now - sim_lastCheckMs) < SIM_INPUT_CHECK_MS) {
		return;
	}
	sim_lastCheckMs = now;
	if (path == NULL) {
		path = SIM_INPUT_DEFAULT_PATH;
	}
	sim_load(path);
}


/* 이름에 해당하는 값 */
sint32 SimInput_Get(const char *name, sint32 defaultValue)
{
	uint8 i;

	sim_refresh();
	for (i = 0u; i < sim_itemCount; i++) {
		if (strcmp(sim_items[i].name, name) == 0) {
			return sim_items[i].value;
		}
	}
	return defaultValue;
}
