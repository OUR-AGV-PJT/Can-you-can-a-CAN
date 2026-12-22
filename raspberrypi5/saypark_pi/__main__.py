"""SayPark Pi 5 명령줄

    python3 -m saypark_pi run                    # 전체 실행 (마이크·카메라·스피커·MQTT)
    python3 -m saypark_pi run --text             # 마이크 대신 키보드 문장 입력
    python3 -m saypark_pi run --local --text     # MQTT·Jetson 없이 혼자 시험 (보낸 메시지 출력)
    python3 -m saypark_pi run --web --no-voice   # 웹 명령만 받기 (Firestore, 마이크 없이)
    python3 -m saypark_pi parse "3번 칸에 주차해"  # 명령 해석만
    python3 -m saypark_pi detect --image slot.jpg --save out.jpg   # 색 칸 인식만
    python3 -m saypark_pi detect --camera        # 카메라로 1초마다 인식 결과 출력
    python3 -m saypark_pi say "3번 칸으로 이동합니다."   # TTS 시험
"""
import argparse
import json
import logging
import os
import sys
import time

from . import config as config_mod
from . import protocol
from .command import CommandParser, make_llm
from .mqtt_link import LocalBus, LocalLink, MqttLink
from .voice import (ArecordRecorder, AsyncSpeaker, EspeakTts, PrintTts, TextInputStt, WhisperCppStt)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_parser(cfg, no_llm=False):
    llm_cfg = cfg["llm"]
    llm = None
    if llm_cfg["enabled"] and not no_llm:
        # remote_host가 있으면 원격 → 로컬 자동 전환, 없으면 로컬 Ollama만 (#128)
        llm = make_llm(llm_cfg["host"], llm_cfg["model"], llm_cfg["timeout_s"], llm_cfg["num_predict"],
                       remote_host=llm_cfg.get("remote_host"), remote_model=llm_cfg.get("remote_model"),
                       remote_timeout_s=llm_cfg.get("remote_timeout_s", 3),
                       fail_threshold=llm_cfg.get("remote_fail_threshold", 2),
                       cooldown_s=llm_cfg.get("remote_cooldown_s", 30))
        logging.getLogger("saypark").info("LLM: %s", llm.describe())
    return CommandParser(llm)


def make_detector(cfg):
    from .vision import ModelSlotDetector, SlotDetector
    v = cfg["vision"]
    if v["detector"] == "model":
        return ModelSlotDetector(v["slot_colors"], v["min_area_ratio"], v["full_area_ratio"], roi_top=v["roi_top"])
    return SlotDetector(v.get("hsv_ranges"), v["slot_colors"], v["min_area_ratio"], v["full_area_ratio"],
                        roi_top=v["roi_top"])


def cmd_parse(args, cfg):
    cmd = make_parser(cfg, args.no_llm).parse(args.text)
    out = cmd.log_dict()
    out.update({"used_llm": cmd.used_llm, "parse_ms": cmd.parse_ms, "error": cmd.error})
    print(json.dumps(out, ensure_ascii=False))
    return 0 if cmd.kind != "unknown" else 1


def cmd_detect(args, cfg):
    import cv2
    from .vision import CameraSource, draw
    detector = make_detector(cfg)
    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            print("이미지를 읽을 수 없음: {}".format(args.image))
            return 2
        obs = detector.detect(frame)
        print(obs)
        if args.save:
            cv2.imwrite(args.save, draw(frame, obs))
        return 0
    v = cfg["vision"]
    cam = CameraSource(v["source"], v["width"], v["height"], v["rotate180"]).open()
    try:
        while True:
            frame = cam.read()
            print(detector.detect(frame) if frame is not None else "프레임 없음")
            time.sleep(1.0)
    except KeyboardInterrupt:
        return 0
    finally:
        cam.close()


def cmd_say(args, cfg):
    t = cfg["tts"]
    EspeakTts(t["voice"], t["speed"], cfg["audio"]["speaker_device"]).say(args.text)
    return 0


def make_wait_release(cfg):
    """push-to-talk 버튼. GPIO 번호가 있으면 버튼을 누르는 동안, 없으면 Enter 두 번 사이를 녹음합니다."""
    pin = cfg["ptt"].get("gpio_pin")
    if pin is not None:
        from gpiozero import Button
        button = Button(int(pin))

        def wait_press():
            button.wait_for_press()

        def wait_release():
            button.wait_for_release()
        return wait_press, wait_release

    def wait_press():
        input("[Enter]를 누르고 말하세요 > ")

    def wait_release():
        input("말이 끝나면 [Enter] > ")
    return wait_press, wait_release


