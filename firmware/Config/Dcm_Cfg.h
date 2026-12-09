/* Dcm 설정: BLE 진단 프레임 (README F10 메시지 형식) */
#ifndef DCM_CFG_H
#define DCM_CFG_H

#define DCM_FRAME_SOF			(0xA5u)		// 프레임 시작 표시
#define DCM_DATA_MAX			(64u)		// UDS 데이터 최대 길이 (LEN 상한)
#define DCM_FRAME_TIMEOUT_MS	(500u)		// 프레임 중간에 이 시간 동안 바이트가 없으면 버림
#define DCM_RX_READ_MAX			(64u)		// 100ms 태스크 한 번에 처리할 최대 수신 바이트

#endif /* DCM_CFG_H */
