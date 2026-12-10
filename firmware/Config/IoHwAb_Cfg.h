/* IoHwAb 설정: 모터 드라이버(PCA9685, Waveshare 방식), IMU(MPU-6050), 초음파 측정 간격 */
#ifndef IOHWAB_CFG_H
#define IOHWAB_CFG_H

/* PCA9685 (JETANK 확장보드, README F5) */
#define IOHWAB_PCA9685_ADDR				(0x60u)	// I2C 주소
#define IOHWAB_PCA9685_PRESCALE			(3u)	// PWM 주파수 = 25MHz / (4096 x (3+1)) ≈ 1.5kHz

/* 모터 채널 (JETANK Waveshare 방식, Jetson jetbot/motor.py와 같음)
 * - 모터마다 채널 2개(A, B)에 PWM을 직접 넣음: 전진은 A, 후진은 B에 듀티, 다른 쪽은 0
 * - 정지는 A, B 모두 0 */
#define IOHWAB_LEFT_A_CH				(1u)	// 왼쪽 모터 전진 PWM
#define IOHWAB_LEFT_B_CH				(0u)	// 왼쪽 모터 후진 PWM
#define IOHWAB_RIGHT_A_CH				(2u)	// 오른쪽 모터 전진 PWM
#define IOHWAB_RIGHT_B_CH				(3u)	// 오른쪽 모터 후진 PWM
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
