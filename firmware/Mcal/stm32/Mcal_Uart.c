/* Uart — 진단용 직렬 통신, 보드용 (USART1 HAL, 9600bps, 수신·송신 인터럽트) */
#include "Mcal_Uart.h"
#include "stm32f1xx_hal.h"
#include "usart.h"		// CubeMX 생성: UART 핸들 huart1 선언

#define UART_RX_MASK		(UART_RX_BUFFER_SIZE - 1u)
#define UART_TX_BUFFER_SIZE	(128u)		// 송신 복사 버퍼 (인터럽트 송신 중 원본이 바뀌지 않게)

// uart_rxBuffer[i] : 인터럽트가 넣고 Uart_Read가 꺼내는 수신 바이트 (원형 버퍼)
static uint8 uart_rxBuffer[UART_RX_BUFFER_SIZE];

// uart_txBuffer[i] : 인터럽트 송신 중인 바이트
static uint8 uart_txBuffer[UART_TX_BUFFER_SIZE];

static volatile uint16 uart_rxHead;	// 다음에 넣을 칸 (인터럽트만 씀)
static volatile uint16 uart_rxTail;	// 다음에 꺼낼 칸 (주기 함수만 씀)
static uint8 uart_rxByte;			// HAL이 한 바이트씩 받는 자리


/* 다음 한 바이트 수신 예약 */
static void uart_arm_receive(void)
{
	(void)HAL_UART_Receive_IT(&huart1, &uart_rxByte, 1u);
}


/* 수신 시작 */
Std_ReturnType Uart_Init(void)
{
	uart_rxHead = 0u;
	uart_rxTail = 0u;
	uart_arm_receive();
	return E_OK;
}


/* length 바이트 송신 (인터럽트 송신이라 기다리지 않음, 이전 송신 중이면 E_NOT_OK) */
Std_ReturnType Uart_Write(const uint8 *data, uint16 length)
{
	uint16 i;

	if ((data == NULL_PTR) || (length == 0u) || (length > UART_TX_BUFFER_SIZE)) {
		return E_NOT_OK;
	}
	if (huart1.gState != HAL_UART_STATE_READY) {
		return E_NOT_OK;
	}
	for (i = 0u; i < length; i++) {
		uart_txBuffer[i] = data[i];
	}
	return (HAL_UART_Transmit_IT(&huart1, uart_txBuffer, length) == HAL_OK) ? E_OK : E_NOT_OK;
}


/* 수신 버퍼에서 최대 maxLength 바이트 꺼내기 */
uint16 Uart_Read(uint8 *data, uint16 maxLength)
{
	uint16 n = 0u;

	if (data == NULL_PTR) {
		return 0u;
	}
	while ((n < maxLength) && (uart_rxTail != uart_rxHead)) {
		data[n] = uart_rxBuffer[uart_rxTail];
		uart_rxTail = (uint16)((uart_rxTail + 1u) & UART_RX_MASK);
		n++;
	}
	return n;
}


/* HAL 수신 완료 콜백 (인터럽트 문맥): 버퍼에 넣고 다음 바이트 예약 */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *uartHandle)
{
	uint16 next;

	if (uartHandle->Instance != USART1) {
		return;
	}
	next = (uint16)((uart_rxHead + 1u) & UART_RX_MASK);

	/* 버퍼가 가득 차면 새 바이트를 버림 (진단은 다시 요청하면 됨) */
	if (next != uart_rxTail) {
		uart_rxBuffer[uart_rxHead] = uart_rxByte;
		uart_rxHead = next;
	}
	uart_arm_receive();
}


/* HAL 오류 콜백 (과속 수신 등): 수신을 다시 예약 */
void HAL_UART_ErrorCallback(UART_HandleTypeDef *uartHandle)
{
	if (uartHandle->Instance == USART1) {
		uart_arm_receive();
	}
}
