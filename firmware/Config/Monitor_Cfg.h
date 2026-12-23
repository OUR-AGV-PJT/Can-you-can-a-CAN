/* Monitor 설정: 기울기·충격 판단 기준 초안 (README F9, 실측 후 조정 #74) */
#ifndef MONITOR_CFG_H
#define MONITOR_CFG_H

#define MONITOR_PERIOD_MS			(10u)	// 호출 주기
#define MONITOR_TILT_ON_DECI		(300)	// 롤·피치 절댓값이 30.0도를 넘으면 기울어짐 후보
#define MONITOR_TILT_OFF_DECI		(250)	// 25.0도 아래로 내려와야 해소 후보
#define MONITOR_TILT_CONFIRM_MS		(500u)	// 후보 상태가 이 시간 이어지면 확정·해소
#define MONITOR_ONE_G_MILLI			(1000)	// 1g
#define MONITOR_SHOCK_MILLI_G		(1500)	// 가속도 크기가 1g에서 1.5g 넘게 벗어나면 충격
#define MONITOR_SHOCK_CONFIRM_COUNT	(2u)		// 연속 이 횟수만큼 넘어야 충돌 (값 하나만 튀는 IMU 읽기 오류 제외)
#define MONITOR_COLLISION_HOLD_MS	(1000u)	// 충격 감지 후 충돌 상태 유지 시간

#endif /* MONITOR_CFG_H */
