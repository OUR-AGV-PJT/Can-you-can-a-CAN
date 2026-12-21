"""주행 로그 저장·주기 통계 시험 (#64, #65)"""
import os
import time

import can

import agv_logger
import cycle_stats


def test_format_line_candump_compatible():
    msg = can.Message(timestamp=1733800000.123456, arbitration_id=0x100,
                      data=bytes([0x32, 0xEC, 0x72, 0x00]), is_extended_id=False)
    assert agv_logger.format_line(msg, "can0") == "(1733800000.123456) can0 100#32EC7200\n"
    ext = can.Message(timestamp=1.0, arbitration_id=0x18FF0001, data=b"", is_extended_id=True)
    assert agv_logger.format_line(ext, "can0") == "(1.000000) can0 18FF0001#\n"


def test_format_line_decodes_with_cantools(db):
    msg = can.Message(timestamp=1.0, arbitration_id=0x220,
                      data=bytes.fromhex("5e0183ff1e0009"), is_extended_id=False)
    line = agv_logger.format_line(msg, "vcan0")
    fid, hexdata = line.split()[2].split("#")
    assert db.decode_message(int(fid, 16), bytes.fromhex(hexdata))["Roll"] == -12.5


def test_rotation_and_total_cap(tmp_path):
    log = agv_logger.RotatingLog(str(tmp_path), max_file_bytes=1000, max_total_bytes=3000, flush_sec=0)
    line = "(1733800000.000000) can0 100#32EC7200\n"            # 39바이트
    for _ in range(400):                                         # 약 15.6KB
        log.write(line)
    log.close()
    files = log.files()
    sizes = [os.path.getsize(p) for p in files]
    assert all(s <= 1000 + len(line) for s in sizes)
    assert sum(sizes) <= 3000 + 1000                             # 상한 + 지금 쓰던 파일 하나
    assert log.deleted                                           # 오래된 파일이 지워짐
    assert files[-1] == log.path                                 # 가장 최근 파일은 남음


def test_cycle_stats(tmp_path):
    path = tmp_path / "run.log"
    t = 1000.0
    lines = []
    for i in range(50):
        gap = 0.045 if i == 25 else 0.020                         # 한 번 45ms로 늦음
        t += gap
        lines.append("({:.6f}) vcan0 080#{:02X}\n".format(t, 0x10 | (i & 0x0F)))
    path.write_text("".join(lines))
    s = cycle_stats.stats_for(cycle_stats.read_times([str(path)])[0x080], 20)
    assert s["count"] == 50
    assert abs(s["min"] - 20.0) < 0.01 and abs(s["max"] - 45.0) < 0.01
    assert s["late"] == 1


def test_logger_process_records_virtual_bus(tmp_path):
    """run()이 버스에서 받은 프레임을 파일로 남김"""
    channel = "logger_{}".format(time.monotonic())
    sender = can.Bus(channel=channel, interface="virtual")

    class Args(object):
        pass
    args = Args()
    args.channel, args.interface, args.name = channel, "virtual", "can0"
    args.dir, args.max_file_mb, args.max_total_mb = str(tmp_path), 1, 5
    args.flush_sec, args.fsync, args.duration = 0.1, False, 0.4

    import threading
    th = threading.Thread(target=agv_logger.run, args=(args, [False]))
    th.start()
    time.sleep(0.1)
    for i in range(5):
        sender.send(can.Message(arbitration_id=0x080, data=bytes([i]), is_extended_id=False))
    th.join(2)
    sender.shutdown()
    text = "".join(open(p).read() for p in sorted(tmp_path.iterdir()))
    assert text.count(" can0 080#") == 5
