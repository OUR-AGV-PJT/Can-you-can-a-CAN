import os
import sys

# raspberrypi5/ 를 import 경로에 넣어 saypark_pi 패키지를 찾게 합니다.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
