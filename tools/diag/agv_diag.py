#!/usr/bin/env python3
"""AGV 진단 PC 도구 (README F10, #58)

STM32 Dcm과 같은 프레임으로 UDS 요청을 보내고 응답을 해석합니다.
  프레임: SOF(0xA5) | LEN | SEQ | DATA | CRC16(CCITT-FALSE, LEN~DATA, 큰 바이트 먼저)

연결
  - SIL: ecu_sim이 만든 가상 시리얼 /tmp/ecu_sim_uart (기본값)
  - 실물: HM-10 BLE 연결은 3주차(#71)에 bleak로 추가 예정. 지금은 직렬 포트 경로만 지원

사용
  python3 tools/diag/agv_diag.py ping
  python3 tools/diag/agv_diag.py count
  python3 tools/diag/agv_diag.py read [--mask 0xFF]
  python3 tools/diag/agv_diag.py clear
  (--port 경로, --timeout 초)
"""
import argparse
import os
import select
import sys
import termios
import time
import tty

SOF = 0xA5
DEFAULT_PORT = "/tmp/ecu_sim_uart"

# 고장코드 이름 (firmware/Bsw/Dem/Dem.c와 같은 표)
DTC_NAMES = {
    0xC10000: "U0100 Jetson 통신 끊김 (하트비트)",
    0x500100: "C1001 초음파 센서 이상",
    0x500200: "C1002 IMU 응답 없음",
    0x500300: "C1003 모터 드라이버 통신 이상",
    0x500400: "C1004 기울어짐",
    0x500500: "C1005 충돌 충격",
    0xC07300: "U0073 CAN 버스오프",
}

NRC_NAMES = {
    0x11: "서비스 미지원",
    0x12: "하위 기능 미지원",
    0x13: "길이 오류",
    0x22: "조건 불충족 (모터 동작 중이거나 고장이 아직 해소되지 않음)",
    0x31: "요청 범위 밖",
}


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (다항식 0x1021, 초깃값 0xFFFF)"""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if (crc & 0x8000) else (crc << 1)
            crc &= 0xFFFF
    return crc


def build_frame(seq: int, data: bytes) -> bytes:
    """요청 데이터를 프레임으로 감쌈"""
    body = bytes([len(data), seq & 0xFF]) + data
    crc = crc16(body)
    return bytes([SOF]) + body + bytes([crc >> 8, crc & 0xFF])


class FrameParser:
    """바이트를 받아 프레임을 꺼냄 (CRC 오류는 버림)"""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, chunk: bytes):
        self.buf += chunk
        frames = []
        while True:
            # SOF까지 버림
            while self.buf and self.buf[0] != SOF:
                self.buf.pop(0)
            if len(self.buf) < 3:
                break
            length = self.buf[1]
            total = length + 5
            if length == 0 or length > 64:
                self.buf.pop(0)
                continue
            if len(self.buf) < total:
                break
            frame = bytes(self.buf[:total])
            del self.buf[:total]
            if crc16(frame[1:3 + length]) == ((frame[3 + length] << 8) | frame[4 + length]):
                frames.append((frame[2], frame[3:3 + length]))
        return frames


class DiagClient:
    """직렬 포트(또는 pty)로 요청을 보내고 같은 SEQ의 응답을 기다림"""

    def __init__(self, port: str, timeout: float):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        tty.setraw(self.fd)
        termios.tcflush(self.fd, termios.TCIOFLUSH)
        self.timeout = timeout
        self.seq = os.urandom(1)[0]   # 실행마다 다른 순번에서 시작
        self.parser = FrameParser()

    def close(self):
        os.close(self.fd)

    def request(self, data: bytes) -> bytes:
        self.seq = (self.seq + 1) & 0xFF
        os.write(self.fd, build_frame(self.seq, data))
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.fd], [], [], 0.05)
            if not ready:
                continue
            for seq, payload in self.parser.feed(os.read(self.fd, 256)):
                if seq == self.seq:
                    return payload
        raise TimeoutError("응답 없음 (ecu_sim 실행 여부와 포트를 확인하세요)")


def check_response(resp: bytes, sid: int):
    """부정 응답이거나 요청 서비스의 긍정 응답(SID + 0x40)이 아니면 예외"""
    if len(resp) >= 3 and resp[0] == 0x7F:
        raise RuntimeError(f"부정 응답: 서비스 0x{resp[1]:02X}, NRC 0x{resp[2]:02X} "
                           f"{NRC_NAMES.get(resp[2], '')}")
    if not resp or resp[0] != ((sid + 0x40) & 0xFF):
        raise RuntimeError(f"예상과 다른 응답: {resp.hex()}")


def status_text(status: int) -> str:
    parts = []
    if status & 0x01:
        parts.append("현재 고장")
    if status & 0x08:
        parts.append("기록됨")
    return ", ".join(parts) if parts else "-"


def cmd_ping(client):
    resp = client.request(bytes([0x3E, 0x00]))
    check_response(resp, 0x3E)
    print("응답 정상 (TesterPresent)")


def cmd_count(client, mask):
    resp = client.request(bytes([0x19, 0x01, mask]))
    check_response(resp, 0x19)
    count = (resp[4] << 8) | resp[5]
    print(f"고장코드 개수 (마스크 0x{mask:02X}): {count}")
    return count


def cmd_read(client, mask):
    resp = client.request(bytes([0x19, 0x02, mask]))
    check_response(resp, 0x19)
    records = []
    for i in range(3, len(resp), 4):
        dtc = (resp[i] << 16) | (resp[i + 1] << 8) | resp[i + 2]
        records.append((dtc, resp[i + 3]))
    if not records:
        print("고장코드 없음")
    for dtc, status in records:
        print(f"  0x{dtc:06X}  상태 0x{status:02X} ({status_text(status)})  {DTC_NAMES.get(dtc, '')}")
    return records


def cmd_clear(client):
    resp = client.request(bytes([0x14, 0xFF, 0xFF, 0xFF]))
    check_response(resp, 0x14)
    print("고장코드 삭제 완료")


def main(argv=None):
    ap = argparse.ArgumentParser(description="AGV 진단 PC 도구 (UDS 일부)")
    ap.add_argument("command", choices=["ping", "count", "read", "clear"])
    ap.add_argument("--port", default=os.environ.get("ECU_SIM_UART", DEFAULT_PORT))
    ap.add_argument("--mask", type=lambda s: int(s, 0), default=0xFF)
    ap.add_argument("--timeout", type=float, default=1.0)
    args = ap.parse_args(argv)

    client = DiagClient(args.port, args.timeout)
    try:
        if args.command == "ping":
            cmd_ping(client)
        elif args.command == "count":
            cmd_count(client, args.mask)
        elif args.command == "read":
            cmd_read(client, args.mask)
        else:
            cmd_clear(client)
    except (TimeoutError, RuntimeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
