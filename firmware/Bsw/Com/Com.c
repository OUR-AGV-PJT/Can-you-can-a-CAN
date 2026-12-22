/* Com — CAN 메시지 송수신 (BSW) */
#include "Com.h"
#include "Com_Cbk.h"
#include "Com_Cfg.h"
#include "Mcal_Can.h"
#include "Mcal_Gpt.h"
#include "control.h"
#include "Dem.h"

#define COM_COUNTER_MASK		(0x0Fu)		// 롤링 카운터 4비트
#define COM_PERCENT_MAX			(100)		// 목표 속도·조향 상한 (%)
#define COM_DRIVEMODE_STOP		(0u)		// DriveMode STOP
#define COM_DRIVEMODE_MAX		(3u)		// DriveMode 정의된 최댓값 (FOLLOW)
#define COM_RX_QUEUE_MASK		(COM_RX_QUEUE_SIZE - 1u)

/* 수신 대기열 한 칸 (인터럽트에서 복사해 두는 프레임) */
typedef struct {
	Can_IdType	id;
	uint8		length;
	uint8		data[CAN_DATA_LENGTH_MAX];
} com_RxFrameType;

/* 수신 메시지 한 종류의 상태 */
typedef struct {
	boolean	received;		// 한 번이라도 받았는지
	uint8	lastCounter;	// 마지막 롤링 카운터
	uint32	lastRxMs;		// 마지막 수신 시각 (ms)
} com_RxStateType;

/* 송신 메시지 한 종류의 일정 */
typedef struct {
	uint32	periodMs;		// 송신 주기
	uint32	elapsedMs;		// 마지막으로 주기가 된 뒤 경과 시간
	uint8	counter;		// 다음에 실을 롤링 카운터
	boolean	pending;		// 주기가 됐는데 아직 못 보냈는지
} com_TxStateType;

// com_rxQueue[i] : 인터럽트가 넣고 Com_MainFunctionRx가 꺼내는 수신 프레임 (원형 대기열)
static com_RxFrameType com_rxQueue[COM_RX_QUEUE_SIZE];

static volatile uint8 com_rxHead;	// 다음에 넣을 칸 (인터럽트만 씀)
static volatile uint8 com_rxTail;	// 다음에 꺼낼 칸 (주기 함수만 씀)
static uint32 com_rxOverflowCount;	// 대기열이 가득 차 버린 프레임 수
static uint32 com_counterErrorCount;	// 롤링 카운터가 1씩 늘지 않은 횟수

/* 수신 값 */
static com_RxStateType com_hbState;			// JETSON_HEARTBEAT 0x080
static com_RxStateType com_driveState;		// DRIVE_CMD 0x100
static com_RxStateType com_stopState;		// STOP_REQUEST 0x110
static uint8 com_jetsonState;				// 최근 Jetson 상태
static Com_DriveCmdType com_driveCmd;		// 최근 주행 명령
static boolean com_stopActive;				// 최근 정지 요청 여부
static uint8 com_stopReason;				// 최근 정지 요청 사유

/* 송신 값 */
static struct control_estop_status_t com_txEstop;	// ESTOP_STATUS 0x010
static struct control_motor_status_t com_txMotor;	// MOTOR_STATUS 0x200
static struct control_sensor_status_t com_txSensor;	// SENSOR_STATUS 0x220
static struct control_ecu_status_t com_txEcu;		// ECU_STATUS 0x300

/* 송신 일정 */
static com_TxStateType com_txEstopSched;
static com_TxStateType com_txMotorSched;
static com_TxStateType com_txSensorSched;
static com_TxStateType com_txEcuSched;


/* 수신 상태 초기화 */
static void com_rx_state_reset(com_RxStateType *state)
{
	state->received = FALSE;
	state->lastCounter = 0u;
	state->lastRxMs = 0u;
}


/* 송신 일정 초기화 (첫 호출에 바로 보내도록 경과 시간을 주기로 둠) */
static void com_tx_sched_reset(com_TxStateType *sched, uint32 periodMs)
{
	sched->periodMs = periodMs;
	sched->elapsedMs = periodMs;
	sched->counter = 0u;
	sched->pending = FALSE;
}


/*
 * 수신 시각과 롤링 카운터 갱신 (첫 수신 뒤부터 +1이 아니면 오류로 셈)
 * 카운터가 그대로인 프레임은 송신 쪽이 멈춘 채 같은 프레임을 반복한 것으로 보고 수신 시각을 갱신하지 않음 (README F7)
 */
