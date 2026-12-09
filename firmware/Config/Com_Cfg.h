/* Com 설정 */
#ifndef COM_CFG_H
#define COM_CFG_H

#define COM_MAINFUNCTION_PERIOD_MS	(10u)	// Com_MainFunctionRx/Tx 호출 주기 (Os 10ms 태스크)
#define COM_RX_QUEUE_SIZE			(16u)	// 수신 대기열 칸 수 (2의 거듭제곱)

/* 송신 주기 (can/control.dbc GenMsgCycleTime) */
#define COM_TX_PERIOD_ESTOP_MS		(10u)	// ESTOP_STATUS 0x010
#define COM_TX_PERIOD_MOTOR_MS		(20u)	// MOTOR_STATUS 0x200
#define COM_TX_PERIOD_SENSOR_MS		(50u)	// SENSOR_STATUS 0x220
#define COM_TX_PERIOD_ECU_MS		(100u)	// ECU_STATUS 0x300

#endif /* COM_CFG_H */
