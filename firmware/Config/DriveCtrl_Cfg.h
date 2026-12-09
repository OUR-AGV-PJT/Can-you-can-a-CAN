/* DriveCtrl 설정: 출력 제한·램프·좌우 보정 (README F5) */
#ifndef DRIVECTRL_CFG_H
#define DRIVECTRL_CFG_H

#define DRIVECTRL_OUTPUT_MAX_PCT	(80)	// 모터 출력 상한 (%)
#define DRIVECTRL_RAMP_STEP_PCT		(5)		// 10ms마다 바꿀 수 있는 최대 출력 변화 (0 → 80%에 160ms)
#define DRIVECTRL_STEER_DIV			(2)		// 조향 반영: 좌 = 속도 + 조향/2, 우 = 속도 - 조향/2
#define DRIVECTRL_LEFT_GAIN_PCT		(100)	// 왼쪽 모터 보정 (직진이 휘면 조정)
#define DRIVECTRL_RIGHT_GAIN_PCT	(100)	// 오른쪽 모터 보정

#endif /* DRIVECTRL_CFG_H */
