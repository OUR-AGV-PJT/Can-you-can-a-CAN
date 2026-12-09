/* IoHwAb 설정: 모터 드라이버(PCA9685 + TB6612), IMU(MPU-6050), 초음파 측정 간격 */
#ifndef IOHWAB_CFG_H
#define IOHWAB_CFG_H

/* PCA9685 (JETANK 확장보드, README F5) */
#define IOHWAB_PCA9685_ADDR				(0x60u)	// I2C 주소
#define IOHWAB_PCA9685_PRESCALE			(3u)	// PWM 주파수 = 25MHz / (4096 x (3+1)) ≈ 1.5kHz

/* TB6612 채널 연결 (Adafruit Motor HAT 방식 배치, 실물 확인 필요 #73) */
#define IOHWAB_LEFT_PWM_CH				(8u)	// 왼쪽 모터 속도
#define IOHWAB_LEFT_IN1_CH				(10u)	// 왼쪽 모터 방향 1
#define IOHWAB_LEFT_IN2_CH				(9u)	// 왼쪽 모터 방향 2
#define IOHWAB_RIGHT_PWM_CH				(13u)	// 오른쪽 모터 속도
#define IOHWAB_RIGHT_IN1_CH				(11u)	// 오른쪽 모터 방향 1
#define IOHWAB_RIGHT_IN2_CH				(12u)	// 오른쪽 모터 방향 2
#define IOHWAB_LEFT_INVERT				(0u)	// 1: 왼쪽 모터 회전 방향 반대로 (배선에 따라)
#define IOHWAB_RIGHT_INVERT				(0u)	// 1: 오른쪽 모터 회전 방향 반대로

#define IOHWAB_MOTOR_REFRESH_CYCLES		(100u)	// 값이 같아도 이 횟수(10ms 단위)마다 다시 씀 (1초)

/* MPU-6050 (README F9) */
#define IOHWAB_MPU6050_ADDR				(0x68u)	// I2C 주소

/* 초음파 HC-SR04: 다음 측정까지 60ms 이상 필요 */
#define IOHWAB_ULTRASONIC_PERIOD_CYCLES	(6u)	// 10ms x 6 = 60ms마다 측정

/* 센서 고장 판단: 연속 실패 횟수 */
#define IOHWAB_FAULT_CONFIRM_COUNT		(3u)

#endif /* IOHWAB_CFG_H */
