/* Can — CAN 컨트롤러 드라이버, 보드용 (bxCAN HAL, 수신 FIFO0 인터럽트) */
#include "Can.h"
#include "Com_Cbk.h"
#include "stm32f1xx_hal.h"

#define CAN_FILTER_BANK		(0u)	// 사용할 필터 뱅크

extern CAN_HandleTypeDef hcan;	// CubeMX가 main.c에 만든 CAN 핸들


/* 모든 표준 ID를 받는 필터 설정 (ID 판단은 Com이 함) */
static Std_ReturnType can_config_filter(void)
{
	CAN_FilterTypeDef filter = { 0 };

	filter.FilterBank = CAN_FILTER_BANK;
	filter.FilterMode = CAN_FILTERMODE_IDMASK;
	filter.FilterScale = CAN_FILTERSCALE_32BIT;
	filter.FilterIdHigh = 0x0000u;
	filter.FilterIdLow = 0x0000u;
	filter.FilterMaskIdHigh = 0x0000u;		// 마스크 0: 모든 비트 무시 → 전부 통과
	filter.FilterMaskIdLow = 0x0000u;
	filter.FilterFIFOAssignment = CAN_RX_FIFO0;
	filter.FilterActivation = ENABLE;

	return (HAL_CAN_ConfigFilter(&hcan, &filter) == HAL_OK) ? E_OK : E_NOT_OK;
}


/* 컨트롤러 초기화, 수신 필터 설정, 버스 참여 시작 */
Std_ReturnType Can_Init(void)
{
	if (can_config_filter() != E_OK) {
		return E_NOT_OK;
	}
	if (HAL_CAN_Start(&hcan) != HAL_OK) {
		return E_NOT_OK;
	}
	if (HAL_CAN_ActivateNotification(&hcan, CAN_IT_RX_FIFO0_MSG_PENDING) != HAL_OK) {
		return E_NOT_OK;
	}
	return E_OK;
}


/* 프레임 한 개 송신 요청 (빈 송신 메일박스가 없으면 E_NOT_OK) */
Std_ReturnType Can_Write(const Can_PduType *pdu)
{
	CAN_TxHeaderTypeDef header = { 0 };
	uint32_t mailbox;

	if ((pdu == NULL_PTR) || (pdu->length > CAN_DATA_LENGTH_MAX) || (pdu->id > CAN_STD_ID_MAX)) {
		return E_NOT_OK;
	}
	if (HAL_CAN_GetTxMailboxesFreeLevel(&hcan) == 0u) {
		return E_NOT_OK;
	}
	header.StdId = pdu->id;
	header.IDE = CAN_ID_STD;
	header.RTR = CAN_RTR_DATA;
	header.DLC = pdu->length;
	header.TransmitGlobalTime = DISABLE;

	return (HAL_CAN_AddTxMessage(&hcan, &header, (uint8_t *)pdu->sdu, &mailbox) == HAL_OK) ? E_OK : E_NOT_OK;
}


/* 수신 폴링 (보드는 인터럽트로 받으므로 할 일 없음) */
void Can_MainFunction_Read(void)
{
}


/* 버스오프 여부 (ESR 레지스터 BOFF 비트) */
boolean Can_IsBusOff(void)
{
	return ((hcan.Instance->ESR & CAN_ESR_BOFF) != 0u) ? TRUE : FALSE;
}


/* HAL 수신 콜백 (인터럽트 문맥): FIFO0의 프레임을 모두 꺼내 Com에 넘김 */
void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *canHandle)
{
	CAN_RxHeaderTypeDef header;
	uint8 data[CAN_DATA_LENGTH_MAX];

	while (HAL_CAN_GetRxFifoFillLevel(canHandle, CAN_RX_FIFO0) > 0u) {
		if (HAL_CAN_GetRxMessage(canHandle, CAN_RX_FIFO0, &header, data) != HAL_OK) {
			break;
		}

		/* 확장 ID·원격 프레임은 사용하지 않으므로 버림 */
		if ((header.IDE != CAN_ID_STD) || (header.RTR != CAN_RTR_DATA)) {
			continue;
		}
		Com_RxIndication((Can_IdType)header.StdId, data, (uint8)header.DLC);
	}
}
