/* I2c — I2C 마스터 드라이버, 보드용 (I2C1 HAL) */
#include "Mcal_I2c.h"
#include "stm32f1xx_hal.h"
#include "i2c.h"		// CubeMX 생성: I2C 핸들 hi2c1 선언


/* 전송 오류 뒤 버스가 묶이지 않도록 I2C를 다시 초기화 */
static void i2c_recover(void)
{
	(void)HAL_I2C_DeInit(&hi2c1);
	(void)HAL_I2C_Init(&hi2c1);
}


/* 레지스터 reg부터 length 바이트 쓰기 */
Std_ReturnType I2c_Write(uint8 devAddr, uint8 reg, const uint8 *data, uint8 length)
{
	if ((data == NULL_PTR) || (length == 0u)) {
		return E_NOT_OK;
	}
	if (HAL_I2C_Mem_Write(&hi2c1, (uint16_t)(devAddr << 1), reg, I2C_MEMADD_SIZE_8BIT,
			(uint8_t *)data, length, I2C_TIMEOUT_MS) != HAL_OK) {
		i2c_recover();
		return E_NOT_OK;
	}
	return E_OK;
}


/* 레지스터 reg부터 length 바이트 읽기 */
Std_ReturnType I2c_Read(uint8 devAddr, uint8 reg, uint8 *data, uint8 length)
{
	if ((data == NULL_PTR) || (length == 0u)) {
		return E_NOT_OK;
	}
	if (HAL_I2C_Mem_Read(&hi2c1, (uint16_t)(devAddr << 1), reg, I2C_MEMADD_SIZE_8BIT,
			data, length, I2C_TIMEOUT_MS) != HAL_OK) {
		i2c_recover();
		return E_NOT_OK;
	}
	return E_OK;
}