def cmd_run(args, cfg):
    from .app import SayParkNode
    if args.local:
        bus = LocalBus()
        link = LocalLink("pi5", bus)
        _orig = bus.send

        def show(sender, topic, payload):
            if topic not in (protocol.TOPIC_PI_HEARTBEAT, protocol.TOPIC_SLOT_STATUS):
                print("[MQTT] {} {}".format(topic, payload.decode("utf-8")))
            _orig(sender, topic, payload)
        bus.send = show
    else:
        link = MqttLink("pi5", cfg["broker"]["host"], int(cfg["broker"]["port"]))

    t = cfg["tts"]
    tts = PrintTts() if args.text or t["engine"] == "print" else EspeakTts(t["voice"], t["speed"], cfg["audio"]["speaker_device"])
    if args.text:
        stt, recorder = TextInputStt(), None
    elif args.no_voice:
        stt = recorder = None
    else:
        s = cfg["stt"]
        stt = WhisperCppStt(s["binary"], s["model"], s["language"], s["threads"])
        recorder = ArecordRecorder(cfg["audio"]["mic_device"], max_seconds=cfg["audio"]["max_record_s"])

    tables = None
    if args.web:
        from .web_bridge import FirestoreTables
        tables = FirestoreTables(cfg["web"]["key_path"], cfg["web"]["project"])

    detector = camera = None
    if cfg["vision"]["enabled"] and not args.no_vision:
        from .vision import CameraSource
        v = cfg["vision"]
        detector = make_detector(cfg)
        camera = CameraSource(v["source"], v["width"], v["height"], v["rotate180"]).open()

    node = SayParkNode(link, make_parser(cfg, args.no_llm), AsyncSpeaker(tts), detector, camera, stt, recorder)
    node.start()
    web = None
    if tables is not None:
        from .web_bridge import WebBridge
        web = WebBridge(node, tables, max_age_s=cfg["web"]["max_age_s"]).start()
    print("SayPark Pi 5 시작 (브로커 {}, Ctrl+C 종료)".format("로컬" if args.local else cfg["broker"]["host"]))
    wait_press, wait_release = make_wait_release(cfg)
    try:
        if args.no_voice and not args.text:
            while True:
                time.sleep(1.0)
        run_voice_loop(node, args.text, wait_press, wait_release)
    except KeyboardInterrupt:
        pass
    finally:
        if web is not None:
            web.stop()
        node.stop()
    return 0


def run_voice_loop(node, text_mode, wait_press, wait_release, max_rounds=None):
    """음성(또는 키보드) 명령 반복. 한 번의 입력·처리 오류로 노드가 끝나지 않고 다음 입력을 받습니다.
    Ctrl+C·입력 끝(EOF)에서만 끝납니다. max_rounds는 시험용"""
    rounds = 0
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        try:
            if text_mode:
                node.listen_once(lambda: None)
            else:
                wait_press()
                node.listen_once(wait_release)
        except (KeyboardInterrupt, EOFError):
            break
        except Exception:
            logging.getLogger("saypark").exception("명령 처리 오류 (다음 입력을 받습니다)")
    return rounds


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saypark_pi", description="SayPark Raspberry Pi 5 노드")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"), help="설정 파일 (기본 raspberrypi5/config.json)")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="command")

    p = sub.add_parser("run", help="전체 실행")
    p.add_argument("--text", action="store_true", help="마이크 대신 키보드로 문장 입력, TTS는 화면 출력")
    p.add_argument("--local", action="store_true", help="MQTT 없이 혼자 실행 (보낸 메시지 출력)")
    p.add_argument("--no-voice", action="store_true", help="마이크·키보드 입력 없이 실행 (--web과 함께)")
    p.add_argument("--web", action="store_true", help="웹 명령 받기·센서값 올리기 (Firestore)")
    p.add_argument("--no-vision", action="store_true", help="카메라 끄기")
    p.add_argument("--no-llm", action="store_true", help="LLM 끄고 규칙 해석만")
    p.add_argument("--broker", help="MQTT 브로커 주소[:포트] (Jetson Wi-Fi 주소)")

    p = sub.add_parser("parse", help="문장 해석만")
    p.add_argument("text")
    p.add_argument("--no-llm", action="store_true")

    p = sub.add_parser("detect", help="색 칸 인식만")
    p.add_argument("--image")
    p.add_argument("--save")
    p.add_argument("--camera", action="store_true")

    p = sub.add_parser("say", help="TTS 시험")
    p.add_argument("text")

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    env = dict(os.environ)
    if getattr(args, "broker", None):
        env["SAYPARK_BROKER"] = args.broker
    cfg = config_mod.load(args.config, env)
    handlers = {"run": cmd_run, "parse": cmd_parse, "detect": cmd_detect, "say": cmd_say}
    if args.command not in handlers:
        ap.print_help()
        return 1
    return handlers[args.command](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
