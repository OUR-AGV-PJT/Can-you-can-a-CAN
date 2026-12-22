/*
 * SimInput — SIL 입력 파일 (PC 전용)
 *
 * 시험 스크립트가 쓰는 "이름=값" 텍스트 파일에서 가상 센서 값과 고장을 읽습니다.
 * 파일: 환경 변수 ECU_SIM_INPUT (기본 /tmp/ecu_sim_input), 50ms마다 다시 읽음
 *
 * 이름                기본값   뜻
 * distance_mm         2000     초음파 거리 (4000 초과면 반사파 없음)
 * ultrasonic_fail     0        1: 초음파 고장 (Echo 없음)
 * roll_deci           0        차체 롤 (0.1 deg)
 * pitch_deci          0        차체 피치 (0.1 deg)
 * accel_scale_pct     100      가속도 크기 (%), 300이면 3g → 충격
 * imu_fail            0        1: MPU-6050 응답 없음
 * motor_drv_fail      0        1: PCA9685 응답 없음
 */
#ifndef SIM_INPUT_H
#define SIM_INPUT_H

#include "Std_Types.h"

/* 이름에 해당하는 값 (파일에 없으면 defaultValue) */
sint32 SimInput_Get(const char *name, sint32 defaultValue);

#endif /* SIM_INPUT_H */
