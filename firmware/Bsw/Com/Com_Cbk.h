/*
 * Com 콜백 — 아래층(Can)이 Com에 알릴 때 쓰는 함수 (FIRMWARE-RULES.md 3.2절)
 *
 * Com이 구현하고 Mcal의 Can이 호출합니다. Can은 이 헤더만 포함합니다.
 */
#ifndef COM_CBK_H
#define COM_CBK_H

#include "Std_Types.h"
#include "Mcal_Can.h"

/*
 * 프레임 한 개 수신 알림
 * 보드에서는 인터럽트 문맥에서 불리므로 버퍼에 복사만 하고 즉시 돌아와야 합니다.
 */
void Com_RxIndication(Can_IdType id, const uint8 *data, uint8 length);

#endif /* COM_CBK_H */
