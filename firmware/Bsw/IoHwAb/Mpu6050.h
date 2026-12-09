/* Mpu6050 — 6축 IMU 드라이버 (가속도만 사용, ±8g) */
#ifndef MPU6050_H
#define MPU6050_H

#include "Std_Types.h"

/* 깨우기, 가속도 ±8g, 저역 필터 44Hz, WHO_AM_I 확인 */
Std_ReturnType Mpu6050_Init(uint8 devAddr);


/* 가속도 X·Y·Z (1/1000 g 단위) */
Std_ReturnType Mpu6050_ReadAccelMilliG(uint8 devAddr, sint16 *x, sint16 *y, sint16 *z);

#endif /* MPU6050_H */
