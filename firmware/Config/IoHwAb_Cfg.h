/* IoHwAb 설정: 모터 드라이버(PCA9685, jetbot 방식), IMU(MPU-6050), 초음파 측정 간격 */
#ifndef IOHWAB_CFG_H
#define IOHWAB_CFG_H

/* PCA9685 (JETANK 확장보드, README F5) */
#define IOHWAB_PCA9685_ADDR				(0x60u)	// I2C 주소
#define IOHWAB_PCA9685_PRESCALE			(3u)	// PWM 주파수 = 25MHz / (4096 x (3+1)) ≈ 1.5kHz

/* 모터 채널 (Jetson jetbot/motor.py + Adafruit_MotorHAT과 같음, 모터마다 5개를 함께 씀)
 * - 속도(PWM)는 듀티, 방향(IN)은 도는 쪽만 완전 켬, A·B는 전진이면 A, 후진이면 B에 같은 듀티
 * - 정지는 5개 모두 0
 * - A·B(채널 0~3)만 쓰면 모터가 돌지 않음 (실기 확인), 5개 조합으로 전진·후진 모두 실차 확인 */
#define IOHWAB_LEFT_PWM_CH				(8u)	// 왼쪽 모터 속도 PWM
#define IOHWAB_LEFT_IN_FWD_CH			(9u)	// 왼쪽 모터 전진 방향
#define IOHWAB_LEFT_IN_REV_CH			(10u)	// 왼쪽 모터 후진 방향
#define IOHWAB_LEFT_A_CH				(1u)	// 왼쪽 모터 전진 PWM
#define IOHWAB_LEFT_B_CH				(0u)	// 왼쪽 모터 후진 PWM
#define IOHWAB_RIGHT_PWM_CH				(13u)	// 오른쪽 모터 속도 PWM
#define IOHWAB_RIGHT_IN_FWD_CH			(12u)	// 오른쪽 모터 전진 방향
#define IOHWAB_RIGHT_IN_REV_CH			(11u)	// 오른쪽 모터 후진 방향
#define IOHWAB_RIGHT_A_CH				(2u)	// 오른쪽 모터 전진 PWM
#define IOHWAB_RIGHT_B_CH				(3u)	// 오른쪽 모터 후진 PWM
#define IOHWAB_LEFT_INVERT				(0u)	// 1: 왼쪽 모터 회전 방향 반대로 (배선에 따라)
#define IOHWAB_RIGHT_INVERT				(0u)	// 1: 오른쪽 모터 회전 방향 반대로

#define IOHWAB_MOTOR_REFRESH_CYCLES		(100u)	// 값이 같아도 이 횟수(10ms 단위)마다 다시 씀 (1초)

/* MPU-6050 (README F9) */
#define IOHWAB_MPU6050_ADDR				(0x68u)	// I2C 주소

/* IMU 장착 각도: 센서가 차체에 기울어져 붙어 있어, 평평한 바닥에서 나온 각도를 빼서 차체 기준으로 바꿈
 * - 실차 정지 상태 396개 평균, IMU를 다시 붙이면 다시 재야 함 (Mcal/host/Mcal_I2c.c의 가상 장착 각도도 함께)
 * - 기울어진 채 켜지면 위험하므로 부팅 때 자동으로 맞추지 않음 */
#define IOHWAB_IMU_MOUNT_ROLL_DECI		(-24)	// 롤 -2.4도 (0.1 deg)
#define IOHWAB_IMU_MOUNT_PITCH_DECI		(195)	// 피치 +19.5도 (0.1 deg)

/* 초음파 HC-SR04: 다음 측정까지 60ms 이상 필요 */
#define IOHWAB_ULTRASONIC_PERIOD_CYCLES	(6u)	// 10ms x 6 = 60ms마다 측정
#define IOHWAB_ULTRASONIC_NEAR_MM		(100u)	// 직전 거리가 이보다 가까웠는데 반사파가 없으면 직전 값 유지

/* 센서 고장 판단: 연속 실패 횟수 */
#define IOHWAB_FAULT_CONFIRM_COUNT		(3u)

#endif /* IOHWAB_CFG_H */
