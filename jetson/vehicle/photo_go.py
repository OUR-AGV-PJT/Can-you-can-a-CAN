# -*- coding: utf-8 -*-
# 커널에서 exec로 읽어 쓰는 촬영 실행 함수 (lap_go와 같은 시작·종료 순서)
def photo_go(sec, logname, want=('purple', 'green', 'orange', 'yellow'), keep_p=None):
    agv = h = rl = cam = None
    try:
        import photo_stops
        cam = photo_stops.RearCam()
        setcan(True); h = _cs(logname); rl = Relay(); agv = RP.ParkAgv(); LIVE[0] = LV.Live(agv); LIVE[0].tag = '곧 출발 (칸 촬영)'; hw = agv.hw; time.sleep(5)
        say('준비', hw.dist, hw.angle, hw.estop, hw.fault, '길', agv.pred, '후방 화면 나이 %.2f초' % (time.time() - cam.t))
        if not start_ok(hw) or time.time() - cam.t > 0.5:
            say('출발 조건 미달'); return
        def show(t): LIVE[0].note = t
        BX[0] = photo_stops.PhotoStops(agv, say, QUIT, cam, want, show, keep_p or photo_stops.KEEP)
        BX[0].go_all(sec)
    except BaseException:
        import traceback; say('오류', traceback.format_exc()[-900:])
    finally:
        if agv:
            agv.hw.enabled = False; agv.set_mode(MANUAL); agv.hw.stop(); time.sleep(0.5); agv.hw.release_stop(); time.sleep(0.5)
            say('끝 모터', agv.hw.applied, 'estop', agv.hw.estop, '오류', agv.hw.fault); TR[0] = list(agv.hw.trace)
            if LIVE[0]: LIVE[0].stop()
            agv.close(); agv.hw.shutdown()
        if cam: cam.close()
        if rl: rl.on = False
        if h: h[0].terminate(); h[0].wait(); h[1].close()
        setcan(False); say('DONE')
