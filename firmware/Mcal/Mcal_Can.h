/*
 * Can — CAN 컨트롤러 드라이버 (MCAL)
 *
 * 보드용(Mcal/stm32/Mcal_Can.c)과 PC용(Mcal/host/Mcal_Can.c)이 이 헤더 하나를 함께 씁니다.
 * - 보드용: bxCAN HAL, 수신 FIFO0 인터럽트
 * - PC용 : SocketCAN vcan0
 *
 * 수신한 프레임은 Com_RxIndication()(Bsw/Com/Com_Cbk.h)으로 위층에 넘깁니다.
 * 신호 해석, CAN ID 판단은 하지 않습니다.
 */
#ifndef MCAL_CAN_H
#define MCAL_CAN_H

#include "Std_Types.h"

#define CAN_DATA_LENGTH_MAX		(8u)		// 고전 CAN 최대 데이터 길이 (byte)
#define CAN_STD_ID_MAX	(0x7FFu)	// 11-bit 표준 ID 최댓값

/* 11-bit 표준 CAN ID */
typedef uint16 Can_IdType;

/* 송신할 프레임 한 개 */
typedef struct {
	Can_IdType		id;			// 표준 ID (0x000 ~ 0x7FF)
	uint8			length;		// 데이터 길이 (0 ~ CAN_DATA_LENGTH_MAX)
	const uint8		*sdu;		// 데이터 시작 주소 (length 바이트)
} Can_PduType;

/* 컨트롤러 초기화, 수신 필터 설정, 버스 참여 시작 */
Std_ReturnType Can_Init(void);


/* 프레임 한 개 송신 요청 (송신 메일박스가 가득 차면 E_NOT_OK) */
Std_ReturnType Can_Write(const Can_PduType *pdu);


/* 수신 폴링 (PC용: 소켓에서 읽어 Com_RxIndication 호출, 보드용: 인터럽트 사용으로 빈 함수) */
void Can_MainFunction_Read(void);


/* 버스오프 여부 확인 (TRUE: 버스오프 상태) */
boolean Can_IsBusOff(void);

#endif /* MCAL_CAN_H */
