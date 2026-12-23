#include "IoHwAb.h"
#include "Mcal_Button.h"

boolean IoHwAb_RecoveryPressed(void)
{
	return Button_IsPressed();
}
