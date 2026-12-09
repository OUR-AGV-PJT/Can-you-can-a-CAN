/* Pca9685 — 16채널 PWM 칩 드라이버 */
#include "Pca9685.h"
#include "Mcal_I2c.h"

#define PCA9685_REG_MODE1		(0x00u)
#define PCA9685_REG_MODE2		(0x01u)
#define PCA9685_REG_LED0_ON_L	(0x06u)		// 채널 n은 0x06 + 4n부터 ON_L, ON_H, OFF_L, OFF_H
#define PCA9685_REG_ALL_ON_L	(0xFAu)
#define PCA9685_REG_PRESCALE	(0xFEu)

#define PCA9685_MODE1_SLEEP		(0x10u)		// 발진기 정지 (주파수 설정 가능)
#define PCA9685_MODE1_AI		(0x20u)		// 레지스터 주소 자동 증가
#define PCA9685_MODE2_OUTDRV	(0x04u)		// 토템폴 출력
#define PCA9685_FULL_BIT		(0x10u)		// ON_H 또는 OFF_H의 4번 비트: 완전 켬·끔


/* 레지스터 한 개 쓰기 */
static Std_ReturnType pca_write_reg(uint8 devAddr, uint8 reg, uint8 value)
{
	return I2c_Write(devAddr, reg, &value, 1u);
}


/* 잠자기 → 주파수 설정 → 깨우기 → 모든 채널 끄기 */
Std_ReturnType Pca9685_Init(uint8 devAddr, uint8 prescale)
{
	Std_ReturnType ret = E_OK;

	ret |= pca_write_reg(devAddr, PCA9685_REG_MODE1, PCA9685_MODE1_SLEEP);
	ret |= pca_write_reg(devAddr, PCA9685_REG_PRESCALE, prescale);
	ret |= pca_write_reg(devAddr, PCA9685_REG_MODE2, PCA9685_MODE2_OUTDRV);
	ret |= pca_write_reg(devAddr, PCA9685_REG_MODE1, PCA9685_MODE1_AI);
	ret |= Pca9685_AllOff(devAddr);
	return (ret == E_OK) ? E_OK : E_NOT_OK;
}


/* 채널 PWM 듀티 */
Std_ReturnType Pca9685_SetDuty(uint8 devAddr, uint8 channel, uint16 duty)
{
	// regs[i] : ON_L, ON_H, OFF_L, OFF_H
	uint8 regs[4] = { 0u, 0u, 0u, 0u };

	if (channel > 15u) {
		return E_NOT_OK;
	}

	/* 0과 최댓값은 완전 끔·켬 비트로, 그 사이는 OFF 시점으로 듀티 지정 */
	if (duty == 0u) {
		regs[3] = PCA9685_FULL_BIT;
	}
	else if (duty >= PCA9685_PWM_MAX) {
		regs[1] = PCA9685_FULL_BIT;
	}
	else {
		regs[2] = (uint8)(duty & 0xFFu);
		regs[3] = (uint8)((duty >> 8) & 0x0Fu);
	}
	return I2c_Write(devAddr, (uint8)(PCA9685_REG_LED0_ON_L + (4u * channel)), regs, 4u);
}


/* 모든 채널 즉시 끔 */
Std_ReturnType Pca9685_AllOff(uint8 devAddr)
{
	// regs[i] : ALL_LED ON_L, ON_H, OFF_L, OFF_H
	const uint8 regs[4] = { 0u, 0u, 0u, PCA9685_FULL_BIT };

	return I2c_Write(devAddr, PCA9685_REG_ALL_ON_L, regs, 4u);
}
