#include "Mcal_Button.h"

/* 실물 버튼 없는 SIL에서는 복구 요청을 만들지 않는다. */
boolean Button_IsPressed(void)
{
	return FALSE;
}
