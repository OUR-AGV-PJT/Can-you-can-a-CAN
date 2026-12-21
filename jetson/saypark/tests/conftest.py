import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SAYPARK = os.path.dirname(HERE)                                  # jetson/saypark
REPO = os.path.dirname(os.path.dirname(SAYPARK))                 # 저장소 루트
sys.path.insert(0, SAYPARK)
