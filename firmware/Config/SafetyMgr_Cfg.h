/* SafetyMgr 설정: 안전 판단 기준 (README F6, F7, 5.3) */
#ifndef SAFETYMGR_CFG_H
#define SAFETYMGR_CFG_H

#define SAFETYMGR_PERIOD_MS			(10u)	// 호출 주기 (Os 10ms 태스크)
#define SAFETYMGR_INIT_TIME_MS		(300u)	// INIT에서 센서가 첫 값을 낼 때까지 기다리는 시간
#define SAFETYMGR_HB_TIMEOUT_MS		(200u)	// 하트비트 이 시간 이상 없으면 끊김 (199ms는 정상)
#define SAFETYMGR_CMD_TIMEOUT_MS	(200u)	// 주행 명령 이 시간 이상 없으면 STOP으로 간주
#define SAFETYMGR_STOP_DIST_MM		(50u)	// 이 거리 미만이면 장애물 비상정지 (5cm)
#define SAFETYMGR_CLEAR_DIST_MM		(70u)	// 이 거리 이상이 되어야 장애물 해소 (히스테리시스)
#define SAFETYMGR_CLEAR_TIME_MS		(200u)	// 해소 거리가 이 시간 이어져야 해소 (측정 3번 이상, 한 번 튄 값으로 풀리지 않게)

#define SAFETYMGR_BUTTON_HOLD_MS (2000u)
#define SAFETYMGR_BUTTON_DEBOUNCE_MS (30u)

#endif /* SAFETYMGR_CFG_H */
