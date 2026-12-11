import sys
from PIL import Image, ImageDraw, ImageFont

out = sys.argv[1]
W, H = 1280, 760
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
F = lambda s, b=False: ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf" if b else "C:/Windows/Fonts/malgun.ttf", s)
BLUE, GRAY, DARK, RED, ORANGE, GREEN = "#1F3864", "#BFBFBF", "#404040", "#C62828", "#EF6C00", "#2E7D32"


def box(xy, label=None, fill="#F7F9FC", outline=GRAY, font=None, color=DARK, width=2):
    d.rounded_rectangle(xy, radius=8, fill=fill, outline=outline, width=width)
    if label:
        f = font or F(15)
        x0, y0, x1, y1 = xy
        tw, th = d.textbbox((0, 0), label, font=f)[2:]
        d.text(((x0 + x1 - tw) / 2, (y0 + y1 - th) / 2 - 2), label, fill=color, font=f)


def note(n, x, y):
    d.ellipse((x, y, x + 26, y + 26), fill=ORANGE)
    d.text((x + 8, y + 1), str(n), fill="white", font=F(15, True))


d.text((30, 18), "PJT13 AGV 원격 제어기 — GUI 기획안 (JupyterLab ipywidgets)", fill=BLUE, font=F(26, True))
d.text((30, 58), "서울 20반 장문수 · 우지민   |   수동/자동 모드 전환 · 비동기 제어 · 로그 저장 · 계기판", fill=DARK, font=F(15))
d.line((30, 88, W - 30, 88), fill=BLUE, width=3)

# 영역 1: 카메라 + 모드
box((30, 105, 400, 700), fill="#FFFFFF", outline=BLUE)
d.text((45, 115), "① 카메라 · 모드", fill=BLUE, font=F(17, True))
box((55, 150, 375, 470), fill="#E8EEF7")
d.text((150, 285), "카메라 영상 224×224", fill=DARK, font=F(16))
d.line((215, 465, 260, 330), fill=GREEN, width=4)
d.polygon([(260, 330), (247, 343), (262, 347)], fill=GREEN)
d.line((300, 400, 300, 465), fill="#F9A825", width=4)
d.text((70, 160), "초록 화살표: RoadNet 예측점", fill=GREEN, font=F(12))
d.text((70, 178), "노란 선: OpenCV 테이프 위치", fill="#B8860B", font=F(12))
d.text((55, 490), "모드", fill=DARK, font=F(15, True))
box((110, 482, 210, 520), "수동", fill=BLUE, outline=BLUE, color="white", font=F(15, True))
box((215, 482, 315, 520), "자동", fill="#FFFFFF")
box((55, 540, 375, 590), "■ 비상정지 (토글)", fill=RED, outline=RED, color="white", font=F(17, True))
d.text((55, 610), "· 모드 전환 = 추론 결과 적용 여부만 변경", fill=DARK, font=F(13))
d.text((55, 632), "· 모델은 프로그램 시작 시 미리 로드 (F1303)", fill=DARK, font=F(13))
d.text((55, 654), "· 비상정지 중에는 모든 모터 명령 차단", fill=DARK, font=F(13))

# 영역 2: 수동 제어
box((420, 105, 790, 700), fill="#FFFFFF", outline=BLUE)
d.text((435, 115), "② 수동 · 자동 제어", fill=BLUE, font=F(17, True))
cx, cy, s = 515, 160, 62
labels = [["↖", "▲", "↗"], ["◀", "■", "▶"], ["", "▼", ""]]
for r in range(3):
    for c in range(3):
        if labels[r][c]:
            fill = "#FFF3E0" if labels[r][c] == "■" else ("#E3F2FD" if labels[r][c] in "▲▼◀▶" else "#F5F5F5")
            box((cx + c * (s + 8), cy + r * (s + 8), cx + c * (s + 8) + s, cy + r * (s + 8) + s),
                labels[r][c], fill=fill, font=F(22, True))
