/*
 * I2c — I2C 드라이버, PC용 가상 장치
 *
 * 0x60 PCA9685: 쓴 레지스터 값을 보관 (motor_drv_fail=1이면 응답 없음)
 * 0x68 MPU-6050: WHO_AM_I와 가속도를 SIL 입력(roll_deci, pitch_deci, accel_scale_pct)으로 만들어 돌려줌
 *               (imu_fail=1이면 응답 없음)
 */
#include <math.h>
#include "Mcal_I2c.h"
#include "SimInput.h"

#define I2C_SIM_PCA9685_ADDR		(0x60u)
#define I2C_SIM_MPU6050_ADDR		(0x68u)
#define I2C_SIM_REG_COUNT			(256u)		// 장치마다 8비트 레지스터 공간

#define I2C_SIM_MPU_ACCEL_XOUT_H	(0x3Bu)
#define I2C_SIM_MPU_ACCEL_CONFIG	(0x1Cu)
#define I2C_SIM_MPU_WHO_AM_I		(0x75u)
#define I2C_SIM_MPU_WHO_AM_I_VALUE	(0x68u)
#define I2C_SIM_DEG_TO_RAD			(3.14159265358979 / 180.0)

/* 가상 IMU 장착 각도 (0.1 deg): 실차처럼 기울어 붙은 센서를 흉내 냄, Config/IoHwAb_Cfg.h의 장착 각도와 같게 둠 */
#define I2C_SIM_MPU_MOUNT_ROLL_DECI		(-24)
#define I2C_SIM_MPU_MOUNT_PITCH_DECI	(195)

// i2c_pcaRegs[r] : 가상 PCA9685의 r번 레지스터 값
static uint8 i2c_pcaRegs[I2C_SIM_REG_COUNT];

// i2c_mpuRegs[r] : 가상 MPU-6050의 r번 레지스터 값 (설정 레지스터 보관용)
static uint8 i2c_mpuRegs[I2C_SIM_REG_COUNT];


/* 가속도 범위 설정(AFS_SEL)에 따른 1g당 값 */
static double i2c_mpu_lsb_per_g(void)
{
	uint8 afsSel = (uint8)((i2c_mpuRegs[I2C_SIM_MPU_ACCEL_CONFIG] >> 3) & 0x03u);

	return 16384.0 / (double)(1u << afsSel);	// ±2g 16384, ±4g 8192, ±8g 4096, ±16g 2048
}


/* -32768 ~ 32767로 자른 값을 큰 바이트 먼저 두 칸에 기록 */
static void i2c_put_int16(uint8 *dst, double value)
{
	sint32 v = (sint32)lround(value);

	if (v > 32767) {
		v = 32767;
	}
	else if (v < -32768) {
		v = -32768;
	}
	dst[0] = (uint8)(((uint32)v >> 8) & 0xFFu);
	dst[1] = (uint8)((uint32)v & 0xFFu);
}


/* SIL 입력의 차체 롤·피치에 장착 각도를 더한 센서 각도와 크기로 가속도 6바이트(X, Y, Z) 생성 */
static void i2c_mpu_make_accel(uint8 *regs)
{
	double roll = (double)(SimInput_Get("roll_deci", 0) + I2C_SIM_MPU_MOUNT_ROLL_DECI) / 10.0 * I2C_SIM_DEG_TO_RAD;
	double pitch = (double)(SimInput_Get("pitch_deci", 0) + I2C_SIM_MPU_MOUNT_PITCH_DECI) / 10.0 * I2C_SIM_DEG_TO_RAD;
	double scale = (double)SimInput_Get("accel_scale_pct", 100) / 100.0 * i2c_mpu_lsb_per_g();

	i2c_put_int16(&regs[0], -sin(pitch) * scale);
	i2c_put_int16(&regs[2], sin(roll) * cos(pitch) * scale);
	i2c_put_int16(&regs[4], cos(roll) * cos(pitch) * scale);
}


/* 레지스터 reg부터 length 바이트 쓰기 */
Std_ReturnType I2c_Write(uint8 devAddr, uint8 reg, const uint8 *data, uint8 length)
{
	uint8 *regs;
	uint16 i;

	if ((data == NULL_PTR) || (length == 0u)) {
		return E_NOT_OK;
	}
	if ((devAddr == I2C_SIM_PCA9685_ADDR) && (SimInput_Get("motor_drv_fail", 0) == 0)) {
		regs = i2c_pcaRegs;
	}
	else if ((devAddr == I2C_SIM_MPU6050_ADDR) && (SimInput_Get("imu_fail", 0) == 0)) {
		regs = i2c_mpuRegs;
	}
	else {
		return E_NOT_OK;	// 없는 장치 또는 고장 주입
	}
	for (i = 0u; i < length; i++) {
		regs[(uint8)(reg + i)] = data[i];
	}
	return E_OK;
}


/* 레지스터 reg부터 length 바이트 읽기 */
Std_ReturnType I2c_Read(uint8 devAddr, uint8 reg, uint8 *data, uint8 length)
{
	uint8 view[I2C_SIM_REG_COUNT];
	const uint8 *regs;
	uint16 i;

	if ((data == NULL_PTR) || (length == 0u)) {
		return E_NOT_OK;
	}
	if ((devAddr == I2C_SIM_PCA9685_ADDR) && (SimInput_Get("motor_drv_fail", 0) == 0)) {
		regs = i2c_pcaRegs;
	}
	else if ((devAddr == I2C_SIM_MPU6050_ADDR) && (SimInput_Get("imu_fail", 0) == 0)) {
		/* 보관한 설정 레지스터에 WHO_AM_I와 현재 가속도를 덮어씀 */
		for (i = 0u; i < I2C_SIM_REG_COUNT; i++) {
			view[i] = i2c_mpuRegs[i];
		}
		view[I2C_SIM_MPU_WHO_AM_I] = I2C_SIM_MPU_WHO_AM_I_VALUE;
		i2c_mpu_make_accel(&view[I2C_SIM_MPU_ACCEL_XOUT_H]);
		regs = view;
	}
	else {
		return E_NOT_OK;
	}
	for (i = 0u; i < length; i++) {
		data[i] = regs[(uint8)(reg + i)];
	}
	return E_OK;
}