static void com_rx_state_update(com_RxStateType *state, uint8 counter)
{
	/* 이전 값을 받은 적이 있으면 1씩 늘었는지 확인, 같으면 새 프레임으로 인정하지 않음 */
	if (state->received == TRUE) {
		if (counter == state->lastCounter) {
			com_counterErrorCount++;
			return;
		}
		if (counter != (uint8)((state->lastCounter + 1u) & COM_COUNTER_MASK)) {
			com_counterErrorCount++;
		}
	}
	state->received = TRUE;
	state->lastCounter = counter;
	state->lastRxMs = Gpt_GetTickMs();
}


/* -100 ~ 100 % 범위로 자름 */
static sint8 com_clamp_percent(sint8 value)
{
	if (value > COM_PERCENT_MAX) {
		return (sint8)COM_PERCENT_MAX;
	}
	else if (value < -COM_PERCENT_MAX) {
		return (sint8)(-COM_PERCENT_MAX);
	}
	return value;
}


/* JETSON_HEARTBEAT 해석 */
static void com_rx_heartbeat(const com_RxFrameType *frame)
{
	struct control_jetson_heartbeat_t msg;

	if (control_jetson_heartbeat_unpack(&msg, frame->data, frame->length) != 0) {
		return;
	}
	com_jetsonState = msg.jetson_state;
	com_rx_state_update(&com_hbState, msg.hb_counter);
}


/* DRIVE_CMD 해석 (범위 밖 출력은 자르고, 정의 안 된 모드는 STOP) */
static void com_rx_drive_cmd(const com_RxFrameType *frame)
{
	struct control_drive_cmd_t msg;

	if (control_drive_cmd_unpack(&msg, frame->data, frame->length) != 0) {
		return;
	}
	com_driveCmd.targetSpeedPct = com_clamp_percent(msg.target_speed);
	com_driveCmd.steeringPct = com_clamp_percent(msg.steering);

	/* 값 테이블에 없는 모드는 안전한 쪽(정지)으로 처리 (FIRMWARE-RULES 10절) */
	if (msg.drive_mode > COM_DRIVEMODE_MAX) {
		com_driveCmd.driveMode = COM_DRIVEMODE_STOP;
	}
	else {
		com_driveCmd.driveMode = msg.drive_mode;
	}
	com_rx_state_update(&com_driveState, msg.drive_counter);
}


/* STOP_REQUEST 해석 */
static void com_rx_stop_request(const com_RxFrameType *frame)
{
	struct control_stop_request_t msg;

	if (control_stop_request_unpack(&msg, frame->data, frame->length) != 0) {
		return;
	}
	com_stopActive = (msg.stop_request != 0u) ? TRUE : FALSE;
	com_stopReason = msg.stop_reason;
	com_rx_state_update(&com_stopState, msg.stop_counter);
}


/* 수신 프레임 한 개를 ID에 따라 해석 */
static void com_rx_dispatch(const com_RxFrameType *frame)
{
	switch (frame->id) {
	case CONTROL_JETSON_HEARTBEAT_FRAME_ID:
		com_rx_heartbeat(frame);
		break;
	case CONTROL_DRIVE_CMD_FRAME_ID:
		com_rx_drive_cmd(frame);
		break;
	case CONTROL_STOP_REQUEST_FRAME_ID:
		com_rx_stop_request(frame);
		break;
	default:
		/* STM32가 받지 않는 ID (자기 송신 메시지 등)는 무시 */
		break;
	}
}


/* 보낼 차례인지 확인하고 경과 시간을 진행 (못 보낸 메시지는 다음 호출에도 차례) */
static boolean com_tx_is_due(com_TxStateType *sched)
{
	sched->elapsedMs += COM_MAINFUNCTION_PERIOD_MS;

	/* 경과 시간은 송신 성공과 관계없이 주기마다 비워서, 늦게 보내도 다음 주기가 밀리지 않음 */
	if (sched->elapsedMs >= sched->periodMs) {
		sched->elapsedMs = 0u;
		sched->pending = TRUE;
	}
	return sched->pending;
}


