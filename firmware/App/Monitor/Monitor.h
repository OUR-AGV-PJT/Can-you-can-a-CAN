/*
 * Monitor — 센서·자세 감시 (App, README F9)
 *
 * IMU로 기울어짐(30도 초과 0.5초 지속)과 충돌 충격(1g에서 1.5g 넘게 벗어난 값이 2회 연속)을 판단하고,
 * 전방 거리·롤·피치를 SENSOR_STATUS로 내보냅니다. IMU 응답이 없으면 고장으로 보고합니다.
 */
#ifndef MONITOR_H
#define MONITOR_H

#include "Rte.h"

/* 판단 상태 초기화 */
void Monitor_Init(void);


/* 10ms 태스크 */
void Monitor_Run10ms(void);

#endif /* MONITOR_H */
