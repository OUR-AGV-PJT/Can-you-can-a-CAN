/* 컴파일러마다 다른 표기를 감추는 매크로 (AUTOSAR Compiler 축소판, GCC 기준) */
#ifndef COMPILER_H
#define COMPILER_H

#include <stddef.h>

/* 널 포인터 */
#ifndef NULL_PTR
#define NULL_PTR		((void *)0)	// 가리키는 곳 없음
#endif

/* 인라인 함수 */
#define INLINE			inline			// 호출 대신 코드를 그 자리에 펼침
#define LOCAL_INLINE	static inline	// 이 파일 안에서만 쓰는 인라인

/* 사용하지 않는 인자 경고(-Wextra) 억제 */
#define COMPILER_UNUSED(x)	((void)(x))	// 안 쓰는 인자 표시

#endif /* COMPILER_H */
