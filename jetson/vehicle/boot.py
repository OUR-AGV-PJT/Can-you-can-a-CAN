# -*- coding: utf-8 -*-
"""Jetson 커널 준비 파일. 재부팅하거나 커널을 새로 연 뒤 한 번 실행:
    exec(open('/workspace/stm32_flash/boot.py', encoding='utf-8').read())
CAN과 모터는 켜지 않음. 커널에서 처음 실행할 때만 앞 카메라를 예열함(뒤에서 약 40초, 상태는 WARM). 다시 실행하면 바뀐 파일(rear_park, park_plan 등)을 새로 읽음."""
import collections, fcntl, hashlib, io, json, os, re, socket, struct, subprocess, sys, threading, time, urllib.request

if globals().get('JT') is not None and JT.is_alive():
    raise RuntimeError('주행 프로그램이 실행 중이라 다시 준비하지 않음 (QUIT.set()으로 먼저 끝낼 것)')

FWD = '/workspace/stm32_flash/'
VD = FWD + 'verify_1222'
SRCDIR = '/workspace/Source_impl/PJT13'
os.makedirs(VD, exist_ok=True)
os.chdir(SRCDIR)            # 모델·설정 파일을 상대 경로로 읽음
for _p in (SRCDIR, FWD[:-1]):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _k in list(sys.modules):
    if _k.split('.')[0] in ('rear_park', 'park_plan', 'color_park', 'bump_drive', 'live_view', 'web_go', 'photo_stops', 'photo_geo', 'saypark_bridge', 'agv_check', 'stlink_min'):
        del sys.modules[_k]

# ---- 셸, CAN (재부팅하면 can0은 꺼진 상태. setcan(True)가 500 kbit/s로 설정하고 켬)
def sh(c,t=20):
    p=subprocess.run(c,shell=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=t); return p.stdout.decode('utf-8','replace')
IDX=int(open('/sys/class/net/can0/ifindex').read())
def attr(t,d): l=4+len(d); return struct.pack('HH',l,t)+d+b'\0'*((4-l%4)%4)
def nl(typ,flags,ifi,body=b''):
    s=socket.socket(socket.AF_NETLINK,socket.SOCK_RAW,0); s.bind((0,0)); s.settimeout(3)
    p=ifi+body; s.send(struct.pack('IHHII',16+len(p),typ,flags,1,0)+p); r=s.recv(65535); s.close(); return r
def setcan(up):
    if up:
        warm_wait()                 # 예열 중에 주행을 시작하면 카메라를 두 번 열게 되므로 끝날 때까지 기다림
        body=attr(18,attr(1,b'can')+attr(2,attr(1,struct.pack('8I',500000,0,0,0,0,0,0,0))+attr(5,struct.pack('II',2,0))))
        e=struct.unpack('i',nl(16,5,struct.pack('BBHiII',0,0,0,IDX,0,0),body)[16:20])[0]
        return e,struct.unpack('i',nl(16,5,struct.pack('BBHiII',0,0,0,IDX,1,1))[16:20])[0]
    return struct.unpack('i',nl(16,5,struct.pack('BBHiII',0,0,0,IDX,0,1))[16:20])[0]
def cd_start(name): 
    f=open(VD+'/'+name,'w'); return subprocess.Popen(['candump','-L','can0'],stdout=f),f,VD+'/'+name
_cs = cd_start

# ---- 주행 상태 변수
OUT = []; EV = []; TR = [None]; BX = [None]; LIVE = [None]; QUIT = threading.Event(); T00 = time.time(); JT = None
def say(*a): OUT.append('%.1f '%(time.time()-T00)+' '.join(map(str,a)))

# ---- 모듈 (rear_park, park_plan은 배포된 파일을 그대로 읽음)
import agv_check as AC, stlink_min
import pjt13_can as PC
from agv13.controller import AUTO, MANUAL
import bump_drive as BD, live_view as LV
import rear_park as RP

if BD.BumpDrive.tick.__name__ != 'tick2':       # 한 번만 감쌈
    _tk = BD.BumpDrive.tick
    def tick2(self,tag):
        if LIVE[0]: LIVE[0].tag=tag
        return _tk(self,tag)
    BD.BumpDrive.tick = tick2


class Relay(object):
    def __init__(self): self.on=True; threading.Thread(target=self.loop,daemon=True).start()
    def loop(self):
        while self.on:
            try:
                s=urllib.request.urlopen('http://%s:8080/stream.mjpg'%os.environ.get('SAYPARK_PI_HOST','raspberrypi.local'),timeout=3); buf=b''; nx=0
                while self.on:
                    buf+=s.read(8192); e=buf.rfind(bytes([255,217])); a=buf.rfind(bytes([255,216]),0,e) if e>0 else -1
                    if a>=0:
                        if time.time()>nx: LV.put('rear.jpg',buf[a:e+2]); nx=time.time()+0.2
                        buf=buf[e+2:]
            except Exception: time.sleep(1)


