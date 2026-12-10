"""Python 3.6 + C 로캘에서 한글 입출력 오류 막기

jetbot_jupyter 컨테이너처럼 LANG이 없는 환경의 Python 3.6은 표준 출력과 open()의 기본 인코딩이 ASCII라
한글을 print하거나 로그로 남기면 UnicodeEncodeError가 납니다(3.7부터는 C 로캘에서도 UTF-8로 바뀜).
명령줄 진입점에서 utf8_stdio()를 한 번 부르고, 파일은 encoding="utf-8"을 명시합니다.
"""
import io
import sys


def utf8_stdio():
    """stdout·stderr가 UTF-8이 아니면 UTF-8로 다시 감쌈 (이미 UTF-8이면 그대로)"""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if enc != "utf8" and hasattr(stream, "buffer"):
            setattr(sys, name, io.TextIOWrapper(stream.buffer, encoding="utf-8", errors="replace",
                                                line_buffering=True))
