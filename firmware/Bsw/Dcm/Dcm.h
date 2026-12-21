/*
 * Dcm — 진단 통신 (BSW, README F10 일부, UDS ISO 14229 일부)
 *
 * HM-10(Uart)으로 받은 바이트를 프레임으로 모아 UDS 요청을 처리하고 같은 형식으로 응답합니다.
 *
 * 프레임: SOF(0xA5) | LEN | SEQ | DATA(LEN) | CRC16(상위, 하위)
 *   - CRC16: CRC-16/CCITT-FALSE (다항식 0x1021, 초깃값 0xFFFF), 범위 LEN ~ DATA
 *   - 응답은 요청과 같은 SEQ
 *   - 길이·CRC 오류 프레임은 버림
 *   - 직전과 SEQ·내용이 같은 요청(재전송)은 다시 실행하지 않고 직전 응답을 다시 보냄
 *
 * UDS 서비스
 *   0x3E 00        TesterPresent                    → 7E 00
 *   0x19 01 mask   고장코드 개수                      → 59 01 가용마스크 01 개수(2)
 *   0x19 02 mask   고장코드 목록                      → 59 02 가용마스크 [DTC(3) 상태(1)]...
 *   0x14 FF FF FF  고장코드 전체 삭제                  → 54 (모터 정지 + 고장 해소 상태에서만)
 *   0xBA 순번(2)   고장 기록 읽기 (순번 이상, 최대 3줄) → FA 다음순번(2) 줄수 [줄 20바이트]...
 *                  줄: 순번(2) 시각ms(4) DTC(3) 발생1/해소0(1) 거리mm(2) 롤(2) 피치(2) 가속도mg(2) 하트비트경과ms(2)
 *                  측정값 없음: 거리·가속도·하트비트 0xFFFF, 롤·피치 0x7FFF
 *   부정 응답: 7F 서비스 NRC (11 미지원, 12 하위기능 미지원, 13 길이 오류, 22 조건 불충족, 31 범위 밖)
 *
 * 블루투스로는 주행 명령을 받지 않습니다. 인증 후 삭제는 후속 과제입니다.
 */
#ifndef DCM_H
#define DCM_H

#include "Std_Types.h"

/* 수신 상태·직전 순번 초기화 */
void Dcm_Init(void);


/* 100ms 태스크: 받은 바이트로 프레임을 모아 요청 처리 */
void Dcm_MainFunction(void);


/* CRC-16/CCITT-FALSE (시험·PC 도구와 같은 계산) */
uint16 Dcm_Crc16(const uint8 *data, uint16 length);

#endif /* DCM_H */
