/* Dcm — 진단 통신 (BSW) */
#include "Dcm.h"
#include "Dcm_Cfg.h"
#include "Dem.h"
#include "IoHwAb.h"
#include "Mcal_Gpt.h"
#include "Mcal_Uart.h"

#define DCM_SID_CLEAR_DTC		(0x14u)
#define DCM_SID_READ_DTC		(0x19u)
#define DCM_SID_TESTER_PRESENT	(0x3Eu)
#define DCM_SID_READ_FAULT_LOG	(0xBAu)		// 고장 기록 읽기 (ISO 14229 시스템 공급자 지정 영역 0xBA~0xBE)
#define DCM_SID_NEGATIVE		(0x7Fu)
#define DCM_POSITIVE_OFFSET		(0x40u)		// 긍정 응답 = 요청 서비스 + 0x40

#define DCM_SUB_NUMBER_BY_MASK	(0x01u)
#define DCM_SUB_DTC_BY_MASK		(0x02u)
#define DCM_DTC_FORMAT_14229	(0x01u)

#define DCM_NRC_SERVICE_NOT_SUPPORTED	(0x11u)
#define DCM_NRC_SUBFUNC_NOT_SUPPORTED	(0x12u)
#define DCM_NRC_INCORRECT_LENGTH		(0x13u)
#define DCM_NRC_CONDITIONS_NOT_CORRECT	(0x22u)
#define DCM_NRC_REQUEST_OUT_OF_RANGE	(0x31u)

#define DCM_LOG_ENTRY_SIZE		(20u)		// 고장 기록 한 줄 응답 크기
#define DCM_LOG_HEADER_SIZE		(4u)		// 응답 머리: SID, 다음 순번 2바이트, 줄 수

#define DCM_FRAME_OVERHEAD		(5u)		// SOF, LEN, SEQ, CRC 2바이트
#define DCM_FRAME_MAX			(DCM_DATA_MAX + DCM_FRAME_OVERHEAD)

/* 프레임 수신 단계 */
typedef enum {
	DCM_RX_WAIT_SOF = 0,
	DCM_RX_WAIT_LEN,
	DCM_RX_WAIT_SEQ,
	DCM_RX_DATA,
	DCM_RX_CRC_HIGH,
	DCM_RX_CRC_LOW
} dcm_RxStateType;

// dcm_rxData[i] : 모으는 중인 요청 데이터
static uint8 dcm_rxData[DCM_DATA_MAX];

// dcm_lastFrame[i] : 직전에 보낸 응답 프레임 (같은 요청 재전송 시 다시 보냄)
static uint8 dcm_lastFrame[DCM_FRAME_MAX];

// dcm_lastReq[i] : 직전에 처리한 요청 데이터 (재전송 판단용)
static uint8 dcm_lastReq[DCM_DATA_MAX];

static dcm_RxStateType dcm_rxState;		// 프레임 수신 단계
static uint8 dcm_rxLen;					// 요청 LEN
static uint8 dcm_rxSeq;					// 요청 SEQ
static uint8 dcm_rxCount;				// 받은 데이터 바이트 수
static uint16 dcm_rxCrc;				// 받은 CRC
static uint32 dcm_lastByteMs;			// 마지막 바이트를 받은 시각
static boolean dcm_hasLastSeq;			// 처리한 요청이 있는지
static uint8 dcm_lastSeq;				// 직전에 처리한 SEQ
static uint8 dcm_lastFrameLen;			// 직전 응답 프레임 길이
static uint8 dcm_lastReqLen;			// 직전 요청 길이


/* CRC-16/CCITT-FALSE */
uint16 Dcm_Crc16(const uint8 *data, uint16 length)
{
	uint16 crc = 0xFFFFu;
	uint16 i;
	uint8 bit;

	for (i = 0u; i < length; i++) {
		crc ^= (uint16)((uint16)data[i] << 8);
		for (bit = 0u; bit < 8u; bit++) {
			if ((crc & 0x8000u) != 0u) {
				crc = (uint16)((crc << 1) ^ 0x1021u);
			}
			else {
				crc = (uint16)(crc << 1);
			}
		}
	}
	return crc;
}


