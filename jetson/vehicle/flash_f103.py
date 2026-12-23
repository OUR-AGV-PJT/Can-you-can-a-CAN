# -*- coding: utf-8 -*-
"""STM32F103 플래시 굽기. ST-Link J16은 16비트 쓰기를 지원하지 않아, 32비트 접근(0x35·0x36)만으로
RAM에 쓰기 코드와 1KB 데이터를 올리고 코어가 2바이트씩 굽게 함."""
import struct, time
import stlink_min
F=0x40022000
CODE=(0x800C8804,0x07EE68DD,0x2614D4FC,0xD1034235,0x31023002,0xD1F33A01,0xBF00BE00)
ACODE=0x20000000; ADATA=0x20000400; ATEST=0x20001000; END=ACODE+0x18
FF=bytes([255])

def halted(L,t=1.0):
    e=time.time()+t
    while not L.r32(0xE000EDF0)&(1<<17):
        if time.time()>e: raise IOError('코어가 멈추지 않음')

def reg(L,n,v):
    L.w32(0xE000EDF8,v); L.w32(0xE000EDF4,0x10000|n)
    e=time.time()+0.5
    while not L.r32(0xE000EDF0)&(1<<16):
        if time.time()>e: raise IOError('레지스터 쓰기 시간 초과')

def getreg(L,n):
    L.w32(0xE000EDF4,n)
    while not L.r32(0xE000EDF0)&(1<<16): pass
    return L.r32(0xE000EDF8)

def put(L,a,data):
    for i in range(0,len(data),4): L.w32(a+i,struct.unpack_from('<I',data,i)[0])
    if L.read(a,len(data))!=data: raise IOError('RAM 확인 실패 0x%08x'%a)

def copy(L,dst,data):
    """data(1KB)를 RAM에 올리고 코어가 dst로 2바이트씩 복사"""
    put(L,ADATA,data)
    for n,v in ((0,ADATA),(1,dst),(2,len(data)//2),(3,F),(15,ACODE),(16,0x01000000)): reg(L,n,v)
    L.w32(0xE000EDF0,0xA05F0009); time.sleep(0.03); halted(L)
    pc=getreg(L,15); left=getreg(L,2)
    if pc!=END or left: raise IOError('쓰기 코드 이상 pc=0x%x 남음=%d SR=0x%x'%(pc,left,L.r32(F+0x0C)))

def ready(L):
    e=time.time()+1
    while L.r32(F+0x0C)&1:
        if time.time()>e: raise IOError('플래시 BUSY')
    s=L.r32(F+0x0C)
    if s&0x14: raise IOError('플래시 오류 SR=0x%x'%s)

def flash(img,log,write=True):
    """write=False: RAM 시험만. True: 다른 쪽만 굽고 128KB 전체 확인 결과를 반환"""
    full=img.ljust(131072,FF)
    L=stlink_min.STLink()
    try:
        L.connect(); L.w32(0xE0042004,L.r32(0xE0042004)|0x100)
        L.w32(0xE000EDF0,0xA05F0003); halted(L)
        L.w32(0xE000EDFC,0x01000001)
        try: L.w32(0xE000ED0C,0x05FA0004)
        except IOError: pass
        time.sleep(0.1); halted(L); log.append('리셋 직후 정지 pc=0x%08x'%getreg(L,15))
        L.w32(0xE000EDF0,0xA05F000B)
        put(L,ACODE,struct.pack('<7I',*CODE))
        t=full[:1024]; copy(L,ATEST,t)
        if L.read(ATEST,1024)!=t: raise IOError('RAM 시험 불일치')
        log.append('RAM 시험 통과')
        if not write: return None
        old=L.read(0x08000000,131072)
        todo=[p for p in range(0,131072,1024) if old[p:p+1024]!=full[p:p+1024]]; log.append('바꿀 쪽 %d'%len(todo))
        L.w32(F+4,0x45670123); L.w32(F+4,0xCDEF89AB)
        if L.r32(F+0x10)&0x80: raise IOError('잠금 해제 실패')
        L.w32(F+0x0C,0x34)
        for p in todo:
            L.w32(F+0x10,2); L.w32(F+0x14,0x08000000+p); L.w32(F+0x10,0x42); time.sleep(0.025); ready(L)
            L.w32(F+0x10,1); copy(L,0x08000000+p,full[p:p+1024]); ready(L); L.w32(F+0x10,0); log.append('쪽 %d'%(p//1024))
        L.w32(F+0x10,0x80)
        ok=L.read(0x08000000,131072)==full; log.append('전체 128KB 확인 %s'%ok)
        return ok
    finally:
        try: L.w32(0xE000EDF0,0xA05F0003); L.w32(0xE000EDFC,0)   # 인터럽트 막기·리셋 정지 해제 (코어는 멈춘 채, 뒤에 agv_check.reset 필요)
        finally: L.close()