def start_ok(hw): return not(hw.fault or hw.estop[0] or hw.dist is None or hw.dist<100)


def cam_restart(cam, sec=8):
    """멈춘 카메라를 닫고 다시 엶 (구독은 유지됨). 닫기가 걸려도 sec초 뒤에는 돌아옴"""
    t=threading.Thread(target=cam.restart,daemon=True); t.start(); t.join(sec); return not t.is_alive()


def cam_ok(agv,sec=30):
    """앞 카메라 화면과 길 인식이 들어올 때까지 기다림. 5초 동안 새 화면이 없으면 카메라만 다시 엶(최대 2번).
    jetbot 카메라는 읽기가 한 번 실패하면 읽는 스레드가 끝나 다시 살아나지 않음"""
    e=time.time()+sec; last=agv.frame_time; t=time.time(); n=0
    while time.time()<e and not QUIT.is_set():
        if agv.frame_time!=last: last,t=agv.frame_time,time.time()
        if agv.pred is not None and agv.latest_frame() is not None and time.monotonic()-agv.frame_time<0.5: return True
        if time.time()-t>5 and n<2:
            n+=1; c=agv.hw.camera; say('앞 화면 없음: 카메라 다시 열기 %d번째'%n,'읽기 스레드',c.thread.is_alive()); say('다시 열기 결과',cam_restart(c)); t=time.time()
        time.sleep(0.1)
    return False


def cam_warm():
    """재부팅 뒤 첫 주행용 예열: 길 모델을 먼저 GPU에 올리고, 그다음 카메라를 열어 화면 20장을 받고 닫음. CAN·모터 사용 안 함"""
    t0=time.time()
    try:
        from jetbot import Camera
        from agv13.config import load_config
        from agv13.perception import try_load_model
        cfg=load_config(); m,WARM['model']=try_load_model(cfg['checkpoint']); WARM['model_s']=round(time.time()-t0,1)
        for k in range(3):
            c=None; n=[0]; WARM['try']=k+1
            try:
                c=Camera.instance(width=cfg['camera_width'],height=cfg['camera_height'])
                def seen(ch): n[0]+=1
                c.observe(seen,names='value'); e=time.time()+10
                while n[0]<20 and time.time()<e: time.sleep(0.05)
                if n[0]>=20: WARM['pred']=m.predict(c.value) if m else None; WARM['ok']=True
            except Exception as x: WARM['error']=repr(x)[:200]
            finally:
                WARM['frames']=n[0]
                if c is not None: q=threading.Thread(target=c.stop,daemon=True); q.start(); q.join(8); WARM['closed']=not q.is_alive()
            if WARM.get('ok'): break
            time.sleep(2)
    except BaseException as x: WARM['error']=repr(x)[:200]
    finally: WARM['sec']=round(time.time()-t0,1); WARM['done']=True


def warm_wait(sec=90):
    e=time.time()+sec
    while WT is not None and WT.is_alive() and time.time()<e: time.sleep(0.1)
    if not WARM.get('ok'): say('카메라 예열 안 됨',WARM)
    return bool(WARM.get('ok'))


def rear_go2(sec,logname,here):
    agv=h=br=rl=None
    try:
        setcan(True); h=_cs(logname); rl=Relay(); agv=RP.ParkAgv(); LIVE[0]=LV.Live(agv); LIVE[0].tag='명령 기다리는 중'; hw=agv.hw
        br=RP.make_bridge(hw); br.start(); time.sleep(6); cam=cam_ok(agv)
        say('준비',hw.dist,hw.angle,hw.estop,hw.fault,'Pi',br.pi_link,'길',agv.pred)
        if not cam or not br.pi_link or not start_ok(hw): say('출발 조건 미달'); return
        def show(t): LIVE[0].tag=t
        d=RP.RearPark(agv,say,QUIT,br,'초록색',show); BX[0]=d; d.t0=time.time(); d.phase='WAIT'
        if here:
            e=time.time()+30
            while br.nav.state=='IDLE' and time.time()<e and not QUIT.is_set(): d.tick('WAIT'); time.sleep(0.03)
            e=time.time()+1.2
            while time.time()<e: d.tick('WAIT'); time.sleep(0.03)
            if br.nav.state=='SEARCH' and not d.sweep(): say('칸을 찾지 못함',br.nav.slot); return
            if br.nav.state not in ('FOUND','REVERSING'): say('명령 없음',br.nav.state); return
        r=d.park(sec); say('결과',r,br.nav.fail_reason); time.sleep(3)
        say('정지 뒤 모터',hw.applied,'estop',hw.estop,'상태',br.nav.state,'칸',br.nav.slot)
    except BaseException as x: import traceback; say('오류',traceback.format_exc()[-900:])
    finally:
        if agv: agv.hw.enabled=False; agv.set_mode(MANUAL); agv.hw.stop(); time.sleep(0.5)
        if br: EV.extend(br.events); br.stop()
        if agv:
            agv.hw.release_stop(); time.sleep(0.5); say('끝 모터',agv.hw.applied,'estop',agv.hw.estop); TR[0]=list(agv.hw.trace)
            if LIVE[0]: LIVE[0].stop()
            agv.close(); agv.hw.shutdown()
        if rl: rl.on=False
        if h: h[0].terminate(); h[0].wait(); h[1].close()
        setcan(False); say('DONE')


