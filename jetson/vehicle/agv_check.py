# -*- coding: utf-8 -*-
"""STM32 배선 점검 도구: I2C 선 연결, 고장 상태, CAN 수신 (모터 명령은 보내지 않음)."""
import collections, fcntl, glob, os, socket, struct, threading, time
import stlink_min

NAMES = ['하트비트 끊김', '초음파', 'IMU', '모터 드라이버', '기울어짐', '충돌', 'CAN 버스오프']

# STM32 변수 주소. 펌웨어를 새로 빌드하면 바뀔 수 있어 agv_ecu.elf에서 다시 확인할 것 (지금 값: agv_ecu_1223a.bin)
DEM_RECORDS, SAFETY_STATE, MOTOR_VALID, IMU_READY, IMU = 0x2000041c, 0x200001f4, 0x2000059a, 0x200005a2, 0x200005a4


def rd(bus, addr, reg):
    try:
        fd = os.open('/dev/i2c-%d' % bus, os.O_RDWR)
        try:
            fcntl.ioctl(fd, 0x0703, addr)
            os.write(fd, bytes([reg]))
            return hex(os.read(fd, 1)[0])
        finally:
            os.close(fd)
    except OSError as e:
        return 'X errno %s' % e.errno


def fix_stlink():
    d = [os.path.dirname(p) for p in glob.glob('/sys/bus/usb/devices/*/idProduct') if open(p).read().strip() == '374b'][0]
    cfg = lambda: open(d + '/bConfigurationValue').read().strip()
    if not cfg():
        fd = os.open('/dev/bus/usb/%03d/%03d' % (int(open(d + '/busnum').read()), int(open(d + '/devnum').read())), os.O_RDWR)
        try:
            fcntl.ioctl(fd, 0x5514, 0)
        except OSError as e:
            print('usbreset', e)
        finally:
            os.close(fd)
        time.sleep(1.5)
        if not cfg():
            try:
                open(d + '/bConfigurationValue', 'w').write('1')
            except OSError as e:
                print('setcfg', e)
        time.sleep(0.5)
    return cfg()


def smp(L, n):
    a = [0, 0]
    for _ in range(n):
        v = L.r32(0x40010C08)
        a[0] += not (v >> 6) & 1
        a[1] += not (v >> 7) & 1
    return 'SCL low %d, SDA low %d / %d' % (a[0], a[1], n)


def faults(L, tag):
    u8 = lambda a: L.read(a & ~3, 4)[a & 3]
    r = L.read(DEM_RECORDS, 56)
    print(tag, [(NAMES[i], '고장' if r[i * 8 + 4] & 1 else '정상', r[i * 8 + 5]) for i in range(7)],
          'state', u8(SAFETY_STATE), 'motorValid', u8(MOTOR_VALID), 'imuReady', u8(IMU_READY))


def reset(L):
    L.w32(0xE000EDF0, 0xA05F0000)
    try:
        L.w32(0xE000ED0C, 0x05FA0004)
    except IOError:
        pass


def lines(rounds=6):
    L = stlink_min.STLink()
    crl = None
    try:
        L.connect()
        faults(L, '지금')
        L.w32(0xE0042004, L.r32(0xE0042004) | (1 << 8))
        L.w32(0xE000EDF0, 0xA05F0003)
        time.sleep(0.02)
        crl = L.r32(0x40010C00)
        L.w32(0x40010C00, (crl & 0x00FFFFFF) | 0x44000000)
        time.sleep(0.02)
        print('조용', smp(L, 60))
        stop = [False]
        er = [0, 0]

        def tr():
            while not stop[0]:
                er[0] += 1
                er[1] += rd(1, 0x60, 0).startswith('X')
        th = threading.Thread(target=tr)
        th.start()
        try:
            for k in range(rounds):
                print(k + 1, smp(L, 250))
                time.sleep(0.4)
        finally:
            stop[0] = True
            th.join()
        print('Jetson 읽기/오류', er, 'Jetson에서 본 IMU', [rd(1, 0x68, 0x75) for _ in range(5)])
    finally:
        if crl is not None:
            L.w32(0x40010C00, crl)
        reset(L)
        time.sleep(3)
        try:
            L.connect()
            faults(L, '재시작 후')
            time.sleep(3)
            faults(L, '3초 뒤')
        finally:
            L.close()
