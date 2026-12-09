/* 자동 생성 파일: gen_codec_vectors.py (Python cantools 인코딩 결과) — 직접 수정 금지 */
#ifndef CODEC_VECTORS_H
#define CODEC_VECTORS_H

// ESTOP_STATUS #0: {'EstopActive': 0, 'EstopCause': 0, 'EstopCounter': 0}
#define VEC_ESTOP_STATUS_0 { 0x00u }
// ESTOP_STATUS #1: {'EstopActive': 1, 'EstopCause': 5, 'EstopCounter': 15}
#define VEC_ESTOP_STATUS_1 { 0xFBu }
// JETSON_HEARTBEAT #0: {'HbCounter': 0, 'JetsonState': 0}
#define VEC_JETSON_HEARTBEAT_0 { 0x00u }
// JETSON_HEARTBEAT #1: {'HbCounter': 15, 'JetsonState': 3}
#define VEC_JETSON_HEARTBEAT_1 { 0x3Fu }
// DRIVE_CMD #0: {'TargetSpeed': 50, 'Steering': -20, 'DriveMode': 2, 'DriveCounter': 7}
#define VEC_DRIVE_CMD_0 { 0x32u, 0xECu, 0x72u, 0x00u }
// DRIVE_CMD #1: {'TargetSpeed': -100, 'Steering': 100, 'DriveMode': 3, 'DriveCounter': 15}
#define VEC_DRIVE_CMD_1 { 0x9Cu, 0x64u, 0xF3u, 0x00u }
// STOP_REQUEST #0: {'StopRequest': 1, 'StopReason': 3, 'StopCounter': 9}
#define VEC_STOP_REQUEST_0 { 0x97u }
// MOTOR_STATUS #0: {'MotorLeft': -100, 'MotorRight': 100, 'MotorCounter': 15}
#define VEC_MOTOR_STATUS_0 { 0x9Cu, 0x64u, 0x0Fu }
// SENSOR_STATUS #0: {'FrontDistance': 4000, 'Roll': -180.0, 'Pitch': 180.0, 'SensorCounter': 1}
#define VEC_SENSOR_STATUS_0 { 0xA0u, 0x0Fu, 0xF8u, 0xF8u, 0x08u, 0x07u, 0x01u }
// SENSOR_STATUS #1: {'FrontDistance': 123, 'Roll': 12.3, 'Pitch': -0.1, 'SensorCounter': 0}
#define VEC_SENSOR_STATUS_1 { 0x7Bu, 0x00u, 0x7Bu, 0x00u, 0xFFu, 0xFFu, 0x00u }
// ECU_STATUS #0: {'EcuState': 3, 'EcuCounter': 15, 'ActiveDtcCount': 255}
#define VEC_ECU_STATUS_0 { 0xF3u, 0xFFu }
// LOG_DATA #0: {'LogSeq': 255, 'LogAge': 65535, 'LogMotorLeft': -100, 'LogMotorRight': 100, 'LogFrontDistance': 4000, 'LogEstopActive': 1, 'LogHbLost': 1, 'LogLast': 1}
#define VEC_LOG_DATA_0 { 0xFFu, 0xFFu, 0xFFu, 0x9Cu, 0x64u, 0xA0u, 0x0Fu, 0x07u }

#endif /* CODEC_VECTORS_H */
