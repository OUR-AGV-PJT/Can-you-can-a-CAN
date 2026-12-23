"""LLM 호출부: 원격 LLM 서버 → Pi 5 로컬 Ollama 자동 전환 (#128)

SayPark 음성 파이프라인(command.CommandParser)이 씁니다.
MQTT 같은 외부 패키지 없이 표준 라이브러리만 씁니다(Python 3.11+).

동작
  1. 원격 서버(같은 네트워크의 GPU PC에서 돌리는 Ollama 등)를 먼저 부릅니다.
     연결 시간 제한은 짧게(기본 3초) 둡니다. 응답 목표가 말 끝에서 안내까지 5초이기 때문입니다.
  2. 연결 실패·시간 초과·HTTP 오류면 바로 로컬 Ollama로 다시 부릅니다.
  3. 원격이 연속으로 fail_threshold번 실패하면 cooldown_s 동안 원격을 건너뜁니다(회로 차단).
     그동안은 처음부터 로컬만 불러서, 끊긴 서버를 매번 3초씩 기다리지 않습니다.
     시간이 지나면 원격을 한 번 다시 시도하고, 성공하면 정상으로 돌아옵니다.
  4. 모델이 JSON이 아닌 답을 준 경우는 서버 장애가 아니므로 전환하지 않습니다(해석 쪽에서 재질문).

어느 쪽이 답했는지는 generate_ex()가 돌려주는 source("remote" 또는 "local")로 알 수 있습니다.
"""
import json
import logging
import time
from urllib.request import Request, urlopen

log = logging.getLogger("saypark.llm")

SOURCE_REMOTE = "remote"
SOURCE_LOCAL = "local"


class LlmError(Exception):
    """원격·로컬 모두 답하지 못함"""


class OllamaClient(object):
    """Ollama /api/generate 호출 한 곳 (원격이든 로컬이든 주소만 다름)

    num_predict·temperature를 None으로 두면 options에 넣지 않고 Modelfile 값을 그대로 씁니다.
    """

    def __init__(self, host="http://127.0.0.1:11434", model="agv-qwen3", timeout=15.0, num_predict=64,
                 temperature=0.1):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_predict = num_predict
        self.temperature = temperature

    def payload(self, prompt):
        body = {"model": self.model, "prompt": prompt, "stream": False, "think": False,
                "keep_alive": "60m"}      # 명령이 뜸해도 모델을 메모리에 둠 (다시 읽는 시간을 줄임)
        options = {}
        if self.temperature is not None:
            options["temperature"] = self.temperature
        if self.num_predict is not None:
            options["num_predict"] = self.num_predict
        if options:
            body["options"] = options
        return body

    def generate(self, prompt):
        data = json.dumps(self.payload(prompt)).encode("utf-8")
        req = Request(self.host + "/api/generate", data=data, headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8")).get("response", "").strip()

    def __repr__(self):
        return "OllamaClient({} {})".format(self.host, self.model)


class FallbackLlm(object):
    """원격을 먼저 부르고, 실패하면 로컬로 전환하는 LLM

    remote·local은 generate(prompt) → str 를 가진 객체입니다(보통 OllamaClient).
    둘 중 하나가 None이면 있는 쪽만 씁니다.
    """

    def __init__(self, remote=None, local=None, fail_threshold=2, cooldown_s=30.0, clock=time.monotonic):
        if remote is None and local is None:
            raise ValueError("remote·local 중 하나는 있어야 합니다")
        self.remote = remote
        self.local = local
        self.fail_threshold = max(1, int(fail_threshold))
        self.cooldown_s = float(cooldown_s)
        self.clock = clock
        self.remote_failures = 0        # 원격 연속 실패 횟수
        self.skip_until = None          # 이 시각까지 원격 건너뜀 (회로 차단)
        self.last_source = ""           # 마지막으로 답한 쪽
        self.last_fallback = False      # 마지막 호출에서 원격 실패 후 로컬로 바꿨는지
        self.last_remote_error = ""

    # ------------------------------------------------------------ 상태
    def remote_available(self, now=None):
        """원격을 지금 불러도 되는지 (회로 차단 중이면 False)"""
        if self.remote is None:
            return False
        if self.skip_until is None:
            return True
        now = self.clock() if now is None else now
        return now >= self.skip_until

    def state(self):
        if self.remote is None:
            return "local_only"
        return "remote" if self.remote_available() else "skip_remote"

    def _remote_ok(self):
        if self.remote_failures or self.skip_until is not None:
            log.info("원격 LLM 복구")
        self.remote_failures = 0
        self.skip_until = None

    def _remote_failed(self, error):
        self.remote_failures += 1
        self.last_remote_error = str(error)
        if self.remote_failures >= self.fail_threshold:
            self.skip_until = self.clock() + self.cooldown_s
            log.warning("원격 LLM %d번 연속 실패 → %.0f초 동안 로컬만 사용 (%s)",
                        self.remote_failures, self.cooldown_s, error)
        else:
            log.warning("원격 LLM 실패 → 로컬로 전환 (%s)", error)

    # ------------------------------------------------------------ 호출
    def generate_ex(self, prompt):
        """(답 문자열, "remote"|"local")을 돌려줍니다. 둘 다 실패하면 LlmError"""
        self.last_fallback = False
        remote_error = None
        if self.remote_available():
            try:
                reply = self.remote.generate(prompt)
            except Exception as error:      # 연결 거부·시간 초과·HTTP 오류·응답 형식 오류
                remote_error = error
                self._remote_failed(error)
            else:
                self._remote_ok()
                self.last_source = SOURCE_REMOTE
                return reply, SOURCE_REMOTE
        if self.local is None:
            self.last_source = ""
            raise LlmError("원격 실패, 로컬 없음: {}".format(remote_error or "원격 건너뜀"))
        self.last_fallback = remote_error is not None
        try:
            reply = self.local.generate(prompt)
        except Exception as error:
            self.last_source = ""
            if remote_error is not None:
                raise LlmError("원격 실패({}), 로컬 실패({})".format(remote_error, error))
            raise
        self.last_source = SOURCE_LOCAL
        return reply, SOURCE_LOCAL

    def generate(self, prompt):
        return self.generate_ex(prompt)[0]

    def describe(self):
        parts = []
        if self.remote is not None:
            parts.append("원격 {}".format(self.remote.host if hasattr(self.remote, "host") else self.remote))
        if self.local is not None:
            parts.append("로컬 {}".format(self.local.host if hasattr(self.local, "host") else self.local))
        return " → ".join(parts)


def make_llm(host="http://127.0.0.1:11434", model="agv-qwen3", timeout_s=15.0, num_predict=64,
             remote_host=None, remote_model=None, remote_timeout_s=3.0, fail_threshold=2, cooldown_s=30.0,
             temperature=0.1, clock=time.monotonic):
    """설정값으로 FallbackLlm을 만듭니다. remote_host가 비어 있으면 로컬만 씁니다.

    host가 비어 있으면(None·"") 로컬 없이 원격만 씁니다.
    """
    local = OllamaClient(host, model, timeout_s, num_predict, temperature) if host else None
    remote = None
    if remote_host:
        remote = OllamaClient(remote_host, remote_model or model, remote_timeout_s, num_predict, temperature)
    return FallbackLlm(remote, local, fail_threshold, cooldown_s, clock)