/*
 * 포장된 데이터를 Can으로 보내고, 성공하면 롤링 카운터를 올림
 * 실패하면(bxCAN 송신 메일박스 3개가 모두 참) 대기 상태로 남겨 다음 10ms 호출에서 다시 보냄
 */
static void com_tx_send(Can_IdType id, const uint8 *data, int length, com_TxStateType *sched)
{
	Can_PduType pdu;

	/* 포장 실패는 다시 해도 같으므로 버림 */
	if (length < 0) {
		sched->pending = FALSE;
		return;
	}
	pdu.id = id;
	pdu.length = (uint8)length;
	pdu.sdu = data;
	if (Can_Write(&pdu) == E_OK) {
		sched->counter = (uint8)((sched->counter + 1u) & COM_COUNTER_MASK);
		sched->pending = FALSE;
	}
}


/* 초기화: 수신 값·카운터·송신 값 비움 */
void Com_Init(void)
{
	com_rxHead = 0u;
	com_rxTail = 0u;
	com_rxOverflowCount = 0u;
	com_counterErrorCount = 0u;

	com_rx_state_reset(&com_hbState);
	com_rx_state_reset(&com_driveState);
	com_rx_state_reset(&com_stopState);
	com_jetsonState = 0u;
	com_driveCmd.targetSpeedPct = 0;
	com_driveCmd.steeringPct = 0;
	com_driveCmd.driveMode = COM_DRIVEMODE_STOP;
	com_stopActive = FALSE;
	com_stopReason = 0u;

	(void)control_estop_status_init(&com_txEstop);
	(void)control_motor_status_init(&com_txMotor);
	(void)control_sensor_status_init(&com_txSensor);
	(void)control_ecu_status_init(&com_txEcu);

	com_tx_sched_reset(&com_txEstopSched, COM_TX_PERIOD_ESTOP_MS);
	com_tx_sched_reset(&com_txMotorSched, COM_TX_PERIOD_MOTOR_MS);
	com_tx_sched_reset(&com_txSensorSched, COM_TX_PERIOD_SENSOR_MS);
	com_tx_sched_reset(&com_txEcuSched, COM_TX_PERIOD_ECU_MS);
}


/* 수신 알림 (보드: 인터럽트 문맥) — 대기열에 복사만 하고 돌아감 */
void Com_RxIndication(Can_IdType id, const uint8 *data, uint8 length)
{
	uint8 head = com_rxHead;
	uint8 next = (uint8)((head + 1u) & COM_RX_QUEUE_MASK);
	uint8 i;

	/* 대기열이 가득 차면 버리고 횟수만 기록 */
	if (next == com_rxTail) {
		com_rxOverflowCount++;
		return;
	}
	if (length > CAN_DATA_LENGTH_MAX) {
		length = CAN_DATA_LENGTH_MAX;
	}
	com_rxQueue[head].id = id;
	com_rxQueue[head].length = length;
	for (i = 0u; i < length; i++) {
		com_rxQueue[head].data[i] = data[i];
	}

	/* 데이터를 다 쓴 뒤에 head를 옮겨야 꺼내는 쪽이 반쯤 쓴 칸을 읽지 않음 */
	com_rxHead = next;
}


/* 수신 대기열을 비우며 메시지 해석 */
void Com_MainFunctionRx(void)
{
	/* 버스오프는 통신 고장으로 기록 */
	(void)Dem_ReportEventStatus(DEM_EVENT_CAN_BUSOFF,
		(Can_IsBusOff() == TRUE) ? DEM_EVENT_STATUS_FAILED : DEM_EVENT_STATUS_PASSED);

	/* 넣는 쪽(인터럽트)은 head만, 꺼내는 쪽(여기)은 tail만 바꾸므로 잠금 없이 안전 */
	while (com_rxTail != com_rxHead) {
		com_rx_dispatch(&com_rxQueue[com_rxTail]);
		com_rxTail = (uint8)((com_rxTail + 1u) & COM_RX_QUEUE_MASK);
	}
}


