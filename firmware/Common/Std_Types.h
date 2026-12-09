/* 모든 층이 함께 쓰는 반환형과 공통 상수 (AUTOSAR Std_Types 축소판, FIRMWARE-RULES.md 5절) */
#ifndef STD_TYPES_H
#define STD_TYPES_H

#include "Platform_Types.h"
#include "Compiler.h"

/* 실패할 수 있는 공개 함수의 반환형 */
typedef uint8 Std_ReturnType;

#define E_OK		((Std_ReturnType)0u)	// 성공
#define E_NOT_OK	((Std_ReturnType)1u)	// 실패 (값 없음, 시간 초과, 하드웨어 오류 등)

/* 신호 레벨 */
#define STD_HIGH	(1u)	// 핀 High
#define STD_LOW		(0u)	// 핀 Low

/* 설정 스위치 (예: CAN_LOOPBACK_TEST) */
#define STD_ON		(1u)	// 루프백 시험 켬
#define STD_OFF		(0u)	// 루프백 시험 끔

#endif /* STD_TYPES_H */
