/*
 * SafetyMgr — 안전 상태 관리 (App, README 5.3 안전 상태 머신)
 *
 * INIT → READY → DRIVE ↔ READY, DRIVE → ESTOP → READY, 각 상태 → FAULT → READY
 * - ESTOP 원인: 장애물 근접, 하트비트 끊김, Jetson 정지 요청
 * - ESTOP 해제: 원인이 모두 해소되고, Jetson이 DriveMode=STOP 명령을 보내야 함 (임의 재출발 방지)
 * - FAULT 원인: 센서·모터 드라이버 고장, 기울어짐·충돌 → 진단 PC에서 원인 해소 후 고장코드 삭제로 READY
 * - 충돌·기울기만 안전 조건 확인 후 B1 2초 누름 → 뗌 → 새 STOP으로 READY 가능 (이력 보존)
 */
#ifndef SAFETYMGR_H
#define SAFETYMGR_H

#include "Rte.h"

/* INIT 상태로 시작 */
void SafetyMgr_Init(void);


/* 10ms 태스크: 입력을 읽어 상태 전이, 안전 상태·비상정지·ECU 상태 출력 */
void SafetyMgr_Run10ms(void);

#endif /* SAFETYMGR_H */
