/*
 * EcuM — ECU 시작 관리 (BSW, AUTOSAR ECU State Manager 축소판)
 *
 * 보드와 PC(SIL)가 같은 순서로 MCAL·BSW를 초기화하도록 한곳에 모읍니다.
 * 순서: 시간 → 모터 정지(가장 먼저, README F5) → 통신 → 진단 → 스케줄러
 * App 초기화는 BSW가 아니라 Rte_Start가 맡습니다 (BSW는 App을 모름, FIRMWARE-RULES 3.1).
 */
#ifndef ECUM_H
#define ECUM_H

#include "Std_Types.h"

/* MCAL·BSW 초기화 (CAN을 열지 못하면 E_NOT_OK) */
Std_ReturnType EcuM_Init(void);

#endif /* ECUM_H */