/* 응답 데이터를 프레임으로 만들어 보내고 직전 응답으로 보관 */
static void dcm_send_response(uint8 seq, const uint8 *data, uint8 length)
{
	uint16 crc;
	uint8 i;

	dcm_lastFrame[0] = DCM_FRAME_SOF;
	dcm_lastFrame[1] = length;
	dcm_lastFrame[2] = seq;
	for (i = 0u; i < length; i++) {
		dcm_lastFrame[3u + i] = data[i];
	}
	crc = Dcm_Crc16(&dcm_lastFrame[1], (uint16)(length + 2u));
	dcm_lastFrame[3u + length] = (uint8)(crc >> 8);
	dcm_lastFrame[4u + length] = (uint8)(crc & 0xFFu);
	dcm_lastFrameLen = (uint8)(length + DCM_FRAME_OVERHEAD);
	(void)Uart_Write(dcm_lastFrame, dcm_lastFrameLen);
}


/* 직전 요청과 SEQ·내용이 모두 같은 재전송인지 */
static boolean dcm_is_retransmission(void)
{
	uint8 i;

	if ((dcm_hasLastSeq == FALSE) || (dcm_rxSeq != dcm_lastSeq) || (dcm_rxLen != dcm_lastReqLen)) {
		return FALSE;
	}
	for (i = 0u; i < dcm_rxLen; i++) {
		if (dcm_rxData[i] != dcm_lastReq[i]) {
			return FALSE;
		}
	}
	return TRUE;
}


/* 부정 응답 3바이트 작성 */
static uint8 dcm_negative(uint8 sid, uint8 nrc, uint8 *resp)
{
	resp[0] = DCM_SID_NEGATIVE;
	resp[1] = sid;
	resp[2] = nrc;
	return 3u;
}


/* 0x19 고장코드 읽기 (01 개수, 02 목록) */
static uint8 dcm_read_dtc(const uint8 *req, uint8 length, uint8 *resp)
{
	Dem_DtcRecordType rec;
	uint8 index = 0u;
	uint16 count = 0u;
	uint8 n = 3u;

	if (length != 3u) {
		return dcm_negative(DCM_SID_READ_DTC, DCM_NRC_INCORRECT_LENGTH, resp);
	}
	if ((req[1] != DCM_SUB_NUMBER_BY_MASK) && (req[1] != DCM_SUB_DTC_BY_MASK)) {
		return dcm_negative(DCM_SID_READ_DTC, DCM_NRC_SUBFUNC_NOT_SUPPORTED, resp);
	}
	resp[0] = (uint8)(DCM_SID_READ_DTC + DCM_POSITIVE_OFFSET);
	resp[1] = req[1];
	resp[2] = DEM_STATUS_AVAILABILITY;

	/* 마스크와 겹치는 고장코드를 차례로 세거나 목록에 담음 (응답 길이 상한 안에서) */
	while (Dem_GetNextDtc(req[2], &index, &rec) == E_OK) {
		count++;
		if ((req[1] == DCM_SUB_DTC_BY_MASK) && ((n + 4u) <= DCM_DATA_MAX)) {
			resp[n] = (uint8)((rec.dtc >> 16) & 0xFFu);
			resp[n + 1u] = (uint8)((rec.dtc >> 8) & 0xFFu);
			resp[n + 2u] = (uint8)(rec.dtc & 0xFFu);
			resp[n + 3u] = rec.status;
			n = (uint8)(n + 4u);
		}
	}
	if (req[1] == DCM_SUB_NUMBER_BY_MASK) {
		resp[3] = DCM_DTC_FORMAT_14229;
		resp[4] = (uint8)(count >> 8);
		resp[5] = (uint8)(count & 0xFFu);
		n = 6u;
	}
	return n;
}


/* 0x14 고장코드 전체 삭제: 모터 정지 + 지금 고장 없음일 때만 */
static uint8 dcm_clear_dtc(const uint8 *req, uint8 length, uint8 *resp)
{
	if (length != 4u) {
		return dcm_negative(DCM_SID_CLEAR_DTC, DCM_NRC_INCORRECT_LENGTH, resp);
	}
	if ((req[1] != 0xFFu) || (req[2] != 0xFFu) || (req[3] != 0xFFu)) {
		return dcm_negative(DCM_SID_CLEAR_DTC, DCM_NRC_REQUEST_OUT_OF_RANGE, resp);
	}
	if ((IoHwAb_IsMotorStopped() == FALSE) || (Dem_ClearAll() != E_OK)) {
		return dcm_negative(DCM_SID_CLEAR_DTC, DCM_NRC_CONDITIONS_NOT_CORRECT, resp);
	}
	resp[0] = (uint8)(DCM_SID_CLEAR_DTC + DCM_POSITIVE_OFFSET);
	return 1u;
}


