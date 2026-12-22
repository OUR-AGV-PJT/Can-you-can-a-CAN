/* DriveCtrl 설정: 출력 제한·램프·좌우 보정 (README F5) */
#ifndef DRIVECTRL_CFG_H
#define DRIVECTRL_CFG_H

#define DRIVECTRL_OUTPUT_MAX_PCT	(80)	// 모터 출력 상한 (%, 전진 방향)
#define DRIVECTRL_REVERSE_MAX_PCT	(30)	// 후진 출력 상한 (%, 뒤쪽 장애물 센서가 없어 천천히만 후진)
#define DRIVECTRL_RAMP_STEP_PCT		(5)		// 10ms마다 바꿀 수 있는 최대 출력 변화 (0 → 80%에 160ms)
#define DRIVECTRL_SLOW_START_MM		(100u)	// 앞 거리가 이보다 가까우면 전진 감속 시작 (10cm)
#define DRIVECTRL_SLOW_END_MM		(50u)	// 이 거리에서 가장 느림 (SafetyMgr 정지 거리와 같게)
#define DRIVECTRL_SLOW_MIN_PCT		(30)	// 감속해도 빠른 쪽 바퀴는 이 출력까지만 줄임 (더 낮으면 멈춰 버릴 수 있음)
#define DRIVECTRL_STEER_DIV			(2)		// 조향 반영: 좌 = 속도 + 조향/2, 우 = 속도 - 조향/2
#define DRIVECTRL_LEFT_GAIN_PCT		(100)	// 왼쪽 모터 보정 (직진이 휘면 조정)
#define DRIVECTRL_RIGHT_GAIN_PCT	(100)	// 오른쪽 모터 보정

/* 후진 상한은 전체 출력 상한보다 클 수 없음 */
#if (DRIVECTRL_REVERSE_MAX_PCT > DRIVECTRL_OUTPUT_MAX_PCT) || (DRIVECTRL_REVERSE_MAX_PCT < 0)
#error "DRIVECTRL_REVERSE_MAX_PCT는 0 ~ DRIVECTRL_OUTPUT_MAX_PCT 사이여야 합니다"
#endif

/* 감속 구간의 시작은 끝보다 멀어야 함 */
#if (DRIVECTRL_SLOW_START_MM <= DRIVECTRL_SLOW_END_MM)
#error "DRIVECTRL_SLOW_START_MM은 DRIVECTRL_SLOW_END_MM보다 커야 합니다"
#endif

#endif /* DRIVECTRL_CFG_H */
