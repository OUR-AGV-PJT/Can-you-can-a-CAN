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
  python3 tools/diag/agv_diag.py log [--out fault_log.txt] [--follow 1.0]
  (--port 경로, --timeout 초)

고장 기록 (log, #82·#84)
  - STM32는 파일 시스템이 없어 고장이 날 때마다 RAM에 한 줄씩 쌓고(최근 16줄), 이 도구가 0xBA로 가져와 txt에 덧붙입니다.
  - 한 줄: PC 시각 | 부팅 후 ms | 순번 | 고장코드 | 발생/해소 | 발생 위치 | 원인 | 측정값
  - 이어 읽을 순번은 <out>.seq 파일에 저장합니다. ECU가 재부팅되면(시각이 거꾸로 가면) 처음부터 다시 읽습니다.
  - SIL(ecu_sim)은 같은 형식으로 직접 파일에 씁니다(ECU_FAULT_LOG).
"""
import argparse
import datetime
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

# 고장 기록의 발생 위치와 원인 (firmware/Target/host/main.c sim_faultText와 같음)
FAULT_TEXT = {
    0xC10000: ("Jetson 통신(CAN)", "하트비트 끊김"),
    0x500100: ("초음파 센서(HC-SR04)", "Echo 응답 없음"),
    0x500200: ("IMU(MPU-6050)", "I2C 응답 없음"),
    0x500300: ("모터 드라이버(PCA9685)", "I2C 쓰기 실패"),
    0x500400: ("IMU(MPU-6050)", "기울어짐 지속"),
    0x500500: ("IMU(MPU-6050)", "충돌 충격"),
    0xC07300: ("CAN 컨트롤러", "버스오프"),
}

SID_READ_FAULT_LOG = 0xBA
LOG_ENTRY_SIZE = 20
NO_U16 = 0xFFFF
NO_S16 = 0x7FFF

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


def dtc_text(dtc: int) -> str:
    """3바이트 고장코드 → U0100 같은 표기"""
    hi = (dtc >> 16) & 0xFF
    return f"{'PCBU'[hi >> 6]}{(hi >> 4) & 0x3:X}{hi & 0xF:X}{(dtc >> 8) & 0xFF:02X}"


def parse_log_entry(b: bytes) -> dict:
    """0xBA 응답의 한 줄(20바이트) 해석"""
    u16 = lambda i: (b[i] << 8) | b[i + 1]  # noqa: E731
    s16 = lambda i: u16(i) - 0x10000 if u16(i) >= 0x8000 else u16(i)  # noqa: E731
    return {
        "seq": u16(0),
        "time_ms": (b[2] << 24) | (b[3] << 16) | (b[4] << 8) | b[5],
        "dtc": (b[6] << 16) | (b[7] << 8) | b[8],
        "failed": b[9] == 1,
        "distance": u16(10), "roll": s16(12), "pitch": s16(14), "accel": u16(16), "hb_age": u16(18),
    }


def format_log_line(e: dict, now: datetime.datetime) -> str:
    """ecu_sim(sim_flush_fault_log)과 같은 한 줄 형식"""
    where, why = FAULT_TEXT.get(e["dtc"], ("?", "?"))
    val = lambda v, none, fmt: "-" if v == none else fmt(v)  # noqa: E731
    values = (f"거리={val(e['distance'], NO_U16, lambda v: f'{v}mm')} "
              f"롤={val(e['roll'], NO_S16, lambda v: f'{v / 10:.1f}deg')} "
              f"피치={val(e['pitch'], NO_S16, lambda v: f'{v / 10:.1f}deg')} "
              f"가속도={val(e['accel'], NO_U16, lambda v: f'{v}mg')} "
              f"하트비트경과={val(e['hb_age'], NO_U16, lambda v: f'{v}ms')}")
    return (f"{now:%Y-%m-%d %H:%M:%S}.{now.microsecond // 1000:03d} | +{e['time_ms']}ms | #{e['seq']} | "
            f"{dtc_text(e['dtc'])} | {'발생' if e['failed'] else '해소'} | {where} | {why} | {values}")


def read_fault_log(client, from_seq: int):
    """from_seq부터 남은 기록을 모두 읽음 → (기록 목록, 다음 순번)"""
    entries = []
    seq = from_seq & 0xFFFF
    while True:
        resp = client.request(bytes([SID_READ_FAULT_LOG, seq >> 8, seq & 0xFF]))
        check_response(resp, SID_READ_FAULT_LOG)
        seq, count = (resp[1] << 8) | resp[2], resp[3]
        for i in range(count):
            entries.append(parse_log_entry(resp[4 + i * LOG_ENTRY_SIZE: 4 + (i + 1) * LOG_ENTRY_SIZE]))
        if count == 0:
            return entries, seq


def cmd_log(client, out_path: str, follow: float):
    """새 고장 기록을 txt 파일 끝에 덧붙임 (follow > 0이면 그 간격으로 계속)"""
    state_path = out_path + ".seq"
    next_seq, last_ms = 0, 0
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            next_seq, last_ms = (int(x) for x in f.read().split())
    while True:
        entries, seq = read_fault_log(client, next_seq)
        if not entries and next_seq:
            # ECU가 재부팅되면 순번이 1부터 다시 시작하므로, ECU의 가장 최근 기록 시각이 지난번보다 이전인지 확인
            stored, _ = read_fault_log(client, 0)
            if stored and stored[-1]["time_ms"] < last_ms:
                print("ECU 재부팅 감지: 처음부터 다시 읽습니다")
                entries, seq = stored, (stored[-1]["seq"] + 1) & 0xFFFF
        now = datetime.datetime.now()
        if entries:
            with open(out_path, "a", encoding="utf-8") as f:
                for e in entries:
                    line = format_log_line(e, now)
                    f.write(line + "\n")
                    print(line)
            next_seq, last_ms = seq, entries[-1]["time_ms"]
            with open(state_path, "w", encoding="utf-8") as f:
                f.write(f"{next_seq} {last_ms}")
        elif follow <= 0:
            print("새 고장 기록 없음")
        if follow <= 0:
            return len(entries)
        time.sleep(follow)


def main(argv=None):
    ap = argparse.ArgumentParser(description="AGV 진단 PC 도구 (UDS 일부)")
    ap.add_argument("command", choices=["ping", "count", "read", "clear", "log"])
    ap.add_argument("--port", default=os.environ.get("ECU_SIM_UART", DEFAULT_PORT))
    ap.add_argument("--mask", type=lambda s: int(s, 0), default=0xFF)
    ap.add_argument("--timeout", type=float, default=1.0)
    ap.add_argument("--out", default="fault_log.txt", help="log: 고장 기록을 덧붙일 txt 파일")
    ap.add_argument("--follow", type=float, default=0.0, help="log: 0보다 크면 이 간격(초)으로 계속 가져옴")
    args = ap.parse_args(argv)

    client = DiagClient(args.port, args.timeout)
    try:
        if args.command == "ping":
            cmd_ping(client)
        elif args.command == "count":
            cmd_count(client, args.mask)
        elif args.command == "read":
            cmd_read(client, args.mask)
        elif args.command == "log":
            cmd_log(client, args.out, args.follow)
        else:
            cmd_clear(client)
    except KeyboardInterrupt:
        print("고장 기록 가져오기 종료")
    except (TimeoutError, RuntimeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
