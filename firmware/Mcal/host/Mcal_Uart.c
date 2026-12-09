/*
 * Uart — 진단용 직렬 통신, PC용 (가상 터미널 pty)
 *
 * 시작하면 pty를 만들고 /tmp/ecu_sim_uart(환경 변수 ECU_SIM_UART로 변경)에 링크를 겁니다.
 * PC 진단 도구는 이 경로를 직렬 포트처럼 열어 HM-10 대신 통신합니다.
 */
#define _DEFAULT_SOURCE
#define _XOPEN_SOURCE 600
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <termios.h>
#include <unistd.h>
#include "Mcal_Uart.h"

#define UART_SIM_DEFAULT_LINK	"/tmp/ecu_sim_uart"

static int uart_master = -1;	// pty 주 단자 (ECU 쪽)
static int uart_slave = -1;		// pty 부 단자 (닫히지 않게 열어 둠)


/* pty를 만들고 원시 모드로 설정, 링크 생성 */
Std_ReturnType Uart_Init(void)
{
	const char *link = getenv("ECU_SIM_UART");
	struct termios tio;
	char *slaveName;

	uart_master = posix_openpt(O_RDWR | O_NOCTTY);
	if ((uart_master < 0) || (grantpt(uart_master) != 0) || (unlockpt(uart_master) != 0)) {
		perror("[Uart] pty");
		return E_NOT_OK;
	}
	slaveName = ptsname(uart_master);
	uart_slave = open(slaveName, O_RDWR | O_NOCTTY);

	/* 줄 단위 처리·에코 없이 바이트 그대로 주고받음 */
	if ((uart_slave >= 0) && (tcgetattr(uart_slave, &tio) == 0)) {
		cfmakeraw(&tio);
		(void)tcsetattr(uart_slave, TCSANOW, &tio);
	}
	(void)fcntl(uart_master, F_SETFL, O_NONBLOCK);

	if (link == NULL) {
		link = UART_SIM_DEFAULT_LINK;
	}
	(void)unlink(link);
	if (symlink(slaveName, link) == 0) {
		printf("[Uart] 진단 포트 %s -> %s\n", link, slaveName);
	}
	return E_OK;
}


/* length 바이트 송신 */
Std_ReturnType Uart_Write(const uint8 *data, uint16 length)
{
	if ((uart_master < 0) || (data == NULL_PTR)) {
		return E_NOT_OK;
	}
	return (write(uart_master, data, length) == (ssize_t)length) ? E_OK : E_NOT_OK;
}


/* 받은 바이트를 최대 maxLength개 꺼냄 (없으면 0) */
uint16 Uart_Read(uint8 *data, uint16 maxLength)
{
	ssize_t n;

	if ((uart_master < 0) || (data == NULL_PTR) || (maxLength == 0u)) {
		return 0u;
	}
	n = read(uart_master, data, maxLength);
	return (n > 0) ? (uint16)n : 0u;
}
