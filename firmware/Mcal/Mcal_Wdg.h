/*
 * Wdg — 워치독 (MCAL)
 *
 * 정해진 시간 안에 Wdg_Trigger가 불리지 않으면 칩을 리셋합니다 (README F7).
 * - 보드용: IWDG, 약 0.8초 (CubeMX MX_IWDG_Init에서 시작), 100ms 태스크에서 갱신
 * - PC용 : 할 일 없음
 */
#ifndef MCAL_WDG_H
#define MCAL_WDG_H

#include "Std_Types.h"

/* 워치독 갱신 */
void Wdg_Trigger(void);

#endif /* MCAL_WDG_H */