/* 16비트 값을 큰 쪽 바이트부터 기록 */
static void dcm_put_u16(uint8 *p, uint16 v)
{
	p[0] = (uint8)(v >> 8);
	p[1] = (uint8)(v & 0xFFu);
}


/* 0xBA 고장 기록 읽기: 요청 [BA, 시작 순번 2바이트] → [FA, 다음 순번 2바이트, 줄 수, 줄...]
 * 한 줄 20바이트: 순번 2, 시각(ms) 4, 고장코드 3, 발생 1, 거리 2, 롤 2, 피치 2, 가속도 2, 하트비트 경과 2 */
static uint8 dcm_read_fault_log(const uint8 *req, uint8 length, uint8 *resp)
{
	Dem_LogEntryType e;
	uint16 seq;
	uint8 count = 0u;
	uint8 n = DCM_LOG_HEADER_SIZE;

	if (length != 3u) {
		return dcm_negative(DCM_SID_READ_FAULT_LOG, DCM_NRC_INCORRECT_LENGTH, resp);
	}
	seq = (uint16)(((uint16)req[1] << 8) | req[2]);

	/* 응답 길이 안에 들어가는 만큼 오래된 순서로 담고, 다음 요청에 쓸 순번을 알려 줌 */
	while (((n + DCM_LOG_ENTRY_SIZE) <= DCM_DATA_MAX) && (Dem_GetLogEntry(seq, &e) == E_OK)) {
		uint32 dtc = Dem_GetDtcCode(e.eventId);
		uint8 *p = &resp[n];

		dcm_put_u16(&p[0], e.seq);
		p[2] = (uint8)(e.timeMs >> 24);
		p[3] = (uint8)((e.timeMs >> 16) & 0xFFu);
		p[4] = (uint8)((e.timeMs >> 8) & 0xFFu);
		p[5] = (uint8)(e.timeMs & 0xFFu);
		p[6] = (uint8)((dtc >> 16) & 0xFFu);
		p[7] = (uint8)((dtc >> 8) & 0xFFu);
		p[8] = (uint8)(dtc & 0xFFu);
		p[9] = (e.failed == TRUE) ? 1u : 0u;
		dcm_put_u16(&p[10], e.distanceMm);
		dcm_put_u16(&p[12], (uint16)e.rollDeci);
		dcm_put_u16(&p[14], (uint16)e.pitchDeci);
		dcm_put_u16(&p[16], e.accelMilliG);
		dcm_put_u16(&p[18], e.heartbeatAgeMs);
		seq = (uint16)(e.seq + 1u);
		n = (uint8)(n + DCM_LOG_ENTRY_SIZE);
		count++;
	}
	resp[0] = (uint8)(DCM_SID_READ_FAULT_LOG + DCM_POSITIVE_OFFSET);
	dcm_put_u16(&resp[1], seq);
	resp[3] = count;
	return n;
}


/* 요청 한 개 처리, 응답 길이 반환 */
static uint8 dcm_process(const uint8 *req, uint8 length, uint8 *resp)
{
	switch (req[0]) {
	case DCM_SID_TESTER_PRESENT:
		if (length != 2u) {
			return dcm_negative(req[0], DCM_NRC_INCORRECT_LENGTH, resp);
		}
		resp[0] = (uint8)(DCM_SID_TESTER_PRESENT + DCM_POSITIVE_OFFSET);
		resp[1] = req[1];
		return 2u;
	case DCM_SID_READ_DTC:
		return dcm_read_dtc(req, length, resp);
	case DCM_SID_CLEAR_DTC:
		return dcm_clear_dtc(req, length, resp);
	case DCM_SID_READ_FAULT_LOG:
		return dcm_read_fault_log(req, length, resp);
	default:
		return dcm_negative(req[0], DCM_NRC_SERVICE_NOT_SUPPORTED, resp);
	}
}


