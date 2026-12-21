import os

SAYPARK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # jetson/saypark
REPO = os.path.dirname(os.path.dirname(SAYPARK))                               # 저장소 루트


class FakeState(object):
    def __init__(self):
        self.value = (False, 0)

    def estop(self):
        return self.value


class FakeGateway(object):
    """CanGateway(PR #90)에서 브리지가 쓰는 부분만 흉내: 정지 요청이 바뀔 때만 STOP_REQUEST 기록"""

    def __init__(self):
        self.state = FakeState()
        self.stop_requested = False
        self.frames = []            # ("STOP_REQUEST", 1/0, reason)

    def request_stop(self, reason):
        if not self.stop_requested:
            self.frames.append(("STOP_REQUEST", 1, reason))
        self.stop_requested = True

    def release_stop(self):
        if self.stop_requested:
            self.frames.append(("STOP_REQUEST", 0, 0))
        self.stop_requested = False


class Clock(object):
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t
