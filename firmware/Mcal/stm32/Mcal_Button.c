#include "Mcal_Button.h"
#include "main.h"

/* NUCLEO-F103RB USER B1 (PC13): 누르면 Low. CubeMX의 입력 설정 그대로 사용. */
boolean Button_IsPressed(void)
{
	return (HAL_GPIO_ReadPin(B1_GPIO_Port, B1_Pin) == GPIO_PIN_RESET) ? TRUE : FALSE;
}