d.text((440, 382), "버튼 1회 = '지속(s)' 동안만 이동 후 자동 정지", fill=DARK, font=F(13))
for i, (name, val) in enumerate([("속도", "0.30"), ("회전", "0.20"), ("지속(s)", "0.6")]):
    y = 420 + i * 45
    d.text((440, y), name, fill=DARK, font=F(15))
    d.line((520, y + 12, 740, y + 12), fill=GRAY, width=6)
    d.ellipse((600, y + 3, 618, y + 21), fill=BLUE)
    d.text((748, y), val, fill=DARK, font=F(13))
d.text((440, 560), "자동 방식", fill=DARK, font=F(15, True))
box((440, 588, 770, 624), "교차검증 (모델+OpenCV)  ▼", fill="#FFFFFF", font=F(14))
box((440, 640, 640, 680), "종료 · 로그 저장", fill="#E1F5FE", outline="#0288D1", font=F(14, True))

# 영역 3: 계기판 + 상태 + 이력
box((810, 105, 1250, 700), fill="#FFFFFF", outline=BLUE)
d.text((825, 115), "③ AGV 계기판 · 상태 · 명령 이력", fill=BLUE, font=F(17, True))
d.arc((880, 150, 1060, 330), 180, 360, fill=GRAY, width=14)
d.line((970, 240, 1030, 185), fill=GREEN, width=5)
d.ellipse((963, 233, 977, 247), fill=DARK)
d.text((925, 255), "+0.11 m/s", fill=DARK, font=F(18, True))
d.rounded_rectangle((870, 295, 1070, 309), radius=7, fill="#EEEEEE")
d.ellipse((1000, 292, 1020, 312), fill="#1565C0")
d.text((880, 318), "조향 +15.0° · 거리 1.24 m", fill=DARK, font=F(13))
d.text((1090, 160), "속도 = (L+R)/2", fill=DARK, font=F(12))
d.text((1090, 178), "  × max_speed", fill=DARK, font=F(12))
d.text((1090, 200), "조향 = (L-R)", fill=DARK, font=F(12))
d.text((1090, 218), "  /(|L|+|R|)", fill=DARK, font=F(12))
box((830, 350, 1230, 470), fill="#FAFAFA")
for i, line in enumerate(["모드: AUTO / hybrid (model)", "상태: FOLLOW · 자동 모드", "모터 L/R: 0.33 / 0.25",
                          "예측 x,y,확신: 0.21, 0.35, 0.91 · 테이프 x 0.18", "추론 18 ms · 20 fps"]):
    d.text((845, 358 + i * 21), line, fill=DARK, font=F(13))
d.text((830, 482), "명령 이력 (commandData, 최근 15개)", fill=DARK, font=F(14, True))
box((830, 508, 1230, 685), fill="#FAFAFA")
for i, line in enumerate([" 0 | 2026-12-11 10:02:11 |  mode_auto | hybrid | 0",
                          " 1 | 2026-12-11 10:02:25 | mode_manual | hybrid | 0",
                          " 2 | 2026-12-11 10:02:27 |       go |   30 | 1",
                          " 3 | 2026-12-11 10:02:29 |     left |   20 | 1",
                          " 4 | 2026-12-11 10:02:31 |     stop |    0 | 0"]):
    d.text((842, 518 + i * 22), line, fill=DARK, font=ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 13))

for n, (x, y) in enumerate([(372, 108), (762, 108), (1222, 108)], 1):
    note(n, x, y)

# 하단: 스레드 구조
d.text((30, 712), "스레드: camera 콜백(프레임 저장) → inference(상시 추론, 자동일 때만 모터 적용) · control 20Hz(수동 만료·워치독 0.4s·계기판) · "
                  "logger(CSV/JSON) · ui 5Hz(화면 갱신)", fill=BLUE, font=F(13))
img.save(out)
print("saved", out)
