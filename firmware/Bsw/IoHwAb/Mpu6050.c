/* Mpu6050 — 6축 IMU 드라이버 */
#include "Mpu6050.h"
#include "Mcal_I2c.h"

#define MPU6050_REG_CONFIG			(0x1Au)
#define MPU6050_REG_ACCEL_CONFIG	(0x1Cu)
#define MPU6050_REG_ACCEL_XOUT_H	(0x3Bu)
#define MPU6050_REG_PWR_MGMT_1		(0x6Bu)
#define MPU6050_REG_WHO_AM_I		(0x75u)

#define MPU6050_WHO_AM_I_VALUE		(0x68u)
#define MPU6050_PWR_CLK_PLL_X		(0x01u)		// 잠자기 해제, 자이로 X 기준 클록
#define MPU6050_DLPF_44HZ			(0x03u)
#define MPU6050_ACCEL_FS_8G			(0x10u)		// AFS_SEL = 2
#define MPU6050_LSB_PER_G			(4096)		// ±8g 범위의 1g 값


/* 레지스터 한 개 쓰기 */
static Std_ReturnType mpu_write_reg(uint8 devAddr, uint8 reg, uint8 value)
{
	return I2c_Write(devAddr, reg, &value, 1u);
}


/* 원시값(큰 바이트 먼저)을 1/1000 g로 변환 */
static sint16 mpu_to_milli_g(const uint8 *raw)
{
	sint16 value = (sint16)(((uint16)raw[0] << 8) | (uint16)raw[1]);

	return (sint16)(((sint32)value * 1000) / MPU6050_LSB_PER_G);
}


/* 깨우기, 가속도 ±8g, 저역 필터 44Hz, WHO_AM_I 확인 */
Std_ReturnType Mpu6050_Init(uint8 devAddr)
{
	uint8 who = 0u;

	if (I2c_Read(devAddr, MPU6050_REG_WHO_AM_I, &who, 1u) != E_OK) {
		return E_NOT_OK;
	}
	if (who != MPU6050_WHO_AM_I_VALUE) {
		return E_NOT_OK;
	}
	if ((mpu_write_reg(devAddr, MPU6050_REG_PWR_MGMT_1, MPU6050_PWR_CLK_PLL_X) != E_OK)
			|| (mpu_write_reg(devAddr, MPU6050_REG_CONFIG, MPU6050_DLPF_44HZ) != E_OK)
			|| (mpu_write_reg(devAddr, MPU6050_REG_ACCEL_CONFIG, MPU6050_ACCEL_FS_8G) != E_OK)) {
		return E_NOT_OK;
	}
	return E_OK;
}


/* 가속도 X·Y·Z (1/1000 g) */
Std_ReturnType Mpu6050_ReadAccelMilliG(uint8 devAddr, sint16 *x, sint16 *y, sint16 *z)
{
	// raw[i] : ACCEL_XOUT_H, XOUT_L, YOUT_H, YOUT_L, ZOUT_H, ZOUT_L
	uint8 raw[6];

	if ((x == NULL_PTR) || (y == NULL_PTR) || (z == NULL_PTR)) {
		return E_NOT_OK;
	}
	if (I2c_Read(devAddr, MPU6050_REG_ACCEL_XOUT_H, raw, 6u) != E_OK) {
		return E_NOT_OK;
	}
	*x = mpu_to_milli_g(&raw[0]);
	*y = mpu_to_milli_g(&raw[2]);
	*z = mpu_to_milli_g(&raw[4]);
	return E_OK;
}
