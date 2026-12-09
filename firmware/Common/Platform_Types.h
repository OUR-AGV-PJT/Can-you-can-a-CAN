/* 플랫폼(CPU)마다 크기가 정해진 기본 타입 (AUTOSAR Platform_Types 축소판) */
#ifndef PLATFORM_TYPES_H
#define PLATFORM_TYPES_H

#include <stdint.h>
#include <stdbool.h>

/* CPU 정보 (STM32F103: 32비트, 리틀 엔디언) */
#define CPU_TYPE_32			(32u)	// 32비트 CPU
#define LOW_BYTE_FIRST		(0u)	// 리틀 엔디언
#define HIGH_BYTE_FIRST		(1u)	// 빅 엔디언
#define CPU_TYPE			CPU_TYPE_32		// 이 칩은 32비트
#define CPU_BYTE_ORDER		LOW_BYTE_FIRST	// 이 칩은 리틀 엔디언

/* 정수 타입 */
typedef uint8_t		uint8;
typedef int8_t		sint8;
typedef uint16_t	uint16;
typedef int16_t		sint16;
typedef uint32_t	uint32;
typedef int32_t		sint32;
typedef uint64_t	uint64;
typedef int64_t		sint64;

/* 실수 타입 */
typedef float		float32;
typedef double		float64;

/* 참·거짓 타입과 값 */
typedef bool		boolean;

#ifndef TRUE
#define TRUE		(true)	// 참
#endif

#ifndef FALSE
#define FALSE		(false)	// 거짓
#endif

#endif /* PLATFORM_TYPES_H */