def lap_go(sec,logname):
    agv=h=None
    try:
        setcan(True); h=_cs(logname); agv=RP.ParkAgv(); LIVE[0]=LV.Live(agv); LIVE[0].tag='곧 출발 (촬영 주행)'; hw=agv.hw; time.sleep(5); cam=cam_ok(agv)
        say('준비',hw.dist,hw.angle,hw.estop,hw.fault,'길',agv.pred)
        if not cam or not start_ok(hw):say('출발 조건 미달'); return
        BX[0]=BD.BumpDrive(agv,say,QUIT); BX[0].run(sec)
    except BaseException: import traceback; say('오류',traceback.format_exc()[-900:])
    finally:
        if agv:
            agv.hw.enabled=False; agv.set_mode(MANUAL); agv.hw.stop(); time.sleep(0.5); agv.hw.release_stop(); time.sleep(0.5)
            say('끝 모터',agv.hw.applied,'estop',agv.hw.estop,'오류',agv.hw.fault); TR[0]=list(agv.hw.trace)
            if LIVE[0]: LIVE[0].stop()
            agv.close(); agv.hw.shutdown()
        if h: h[0].terminate(); h[0].wait(); h[1].close()
        setcan(False); say('DONE')


def obs_go(sec,logname):
    agv=h=None
    try:
        setcan(True); h=_cs(logname); agv=RP.ParkAgv(); LIVE[0]=LV.Live(agv); LIVE[0].tag='장애물 시험 준비'; hw=agv.hw; time.sleep(4)
        q=[]
        for _ in range(20): q.append(hw.dist); time.sleep(0.1)
        say('정지 거리',q,'기울기',hw.angle,'길',agv.pred)
        v=sorted(x for x in q if x is not None)
        if len(v)<15 or not 120<v[len(v)//2]<700: say('상자가 안 보임: 출발하지 않음'); return
        if not start_ok(hw): say('출발 조건 미달',hw.estop,hw.fault); return
        b=BD.BumpDrive(agv,say,QUIT); BX[0]=b
        def norec(n): b.why='걸림으로 판단(후진 막음)'; return False
        b.recover=norec
        def watch():
            while not QUIT.is_set() and JT.is_alive():
                if hw.estop[0]==1: say('비상정지 원인',hw.estop[1],'거리',hw.dist); time.sleep(0.6); QUIT.set()
                time.sleep(0.005)
        threading.Thread(target=watch,daemon=True).start(); b.run(sec)
    except BaseException: import traceback; say('오류',traceback.format_exc()[-900:])
    finally:
        if agv:
            agv.hw.enabled=False; agv.set_mode(MANUAL); agv.hw.stop(); time.sleep(0.5); agv.hw.release_stop(); time.sleep(1)
            say('끝 모터',agv.hw.applied,'estop',agv.hw.estop,'거리',agv.hw.dist); TR[0]=list(agv.hw.trace)
            if LIVE[0]: LIVE[0].stop()
            agv.close(); agv.hw.shutdown()
        QUIT.set()
        if h: h[0].terminate(); h[0].wait(); h[1].close()
        setcan(False); say('DONE')


exec(io.open(FWD + 'photo_go.py', encoding='utf-8').read())
from web_go import web_go


def ready_check():
    """켜지 않고 확인만: CAN 장치, 카메라 장치, 필요한 이름"""
    names = 'sh setcan _cs say OUT EV QUIT BX TR LIVE T00 Relay start_ok RP BD LV AC stlink_min rear_go2 lap_go obs_go photo_go web_go MANUAL'.split()
    return dict(missing=[n for n in names if n not in globals()], tick=BD.BumpDrive.tick.__name__, wrapped_once=_tk.__name__ == 'tick',
                can0=open('/sys/class/net/can0/operstate').read().strip() if os.path.exists('/sys/class/net/can0') else '없음',
                camera=os.path.exists('/dev/video0'), argus=os.path.exists('/tmp/argus_socket'), rear_park=RP.__file__, color_park=RP.color_park.__file__)


if not globals().get('WARM',{}).get('ok') and not (globals().get('WT') and WT.is_alive()):      # 커널마다 한 번
    WARM={}; WT=threading.Thread(target=cam_warm,daemon=True); WT.start()
print('준비 끝', ready_check(), '카메라 예열', WARM if WARM.get('done') else '진행 중 (약 40초, WARM으로 확인)')
