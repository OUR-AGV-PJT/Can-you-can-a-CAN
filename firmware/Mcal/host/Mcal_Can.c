/* Can — CAN 드라이버, PC용 (Linux SocketCAN, 기본 vcan0, 폴링 수신) */
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <linux/can.h>
#include <linux/can/raw.h>
#include "Mcal_Can.h"
#include "Com_Cbk.h"

#define CAN_HOST_DEFAULT_IF		"vcan0"		// 기본 인터페이스 (환경 변수 ECU_CAN_IF로 바꿈)
#define CAN_HOST_READ_MAX		(32u)		// 한 번 폴링에 읽을 최대 프레임 수

static int can_socket = -1;		// SocketCAN 소켓 (-1: 열리지 않음)


/* 소켓을 열고 인터페이스에 묶음 */
static Std_ReturnType can_open(const char *ifName)
{
	struct ifreq ifr;
	struct sockaddr_can addr;

	can_socket = socket(PF_CAN, SOCK_RAW, CAN_RAW);
	if (can_socket < 0) {
		perror("[Can] socket");
		return E_NOT_OK;
	}

	(void)memset(&ifr, 0, sizeof(ifr));
	(void)strncpy(ifr.ifr_name, ifName, IFNAMSIZ - 1);
	if (ioctl(can_socket, SIOCGIFINDEX, &ifr) < 0) {
		fprintf(stderr, "[Can] 인터페이스 '%s' 없음: vcan0을 먼저 만드세요\n", ifName);
		return E_NOT_OK;
	}

	(void)memset(&addr, 0, sizeof(addr));
	addr.can_family = AF_CAN;
	addr.can_ifindex = ifr.ifr_ifindex;
	if (bind(can_socket, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
		perror("[Can] bind");
		return E_NOT_OK;
	}
	return E_OK;
}


/* 소켓 열기, 비차단 설정 (보드의 필터 설정·버스 참여에 해당) */
Std_ReturnType Can_Init(void)
{
	const char *ifName = getenv("ECU_CAN_IF");

	if (ifName == NULL) {
		ifName = CAN_HOST_DEFAULT_IF;
	}
	if (can_open(ifName) != E_OK) {
		return E_NOT_OK;
	}

	/* 읽을 프레임이 없을 때 기다리지 않도록 비차단 */
	if (fcntl(can_socket, F_SETFL, O_NONBLOCK) < 0) {
		perror("[Can] fcntl");
		return E_NOT_OK;
	}
	printf("[Can] %s 연결\n", ifName);
	return E_OK;
}


/* 프레임 한 개 송신 */
Std_ReturnType Can_Write(const Can_PduType *pdu)
{
	struct can_frame frame;

	if ((can_socket < 0) || (pdu == NULL_PTR) || (pdu->length > CAN_DATA_LENGTH_MAX) || (pdu->id > CAN_STD_ID_MAX)) {
		return E_NOT_OK;
	}
	(void)memset(&frame, 0, sizeof(frame));
	frame.can_id = pdu->id;
	frame.can_dlc = pdu->length;
	(void)memcpy(frame.data, pdu->sdu, pdu->length);

	return (write(can_socket, &frame, sizeof(frame)) == (ssize_t)sizeof(frame)) ? E_OK : E_NOT_OK;
}


/* 수신 폴링: 쌓인 프레임을 읽어 Com에 넘김 (1ms 태스크) */
void Can_MainFunction_Read(void)
{
	struct can_frame frame;
	uint8 n;

	if (can_socket < 0) {
		return;
	}
	for (n = 0u; n < CAN_HOST_READ_MAX; n++) {
		/* 더 읽을 프레임이 없으면(EAGAIN) 끝 */
		if (read(can_socket, &frame, sizeof(frame)) != (ssize_t)sizeof(frame)) {
			break;
		}

		/* 확장 ID·원격·오류 프레임은 사용하지 않으므로 버림 */
		if ((frame.can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG)) != 0u) {
			continue;
		}
		Com_RxIndication((Can_IdType)(frame.can_id & CAN_SFF_MASK), frame.data, frame.can_dlc);
	}
}


/* 가상 CAN에는 버스오프가 없음 */
boolean Can_IsBusOff(void)
{
	return FALSE;
}
