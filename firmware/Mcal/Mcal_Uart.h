/*
 * Uart — 진단용 직렬 통신 (MCAL, HM-10 BLE)
 *
 * 받은 바이트는 인터럽트에서 원형 버퍼에 넣고, 주기 함수가 Uart_Read로 꺼냅니다.
 * - 보드용: USART1 HAL (PA9 TX, PA10 RX, 9600bps), 1바이트 수신 인터럽트
 * - PC용 : 가상 터미널(pty), 경로를 실행 시 출력 → PC 진단 도구가 연결
 */
#ifndef MCAL_UART_H
#define MCAL_UART_H

#include "Std_Types.h"

#define UART_RX_BUFFER_SIZE		(128u)	// 수신 원형 버퍼 크기 (2의 거듭제곱)

/* 수신 시작 */
Std_ReturnType Uart_Init(void);


/* length 바이트 송신 (보드: 완료까지 대기, 시간 제한 있음) */
Std_ReturnType Uart_Write(const uint8 *data, uint16 length);


/* 수신 버퍼에서 최대 maxLength 바이트를 꺼내고, 꺼낸 바이트 수를 돌려줌 */
uint16 Uart_Read(uint8 *data, uint16 maxLength);

#endif /* MCAL_UART_H */
