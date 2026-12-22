# -*- coding: utf-8 -*-
"""ST-Link V2-1 최소 접근 도구 (usbfs 직접 사용, 추가 패키지 없음)."""
import ctypes, fcntl, glob, os, struct


class Bulk(ctypes.Structure):
    _fields_ = [('ep', ctypes.c_uint), ('len', ctypes.c_uint), ('timeout', ctypes.c_uint), ('data', ctypes.c_void_p)]


class STLink(object):
    def __init__(self):
        for p in glob.glob('/sys/bus/usb/devices/*/idProduct'):
            d = os.path.dirname(p)
            if open(p).read().strip() == '374b':
                break
        else:
            raise IOError('ST-Link 없음')
        if not open(d + '/bConfigurationValue').read().strip():
            raise IOError('ST-Link USB 설정 안 됨')
        self.fd = os.open('/dev/bus/usb/%03d/%03d' % (int(open(d + '/busnum').read()), int(open(d + '/devnum').read())), os.O_RDWR)
        fcntl.ioctl(self.fd, 0x8004550F, struct.pack('I', 0))

    def bulk(self, ep, data):
        buf = ctypes.create_string_buffer(data, len(data)) if isinstance(data, bytes) else ctypes.create_string_buffer(data)
        b = Bulk(ep, len(buf), 2000, ctypes.addressof(buf))
        n = fcntl.ioctl(self.fd, 0xC0185502, b)
        return buf.raw[:n]

    def cmd(self, c, rx=0, tx=None):
        self.bulk(0x01, bytes(c).ljust(16, b'\0'))
        if tx is not None:
            self.bulk(0x01, tx)
        return self.bulk(0x81, rx) if rx else b''

    def connect(self):
        v = self.cmd([0xF1], 6)
        mode = self.cmd([0xF5], 2)[0]
        if mode == 0:
            self.cmd([0xF3, 0x07])
        r = struct.unpack('<II', self.cmd([0xF7], 8))
        self.volt = 2.0 * r[1] * 1.2 / r[0] if r[0] else 0
        self.version = struct.unpack('>H', v[:2])[0]
        st = self.cmd([0xF2, 0x30, 0xA3], 2)[0]
        idc = self.cmd([0xF2, 0x31], 12)
        return mode, st, struct.unpack('<I', idc[4:8])[0]

    def status(self):
        return self.cmd([0xF2, 0x3B], 2)[0]

    def read(self, addr, n):
        out = b''
        while len(out) < n:
            k = min(1024, n - len(out))
            out += self.cmd(b'\xF2\x07' + struct.pack('<IH', addr + len(out), k), k)
            s = self.status()
            if s != 0x80:
                raise IOError('읽기 오류 0x%02x @0x%08x' % (s, addr + len(out)))
        return out

    def r32(self, a):
        return struct.unpack('<I', self.cmd(b'\xF2\x36' + struct.pack('<I', a), 8)[4:8])[0]

    def w32(self, a, v):
        s = self.cmd(b'\xF2\x35' + struct.pack('<II', a, v), 2)[0]
        if s != 0x80:
            raise IOError('쓰기 오류 0x%02x' % s)

    def close(self):
        try:
            self.cmd([0xF2, 0x21])
        finally:
            fcntl.ioctl(self.fd, 0x80045510, struct.pack('I', 0))
            os.close(self.fd)