/* 완성된 프레임 처리: CRC 확인, 같은 SEQ면 직전 응답 재전송 */
static void dcm_handle_frame(void)
{
	// head[i] : CRC 계산 범위의 LEN, SEQ, DATA
	uint8 head[DCM_DATA_MAX + 2u];
	uint8 resp[DCM_DATA_MAX];
	uint8 respLen;
	uint8 i;

	head[0] = dcm_rxLen;
	head[1] = dcm_rxSeq;
	for (i = 0u; i < dcm_rxLen; i++) {
		head[2u + i] = dcm_rxData[i];
	}

	/* 손상된 프레임은 응답 없이 버림 */
	if (Dcm_Crc16(head, (uint16)(dcm_rxLen + 2u)) != dcm_rxCrc) {
		return;
	}

	/* 응답을 못 받은 쪽이 같은 요청을 다시 보내면 실행하지 않고 직전 응답만 다시 보냄 */
	if (dcm_is_retransmission() == TRUE) {
		(void)Uart_Write(dcm_lastFrame, dcm_lastFrameLen);
		return;
	}
	respLen = dcm_process(dcm_rxData, dcm_rxLen, resp);
	dcm_lastSeq = dcm_rxSeq;
	dcm_lastReqLen = dcm_rxLen;
	for (i = 0u; i < dcm_rxLen; i++) {
		dcm_lastReq[i] = dcm_rxData[i];
	}
	dcm_hasLastSeq = TRUE;
	dcm_send_response(dcm_rxSeq, resp, respLen);
}


/* 바이트 한 개를 프레임 수신 단계에 넣음 */
static void dcm_rx_byte(uint8 b)
{
	switch (dcm_rxState) {
	case DCM_RX_WAIT_SOF:
		if (b == DCM_FRAME_SOF) {
			dcm_rxState = DCM_RX_WAIT_LEN;
		}
		break;
	case DCM_RX_WAIT_LEN:
		/* 길이가 0이거나 상한을 넘으면 버리고 SOF부터 다시 */
		if ((b == 0u) || (b > DCM_DATA_MAX)) {
			dcm_rxState = DCM_RX_WAIT_SOF;
		}
		else {
			dcm_rxLen = b;
			dcm_rxState = DCM_RX_WAIT_SEQ;
		}
		break;
	case DCM_RX_WAIT_SEQ:
		dcm_rxSeq = b;
		dcm_rxCount = 0u;
		dcm_rxState = DCM_RX_DATA;
		break;
	case DCM_RX_DATA:
		dcm_rxData[dcm_rxCount] = b;
		dcm_rxCount++;
		if (dcm_rxCount >= dcm_rxLen) {
			dcm_rxState = DCM_RX_CRC_HIGH;
		}
		break;
	case DCM_RX_CRC_HIGH:
		dcm_rxCrc = (uint16)((uint16)b << 8);
		dcm_rxState = DCM_RX_CRC_LOW;
		break;
	case DCM_RX_CRC_LOW:
		dcm_rxCrc |= b;
		dcm_rxState = DCM_RX_WAIT_SOF;
		dcm_handle_frame();
		break;
	default:
		dcm_rxState = DCM_RX_WAIT_SOF;
		break;
	}
}


/* 수신 상태·직전 순번 초기화 */
void Dcm_Init(void)
{
	dcm_rxState = DCM_RX_WAIT_SOF;
	dcm_hasLastSeq = FALSE;
	dcm_lastFrameLen = 0u;
	dcm_lastReqLen = 0u;
	dcm_lastByteMs = Gpt_GetTickMs();
}


/* 100ms 태스크 */
void Dcm_MainFunction(void)
{
	// buf[i] : 이번에 Uart에서 꺼낸 바이트
	uint8 buf[DCM_RX_READ_MAX];
	uint16 n = Uart_Read(buf, DCM_RX_READ_MAX);
	uint32 now = Gpt_GetTickMs();
	uint16 i;

	/* 프레임 중간에 오래 끊기면 모으던 프레임을 버림 */
	if ((dcm_rxState != DCM_RX_WAIT_SOF) && ((now - dcm_lastByteMs) >= DCM_FRAME_TIMEOUT_MS)) {
		dcm_rxState = DCM_RX_WAIT_SOF;
	}
	if (n > 0u) {
		dcm_lastByteMs = now;
	}
	for (i = 0u; i < n; i++) {
		dcm_rx_byte(buf[i]);
	}
}
