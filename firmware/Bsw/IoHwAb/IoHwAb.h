/*
 * IoHwAb — 장치 추상화 (BSW, AUTOSAR I/O Hardware Abstraction 축소판)
 *
 * MCAL(I2c, Icu) 위에서 실제 장치를 물리값으로 다룹니다. Rte는 이 모듈만 부릅니다.
 * - 모터: PCA9685 (jetbot 방식), 좌우 출력 % → 모터마다 속도·방향·전진·후진 채널
 * - 초음파: HC-SR04 거리 mm, 연속 실패 시 고장
 * - IMU: MPU-6050 가속도 → 롤·피치(0.1deg), 가속도 크기(1/1000 g)
 */
#ifndef IOHWAB_H
#define IOHWAB_H

#include "Std_Types.h"

boolean IoHwAb_RecoveryPressed(void);

/* IMU 측정값 */
typedef struct {
	sint16	rollDeci;			// 차체 롤 (0.1 deg, 장착 각도 보정 뒤, +: 오른쪽으로 기울어짐)
	sint16	pitchDeci;			// 차체 피치 (0.1 deg, 장착 각도 보정 뒤, +: 앞이 들림)
	uint16	accelMilliG;		// 가속도 크기 (1/1000 g, 정지 시 약 1000)
} IoHwAb_ImuDataType;

/* 가장 먼저 모터 정지, 초음파 측정 시작, IMU 초기화 (실패한 장치는 이후 읽기에서 E_NOT_OK) */
void IoHwAb_Init(void);


/* 10ms 태스크: 초음파 측정 진행(60ms마다), IMU 읽기 */
void IoHwAb_MainFunction(void);


/* 좌우 모터 출력 (-100 ~ 100 %, 0은 정지·브레이크), 값이 바뀔 때만 I2C로 씀, E_NOT_OK: 3회 연속 쓰기 실패 */
Std_ReturnType IoHwAb_SetMotorOutput(sint8 leftPct, sint8 rightPct);


/* 마지막으로 적용된 출력이 둘 다 0인지 (진단 삭제 조건 등에 사용) */
boolean IoHwAb_IsMotorStopped(void);


/* 전방 거리 (mm, 반사파 없으면 4000), E_NOT_OK: 초음파 고장 */
Std_ReturnType IoHwAb_GetFrontDistanceMm(uint16 *distanceMm);


/* IMU 측정값, E_NOT_OK: IMU 고장 또는 아직 측정 전 */
Std_ReturnType IoHwAb_GetImuData(IoHwAb_ImuDataType *data);

#endif /* IOHWAB_H */
