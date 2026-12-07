from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
img = Image.new('RGB', (W, H), '#0a0c10')
d = ImageDraw.Draw(img)
font_path = r'C:\Windows\Fonts\msyh.ttc'
bold_path = r'C:\Windows\Fonts\msyhbd.ttc'
def f(size, bold=False): return ImageFont.truetype(bold_path if bold else font_path, size)

GOLD = '#d8b05f'; DIM = '#8a9099'; WHITE = '#f2ede2'; PANEL = '#0f141b'; LINE = '#2a3038'

# top bar
d.rectangle([0, 0, W, 78], fill='#12171e')
d.rectangle([0, 74, W, 78], fill=GOLD)
d.rectangle([36, 18, 78, 60], fill='#1a2028', outline=GOLD, width=2)
d.text((52, 26), 'SP', font=f(24, True), fill=GOLD)
d.text((96, 22), 'SSPU SP.LEAGUE', font=f(26, True), fill=WHITE)
d.text((96, 51), 'SEASON 02 / 2027', font=f(13), fill=DIM)
d.rectangle([380, 24, 452, 52], fill='#8f2f2f')
d.text((394, 29), 'LIVE', font=f(16, True), fill='#fff')
d.text((470, 25), '第二届 SSPU SP.League  ·  常规赛', font=f(22), fill=WHITE)
d.text((1270, 25), 'DAY 01 / TABLE 01 / 第 1 半庄', font=f(18), fill=GOLD)
d.text((1270, 51), '2027.01.07  19:30', font=f(15), fill=DIM)

# left panel
d.rectangle([0, 78, 320, 1028], fill=PANEL)
d.text((28, 100), 'TEAM STANDINGS', font=f(12, True), fill=GOLD)
d.text((28, 120), '四队积分', font=f(22, True), fill=WHITE)
teams = [('01', '金队', 'GOLD', '#D9B05F', '+65.4'), ('02', '蓝队', 'BLUE', '#5B8CFF', '+10.0'),
         ('03', '粉队', 'PINK', '#F05D8F', '-20.0'), ('04', '青队', 'CYAN', '#38BDF8', '-55.0')]
y = 170
for rank, name, en, color, score in teams:
    d.rectangle([18, y, 302, y + 92], fill='#0b1016', outline='#252b33')
    d.rectangle([18, y, 24, y + 92], fill=color)
    d.text((36, y + 12), rank, font=f(18, True), fill=color)
    d.rectangle([70, y + 12, 126, y + 68], fill='#121820', outline=color, width=1)
    d.text((84, y + 28), name[0], font=f(24, True), fill=color)
    d.text((140, y + 14), name, font=f(24, True), fill=WHITE)
    d.text((140, y + 47), en, font=f(12), fill=DIM)
    d.text((228, y + 16), score, font=f(24, True), fill=color if score.startswith('+') else '#ff6b6b')
    y += 102

# info
d.text((28, 596), 'MATCH INFO', font=f(12, True), fill=GOLD)
d.text((28, 616), '本场点数 / 赛季 PT', font=f(16), fill=WHITE)
d.text((28, 646), '对局中显示原始点数；局间切换 PT', font=f(12), fill=DIM)

# cams 2x2
d.text((28, 684), 'PLAYER CAMS', font=f(12, True), fill=GOLD)
cam_labels = [('选手 1', '金队'), ('选手 2', '蓝队'), ('选手 3', '粉队'), ('选手 4', '青队')]
for i, (label, team) in enumerate(cam_labels):
    cx = 18 + (i % 2) * 150
    cy = 712 + (i // 2) * 100
    d.rectangle([cx, cy, cx + 138, cy + 86], fill='#161d25', outline='#3a424d')
    d.ellipse([cx + 40, cy + 12, cx + 96, cy + 66], outline='#4b5563', width=2)
    d.text((cx + 10, cy + 68), label, font=f(12, True), fill=WHITE)
    d.text((cx + 96, cy + 68), team, font=f(10), fill=DIM)

# game viewport
d.rectangle([320, 78, 1920, 1028], fill='#0f2b24')
d.rectangle([352, 110, 1888, 996], outline='#3a5a50', width=2)
d.text((880, 500), '雀魂比赛画面', font=f(42, True), fill='#d7e5df')
d.text((830, 552), 'OBS 游戏捕获 / 1600×900', font=f(18), fill='#87a39a')
d.text((352, 88), 'GAME VIEWPORT 1600×900', font=f(12), fill='#87a39a')

# bottom ticker
d.rectangle([0, 1028, W, 1080], fill='#12171e')
d.text((28, 1043), '下一场  01/10 19:30  ·  金队 vs 蓝队', font=f(15, True), fill=WHITE)
d.text((1420, 1043), '实时积分榜  /  SSPU SP.LEAGUE', font=f(13), fill=GOLD)

# annotation
d.rectangle([1690, 940, 1888, 996], fill='#0a0c10', outline=GOLD)
d.text((1702, 950), '草案 / 1920×1080', font=f(12, True), fill=GOLD)
d.text((1702, 972), '安全边距 48px', font=f(10), fill=DIM)
img.save(r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl\broadcast-wireframe.png')