/* 주기가 된 상태 메시지 송신 (카운터를 넣고 포장한 뒤 보냄) */
void Com_MainFunctionTx(void)
{
	uint8 buf[CAN_DATA_LENGTH_MAX];
	int len;

	if (com_tx_is_due(&com_txEstopSched) == TRUE) {
		com_txEstop.estop_counter = com_txEstopSched.counter;
		len = control_estop_status_pack(buf, &com_txEstop, sizeof(buf));
		com_tx_send(CONTROL_ESTOP_STATUS_FRAME_ID, buf, len, &com_txEstopSched);
	}
	if (com_tx_is_due(&com_txMotorSched) == TRUE) {
		com_txMotor.motor_counter = com_txMotorSched.counter;
		len = control_motor_status_pack(buf, &com_txMotor, sizeof(buf));
		com_tx_send(CONTROL_MOTOR_STATUS_FRAME_ID, buf, len, &com_txMotorSched);
	}
	if (com_tx_is_due(&com_txSensorSched) == TRUE) {
		com_txSensor.sensor_counter = com_txSensorSched.counter;
		len = control_sensor_status_pack(buf, &com_txSensor, sizeof(buf));
		com_tx_send(CONTROL_SENSOR_STATUS_FRAME_ID, buf, len, &com_txSensorSched);
	}
	if (com_tx_is_due(&com_txEcuSched) == TRUE) {
		com_txEcu.ecu_counter = com_txEcuSched.counter;
		len = control_ecu_status_pack(buf, &com_txEcu, sizeof(buf));
		com_tx_send(CONTROL_ECU_STATUS_FRAME_ID, buf, len, &com_txEcuSched);
	}
}


/* 최근 주행 명령 */
Std_ReturnType Com_GetDriveCmd(Com_DriveCmdType *cmd)
{
	if ((cmd == NULL_PTR) || (com_driveState.received == FALSE)) {
		return E_NOT_OK;
	}
	*cmd = com_driveCmd;
	return E_OK;
}


/* 마지막 주행 명령 이후 경과 시간 (ms) */
Std_ReturnType Com_GetDriveCmdAgeMs(uint32 *ageMs)
{
	if ((ageMs == NULL_PTR) || (com_driveState.received == FALSE)) {
		return E_NOT_OK;
	}
	*ageMs = Gpt_GetTickMs() - com_driveState.lastRxMs;
	return E_OK;
}


/* 최근 정지 요청 여부와 사유 */
Std_ReturnType Com_GetStopRequest(boolean *active, uint8 *reason)
{
	if ((active == NULL_PTR) || (reason == NULL_PTR) || (com_stopState.received == FALSE)) {
		return E_NOT_OK;
	}
	*active = com_stopActive;
	*reason = com_stopReason;
	return E_OK;
}


/* 최근 Jetson 상태 */
Std_ReturnType Com_GetJetsonState(uint8 *state)
{
	if ((state == NULL_PTR) || (com_hbState.received == FALSE)) {
		return E_NOT_OK;
	}
	*state = com_jetsonState;
	return E_OK;
}


/* 마지막 하트비트 이후 경과 시간 (ms) */
Std_ReturnType Com_GetHeartbeatAgeMs(uint32 *ageMs)
{
	if ((ageMs == NULL_PTR) || (com_hbState.received == FALSE)) {
		return E_NOT_OK;
	}
	*ageMs = Gpt_GetTickMs() - com_hbState.lastRxMs;
	return E_OK;
}


/* 비상정지 상태 */
void Com_SetEstopStatus(boolean active, uint8 cause)
{
	com_txEstop.estop_active = (active == TRUE) ? 1u : 0u;
	com_txEstop.estop_cause = cause;
}


/* 모터 출력 */
void Com_SetMotorStatus(sint8 leftPct, sint8 rightPct)
{
	com_txMotor.motor_left = com_clamp_percent(leftPct);
	com_txMotor.motor_right = com_clamp_percent(rightPct);
}


/* 센서 값 */
void Com_SetSensorStatus(uint16 frontDistanceMm, sint16 rollDeci, sint16 pitchDeci)
{
	com_txSensor.front_distance = frontDistanceMm;
	com_txSensor.roll = rollDeci;
	com_txSensor.pitch = pitchDeci;
}


/* ECU 상태 */
void Com_SetEcuState(uint8 state)
{
	com_txEcu.ecu_state = state;
}


/* 활성 고장코드 개수 */
void Com_SetActiveDtcCount(uint8 count)
{
	com_txEcu.active_dtc_count = count;
}


/* 롤링 카운터 오류 횟수 */
uint32 Com_GetCounterErrorCount(void)
{
	return com_counterErrorCount;
}


/* 대기열 넘침 횟수 */
uint32 Com_GetRxOverflowCount(void)
{
	return com_rxOverflowCount;
}
