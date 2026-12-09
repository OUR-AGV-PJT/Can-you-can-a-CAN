/*
 * I2c — I2C 마스터 드라이버 (MCAL)
 *
 * 장치 주소와 레지스터 주소를 받아 읽고 씁니다. 장치별 해석(PCA9685, MPU-6050)은 위층(IoHwAb)이 합니다.
 * - 보드용: I2C1 HAL (PB6 SCL, PB7 SDA, 100kHz), 시간 제한 후 실패 반환
 * - PC용 : PCA9685(0x60)·MPU-6050(0x68)을 흉내 내는 가상 장치 (SIL 입력 파일로 값·고장 주입)
 */
#ifndef MCAL_I2C_H
#define MCAL_I2C_H

#include "Std_Types.h"

#define I2C_TIMEOUT_MS		(2u)	// 한 번 전송의 최대 대기 시간

/* 레지스터 reg부터 length 바이트 쓰기 (7비트 장치 주소) */
Std_ReturnType I2c_Write(uint8 devAddr, uint8 reg, const uint8 *data, uint8 length);


/* 레지스터 reg부터 length 바이트 읽기 */
Std_ReturnType I2c_Read(uint8 devAddr, uint8 reg, uint8 *data, uint8 length);

#endif /* MCAL_I2C_H */
