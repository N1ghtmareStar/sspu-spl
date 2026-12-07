from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
img = Image.new('RGB', (W, H), '#08090d')
d = ImageDraw.Draw(img)
font_path = r'C:\Windows\Fonts\msyh.ttc'
bold_path = r'C:\Windows\Fonts\msyhbd.ttc'
def f(size, bold=False): return ImageFont.truetype(bold_path if bold else font_path, size)

GOLD = '#d8b05f'; WHITE = '#f4efe5'; DIM = '#8d96a3'; NAVY = '#11162a'
# game area
d.rectangle([400, 0, 1920, 1000], fill='#0a0d14')
d.rectangle([400, 112, 1920, 967], fill='#1a2420')
d.rectangle([430, 136, 1890, 943], outline='#415a50', width=2)
d.text((880, 500), '雀魂比赛画面', font=f(48, True), fill='#d9e6df')
d.text((845, 558), 'OBS 游戏捕获 / 1520×855（16:9）', font=f(20), fill='#8aa79d')
d.text((430, 920), 'GAME CAPTURE 1520×855', font=f(12), fill='#8aa79d')

# left player column
d.rectangle([0, 0, 400, 1000], fill=NAVY)
d.rectangle([398, 0, 400, 1000], fill='#2b3450')
# event block
d.rectangle([0, 0, 400, 188], fill='#0b1020')
d.rectangle([24, 26, 72, 74], fill='#1a2238', outline=GOLD, width=2)
d.text((36, 36), 'SP', font=f(22, True), fill=GOLD)
d.text((86, 28), 'SSPU SP.LEAGUE', font=f(20, True), fill=WHITE)
d.text((86, 56), 'SEASON 02 / 2027', font=f(12), fill=DIM)
d.rectangle([24, 92, 176, 126], fill='#8f2f2f')
d.text((40, 98), 'SEMI FINAL', font=f(17, True), fill='#fff')
d.text((24, 138), '第 1 试合  ·  东 1 局', font=f(22, True), fill=WHITE)

# player rows
players = [
    ('东', '金队', '选手 1', '25,000', '#D9B05F'),
    ('南', '蓝队', '选手 2', '25,000', '#5B8CFF'),
    ('西', '粉队', '选手 3', '25,000', '#F05D8F'),
    ('北', '青队', '选手 4', '25,000', '#38BDF8'),
]
y = 188
for seat, team, name, score, color in players:
    d.rectangle([0, y, 400, y + 203], fill='#0d1322', outline='#252f48')
    d.rectangle([0, y, 6, y + 203], fill=color)
    # portrait frame
    d.rectangle([22, y + 18, 146, y + 178], fill='#1b2238', outline=color, width=2)
    d.ellipse([54, y + 44, 114, y + 104], outline=color, width=3)
    d.text((64, y + 60), name[-1], font=f(34, True), fill=color)
    d.text((26, y + 150), 'PORTRAIT', font=f(10), fill=DIM)
    # seat
    d.rectangle([164, y + 22, 200, y + 58], fill='#b33a3a')
    d.text((172, y + 30), seat, font=f(20, True), fill='#fff')
    d.text((214, y + 20), team, font=f(16), fill=DIM)
    d.text((212, y + 52), name, font=f(30, True), fill=WHITE)
    d.text((212, y + 102), score, font=f(38, True), fill=color)
    d.text((212, y + 152), 'POINTS', font=f(12), fill=DIM)
    y += 203

# bottom hashtag
d.rectangle([0, 1000, W, 1080], fill='#0b1020')
d.rectangle([0, 1000, W, 1003], fill=GOLD)
d.text((24, 1028), '#SSPU_SPLeague   #第二届SPLeague   #雀魂高校联赛', font=f(20, True), fill=WHITE)
d.text((1480, 1030), 'LIVE  /  SSPU 麻雀部', font=f(14), fill=GOLD)

# annotation
d.rectangle([1610, 900, 1880, 970], fill='#08090d', outline=GOLD)
d.text((1624, 912), '方案 B / 1920×1080', font=f(13, True), fill=GOLD)
d.text((1624, 936), '神域League 式选手列', font=f(11), fill=DIM)
img.save(r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl\broadcast-wireframe-shiniki.png')
