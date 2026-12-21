/*
 * DriveCtrl — 주행 출력 제어 (App, README F5)
 *
 * DRIVE 상태에서만 Jetson 명령(속도·조향)을 좌우 모터 출력으로 바꿉니다.
 * - 출력 상한 80%, 10ms마다 최대 5%씩 단계 변화(램프)
 * - 후진(음수 출력) 상한 30%: 뒤쪽 센서가 없어 바퀴마다 뒤로 도는 출력을 제한
 * - READY는 램프로 0까지 감속, INIT·ESTOP·FAULT는 램프 없이 즉시 0
 * - 모터 드라이버 쓰기 실패는 고장으로 보고
 */
#ifndef DRIVECTRL_H
#define DRIVECTRL_H

#include "Rte.h"

/* 출력 0으로 시작 */
void DriveCtrl_Init(void);


/* 10ms 태스크 */
void DriveCtrl_Run10ms(void);

#endif /* DRIVECTRL_H */
