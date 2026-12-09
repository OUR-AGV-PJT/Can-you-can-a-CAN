/* Pca9685 — 16채널 PWM 칩 드라이버 (I2C, 레지스터 단위) */
#ifndef PCA9685_H
#define PCA9685_H

#include "Std_Types.h"

#define PCA9685_PWM_MAX		(4095u)		// 12비트 PWM 최댓값

/* 잠자기 → 주파수 설정 → 깨우기 → 모든 채널 끄기 */
Std_ReturnType Pca9685_Init(uint8 devAddr, uint8 prescale);


/* 채널 PWM 듀티 (0: 완전 끔, 4095: 완전 켬) */
Std_ReturnType Pca9685_SetDuty(uint8 devAddr, uint8 channel, uint16 duty);


/* 모든 채널 즉시 끔 */
Std_ReturnType Pca9685_AllOff(uint8 devAddr);

#endif /* PCA9685_H */
