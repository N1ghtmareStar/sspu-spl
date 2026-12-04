# -*- coding: utf-8 -*-
"""Generate placeholder league data, schedule, demo results and SVG art."""
import json, math, random, datetime, pathlib, itertools

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEAM_DIR = ROOT / "assets" / "teams"
PLAYER_DIR = ROOT / "assets" / "players"
BRAND_DIR = ROOT / "assets" / "brand"
for p in (DATA, TEAM_DIR, PLAYER_DIR, BRAND_DIR):
    p.mkdir(parents=True, exist_ok=True)

TEAMS = [
    dict(id="t1", name="唐诗麻将", short="唐诗", en="DOWN'S MAHJONG", color="#D9B05F", color2="#352006",
         fullName="「唐氏的麻将大作战」神人学弟想骗我放铳",
         motto="四条幸运的蛆", home="唐诗", motif="compass"),
    dict(id="t2", name="雨音叙事部", short="雨音", en="AMAOTO JYOJIBU", color="#5B8CFF", color2="#0A1740",
         fullName="「雨音妨害写作进度」叙事部",
         motto="沈もう心最寄り 繰り返したソリロクィー 結局も踏み切れぬ人生なのよ",
         home="雨音", motif="wave"),
    dict(id="t3", name="女仆战争", short="女仆", en="GAMBLE MAID WAR", color="#F05D8F", color2="#320817",
         fullName="「女仆装与味觉战争」调停部队",
         motto="Gamble Gamble Gamble", home="女仆", motif="petal"),
    dict(id="t4", name="蔚蓝超算", short="蔚蓝", en="CELESTE SC", color="#38BDF8", color2="#062B3A",
         fullName="「蔚蓝的解算深度」研究室",
         motto="牌桌万物，皆为参数", home="蔚蓝", motif="orbit"),
    dict(id="t5", name="陷阱老字号", short="陷阱", en="TSUNODA'S TRAP", color="#FF6B35", color2="#2B0C04",
         fullName="「专业掉陷阱30年」老字号",
         motto="这尼玛也太假了呀 又掉进猫粮的陷阱了呀", home="陷阱", motif="prism"),
    dict(id="t6", name="特级保护动物会", short="特级", en="AUSPICES GARDEN", color="#2FBF8F", color2="#062B20",
         fullName="「被日到最后一组筋是日常」特级保护动物协会（鸭子其实不是特级保护动物）",
         motto="壊れたままで 進んで行く 世界の中，それでもふたりで 息をしている",
         home="特级", motif="moon"),
    dict(id="t7", name="武装直升机家族", short="武装", en="GUNSHIP FAMILY", color="#9B6BFF", color2="#1D0C42",
         fullName="「家有五百架武装直升机」战略指挥部",
         motto="坐拥间桐樱两大战神水龙敬枫间澪以及hsj克星3445领域大神，不知道怎么输",
         home="武装", motif="spark"),
    dict(id="t8", name="三叉戟", short="三叉戟", en="RUMIPUPPY TRIDENT", color="#E5484D", color2="#36080D",
         fullName="「三叉戟但是戟把会」发光",
         motto="戟把位大作战！", home="三叉戟", motif="bolt"),
]

ROSTERS = [
    [("灰流晴", "HUI LIU QING", " captain"), ("花花", "HUA HUA", ""), ("'007", "007", ""), ("泉泉子", "QUAN QUAN ZI", "")],
    [("小黑屋", "KURO", " captain"), ("qrt", "QRT", ""), ("小枫", "XIAO FENG", ""), ("AB", "AB", "")],
    [("芳芳", "FANG FANG", " captain"), ("黑狗", "KURO INU", ""), ("伯赏无极", "BO SHANG WUJI", ""), ("乐吟", "LE YIN", "")],
    [("云迪娅", "YUN DI YA", " captain"), ("流觞", "LIU SHANG", ""), ("白石奈奈", "NANA SHIRAISHI", ""), ("鳕鱼", "COD", "")],
    [("幻想梦魇星", "NIGHTMARE", " captain"), ("三饼", "SAN BING", ""), ("Pk", "PK", ""), ("w桑", "W-SAN", "")],
    [("青里纱", "QING LI SHA", " captain"), ("搬砖鸭", "BAN ZHUAN YA", ""), ("花绪", "HUA XU", ""), ("空白", "KONG BAI", "")],
    [("居云", "JU YUN", " captain"), ("落奈", "LUO NAI", ""), ("枫间霗", "FENG JIAN LING", ""), ("奇诺", "QI NUO", "")],
    [("漪漪漪", "YI YI YI", " captain"), ("乐安", "LE AN", ""), ("忆离", "YI LI", ""), ("星冉", "XING RAN", "")],
]

# 第一届报名表中的称号 / 个人介绍与参赛宣言，按选手昵称索引。
# 没有称号的选手留空，页面不显示称号标签；没有资料的选手（乐安）不强行补写。
PROFILES = {
    "灰流晴": ("唐人街探案", "我是区"),
    "花花": ("", "我是区*2"),
    "'007": ("九莲店长007", "只会吃1，选我准备享大福"),
    "泉泉子": ("泉泉子", "你刚刚说了麻将？对吧？"),
    "小黑屋": ("病弱理事长", "有些牌，这辈子必须胡。"),
    "qrt": ("", "最近喜欢的读物（）"),
    "小枫": ("", "纯眉笔一个（"),
    "AB": ("", "有的牌，打出去才发现是宝牌"),
    "芳芳": ("女仆芳芳", "我LGB想干嘛就干嘛"),
    "黑狗": ("神的没边了", "路边条"),
    "伯赏无极": ("摄像机部长", "且慢！此人有底牌！"),
    "乐吟": ("", "唐乐吟天下第一"),
    "云迪娅": ("蓝色水母头", "别的都没用"),
    "流觞": ("", "费城啥了"),
    "白石奈奈": ("高马尾学姐", "网友们"),
    "鳕鱼": ("了边没的神", "遇事不决就断幺"),
    "幻想梦魇星": ("力量型牌手", "最近喜欢的人：111"),
    "三饼": ("老边牧牌手", "想要香吻就直说"),
    "Pk": ("时尚橙发青年", "领先不搏低危，我是PP的K"),
    "w桑": ("", "床好软好想睡觉呼呼"),
    "青里纱": ("爆灯小学妹", "还有人类吗"),
    "搬砖鸭": ("飞行棋社长", "凤桌唯一最强超绝五段"),
    "花绪": ("御姐理事长", "小花眼理事长大人花花的绪，一楼是笨蛋"),
    "空白": ("", "没有什么是役满解决不了的，如果有，那就做双倍役满"),
    "居云": ("金毛大小姐", "点炮就召唤武装直升机群进行轰炸"),
    "落奈": ("", "好想打烤好想睡觉"),
    "枫间霗": ("", "忠犬八公，我永远支持黒い犬"),
    "奇诺": ("", "胡不了牌，怕放炮？那就不按常理出牌！（随后点了个立一）"),
    "漪漪漪": ("风火轮狂人", "是谁的姐姐？是我的姐姐！是谁的姐姐？是我的姐姐！二阶堂瑠美的小狗111"),
    "忆离": ("天才少年", "AS Val突击步枪-烽火地带-6IDKV8S07QFIHDCKA2M9D"),
    "星冉": ("天胡主理人", "你daddy曾经说过，你在雀魂就是个断幺"),
}

for ti, team in enumerate(TEAMS):
    team["players"] = []
    for pi, (name, en, role) in enumerate(ROSTERS[ti]):
        title, intro = PROFILES.get(name, ("", ""))
        team["players"].append(dict(
            id=f"{team['id']}p{pi+1}", name=name, en=en, handle=f"{team['en'].split()[0].lower()}_{pi+1:02d}",
            avatar=f"assets/players/{team['id']}p{pi+1}.svg", role=role.strip(), number=f"{pi+1:02d}",
            title=title, intro=intro
        ))
    team["logo"] = f"assets/teams/{team['id']}.svg"

# ---------- SVG art ----------
def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def team_svg(team, idx):
    c, c2, en, short = team["color"], team["color2"], team["en"], team["short"]
    letter = en.split()[0][0]
    motifs = {
        "bolt": '<path d="M138 44 96 126h34l-22 70 60-94h-36l26-58z" fill="none" stroke="var(--c)" stroke-width="3"/>',
        "orbit": '<ellipse cx="120" cy="120" rx="78" ry="34" fill="none" stroke="var(--c)" stroke-width="2" transform="rotate(-28 120 120)"/><ellipse cx="120" cy="120" rx="78" ry="34" fill="none" stroke="var(--c)" stroke-width="1" opacity=".55" transform="rotate(52 120 120)"/><circle cx="183" cy="86" r="5" fill="var(--c)"/>',
        "compass": '<circle cx="120" cy="120" r="62" fill="none" stroke="var(--c)" stroke-width="2"/><path d="M120 42v156M42 120h156M64 64l112 112M176 64 64 176" stroke="var(--c)" stroke-width=".8" opacity=".55"/><path d="m120 76 16 44-16 24-16-24z" fill="var(--c)"/>',
        "wave": '<path d="M36 140c22-28 44-28 66 0s44 28 66 0 36-24 36-24M36 164c22-28 44-28 66 0s44 28 66 0 36-24 36-24" fill="none" stroke="var(--c)" stroke-width="3"/>',
        "spark": '<path d="M120 30v180M30 120h180M56 56l128 128M184 56 56 184" stroke="var(--c)" stroke-width="1" opacity=".55"/><path d="m120 54 14 52 52 14-52 14-14 52-14-52-52-14 52-14z" fill="none" stroke="var(--c)" stroke-width="3"/>',
        "moon": '<circle cx="132" cy="108" r="58" fill="none" stroke="var(--c)" stroke-width="3"/><circle cx="158" cy="88" r="58" fill="none" stroke="var(--c)" stroke-width="2" opacity=".5"/><path d="M52 196h136" stroke="var(--c)" stroke-width="1" opacity=".5"/>',
        "prism": '<path d="M120 34 206 186H34z" fill="none" stroke="var(--c)" stroke-width="2.5"/><path d="M120 86 166 170H74z" fill="none" stroke="var(--c)" stroke-width="1.2" opacity=".6"/><path d="M120 34v152M34 186l86-100 86 100" stroke="var(--c)" stroke-width="1" opacity=".45"/>',
        "petal": '<path d="M120 40c46 26 58 64 58 80 0 44-34 78-58 78s-58-34-58-78c0-16 12-54 58-80z" fill="none" stroke="var(--c)" stroke-width="2"/><path d="M120 60v136M74 120c30-10 62-10 92 0" stroke="var(--c)" stroke-width="1" opacity=".5"/>',
    }
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" role="img" aria-label="{esc(team['name'])}">
<defs>
  <radialGradient id="bg" cx="28%" cy="18%" r="95%"><stop offset="0" stop-color="{c2}"/><stop offset="1" stop-color="#07080b"/></radialGradient>
  <linearGradient id="sheen" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c}" stop-opacity=".22"/><stop offset=".6" stop-color="{c}" stop-opacity="0"/></linearGradient>
</defs>
<style>:root{{--c:{c}}}</style>
<rect width="240" height="240" fill="url(#bg)"/>
<rect width="240" height="240" fill="url(#sheen)"/>
<g opacity=".22" stroke="{c}" stroke-width=".5">
  <path d="M0 48h240M0 96h240M0 144h240M0 192h240M48 0v240M96 0v240M144 0v240M192 0v240"/>
</g>
<path d="M120 14 218 68v104l-98 54-98-54V68z" fill="none" stroke="{c}" stroke-width="1.4" opacity=".8"/>
<path d="M120 26 206 74v92l-86 48-86-48V74z" fill="none" stroke="{c}" stroke-width=".6" opacity=".35"/>
{motifs.get(team['motif'], '')}
<text x="120" y="150" text-anchor="middle" font-family="Bahnschrift, Arial Narrow, sans-serif" font-size="92" font-weight="700" fill="{c}" opacity=".92">{letter}</text>
<text x="120" y="180" text-anchor="middle" font-family="Noto Sans SC, Microsoft YaHei, sans-serif" font-size="13" letter-spacing="6" fill="#f4f0e6">{esc(short)}</text>
<text x="120" y="211" text-anchor="middle" font-family="Bahnschrift, Arial, sans-serif" font-size="7.5" letter-spacing="3.4" fill="{c}" opacity=".85">{esc(en)}</text>
</svg>'''

for i, t in enumerate(TEAMS):
    (TEAM_DIR / f"{t['id']}.svg").write_text(team_svg(t, i), encoding="utf-8")

def player_svg(team, player, idx):
    c, c2 = team["color"], team["color2"]
    ch = player["name"][0]
    en = player["en"]
    num = player["number"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 400" role="img" aria-label="{esc(player['name'])}">
<defs>
  <linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c2}"/><stop offset=".55" stop-color="#0b0d12"/><stop offset="1" stop-color="#07080b"/></linearGradient>
  <radialGradient id="glow" cx="50%" cy="32%" r="55%"><stop offset="0" stop-color="{c}" stop-opacity=".55"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>
</defs>
<rect width="320" height="400" fill="url(#g)"/>
<rect width="320" height="400" fill="url(#glow)"/>
<g stroke="{c}" opacity=".35" stroke-width="1">
  <path d="M0 80h320M0 160h320M0 240h320M0 320h320"/>
  <path d="M80 0v400M160 0v400M240 0v400"/>
</g>
<circle cx="160" cy="164" r="96" fill="none" stroke="{c}" stroke-width="1.2" opacity=".6"/>
<circle cx="160" cy="164" r="82" fill="none" stroke="{c}" stroke-width=".6" opacity=".3"/>
<text x="160" y="226" text-anchor="middle" font-family="Songti SC, SimSun, serif" font-size="156" font-weight="700" fill="{c}" opacity=".9">{ch}</text>
<text x="24" y="52" font-family="Bahnschrift, Arial, sans-serif" font-size="11" letter-spacing="4" fill="{c}">{esc(team['en'].split()[0])} / {num}</text>
<text x="24" y="372" font-family="Bahnschrift, Arial, sans-serif" font-size="20" letter-spacing="2" fill="#f4f0e6">{esc(en)}</text>
<text x="296" y="372" text-anchor="end" font-family="Noto Sans SC, Microsoft YaHei, sans-serif" font-size="12" fill="{c}">{esc(player['role'].upper() or 'PLAYER')}</text>
</svg>'''

for t in TEAMS:
    for i, p in enumerate(t["players"]):
        (PLAYER_DIR / f"{p['id']}.svg").write_text(player_svg(t, p, i), encoding="utf-8")

# league mark
(BRAND_DIR / "league-mark.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" role="img" aria-label="SSPU SP.League">
<rect width="120" height="120" fill="#08090c"/>
<path d="M60 8 108 34v52L60 112 12 86V34z" fill="none" stroke="#D9B05F" stroke-width="2"/>
<path d="M60 20 97 40v40L60 100 23 80V40z" fill="none" stroke="#D9B05F" stroke-width=".7" opacity=".5"/>
<text x="60" y="70" text-anchor="middle" font-family="Bahnschrift, Arial Narrow, sans-serif" font-size="34" font-weight="700" fill="#F4F0E6" letter-spacing="1">SP</text>
<text x="60" y="88" text-anchor="middle" font-family="Bahnschrift, Arial, sans-serif" font-size="6.5" letter-spacing="3.2" fill="#D9B05F">LEAGUE</text>
</svg>''', encoding="utf-8")

# ---------- schedule ----------
# Balanced 21-day schedule: the 7 partitions of F2^3 into two 4-sets, three
# times each. Every pair of teams meets exactly 9 times across the 42 tables.
def canonical(g):
    a = frozenset(g); b = frozenset(range(8)) - a
    return tuple(sorted([tuple(sorted(a)), tuple(sorted(b))]))

PART_TYPES = []
for mask in range(1, 8):
    group = [t for t in range(8) if bin(t & mask).count("1") % 2 == 0]
    PART_TYPES.append(canonical(group))
assert len(PART_TYPES) == 7

sel_parts = []
for p in PART_TYPES:
    sel_parts.extend([p] * 3)
assert len(sel_parts) == 21

def pair_counts(parts):
    cnt = [[0]*8 for _ in range(8)]
    for part in parts:
        for group in part:
            for a, b in itertools.combinations(group, 2):
                cnt[a][b] += 1; cnt[b][a] += 1
    return cnt

cnt = pair_counts(sel_parts)
vals = [cnt[a][b] for a in range(8) for b in range(a+1, 8)]
print("pair counts", min(vals), max(vals), "unique", sorted(set(vals)))
assert min(vals) == 9 and max(vals) == 9

# Interleave types so the same four-team group does not repeat on consecutive days.
rng = random.Random(20270107)
for _ in range(20000):
    rng.shuffle(sel_parts)
    if all(sel_parts[i] != sel_parts[i-1] for i in range(1, len(sel_parts))):
        break

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
def wd_cn(d):
    return WEEKDAYS[d.weekday()]

# 21 dates, mirroring the first season's weekly rhythm:
# opening week Thu + Sun doubleheader; full weeks Thu/Fri + Sun doubleheader;
# CNY week off; final week Thu/Fri only.
week_slots = [
    [(3, "19:30", "周四 · 夜场"), (6, "14:00", "周日 · 午场"), (6, "19:30", "周日 · 夜场")],
    [(3, "19:30", "周四 · 夜场"), (4, "19:30", "周五 · 夜场"), (6, "14:00", "周日 · 午场"), (6, "19:30", "周日 · 夜场")],
    [(3, "19:30", "周四 · 夜场"), (4, "19:30", "周五 · 夜场"), (6, "14:00", "周日 · 午场"), (6, "19:30", "周日 · 夜场")],
    [(3, "19:30", "周四 · 夜场"), (4, "19:30", "周五 · 夜场"), (6, "14:00", "周日 · 午场"), (6, "19:30", "周日 · 夜场")],
    # week of 2027-02-01 is CNY week: no matches
    [(3, "19:30", "周四 · 夜场"), (4, "19:30", "周五 · 夜场"), (6, "14:00", "周日 · 午场"), (6, "19:30", "周日 · 夜场")],
    [(3, "19:30", "周四 · 夜场"), (4, "19:30", "周五 · 夜场")],
]
dates = []
start = datetime.date(2027, 1, 4)
slot_weeks = [0, 1, 2, 3, 5, 6]
for wi, week in enumerate(slot_weeks):
    monday = start + datetime.timedelta(days=7 * week)
    for wd, time, slot in week_slots[wi]:
        d = monday + datetime.timedelta(days=wd)
        dates.append((d, time, slot))
assert len(dates) == 21, len(dates)

schedule = []
for i, ((d, time, slot), part) in enumerate(zip(dates, sel_parts), start=1):
    a, b = list(part[0]), list(part[1])
    if i % 2 == 0:
        a, b = b, a
    schedule.append(dict(
        id=f"d{i:02d}", no=i, stage="regular", label=f"第 {i:02d} 比赛日",
        date=d.isoformat(), time=time, weekday=wd_cn(d), slot=slot, halves=2,
        tables=[dict(no=1, teams=[TEAMS[x]["id"] for x in a], halves=2),
                dict(no=2, teams=[TEAMS[x]["id"] for x in b], halves=2)]
    ))

# Semifinal: 6 teams, 24 halves, 4 of 6 teams per half. Each team plays 16
# halves; the 4-of-6 rotation is the same balanced template as the first season.
SF_COMBOS = [
    [1, 3, 6, 4], [4, 6, 3, 1], [5, 6, 2, 1], [1, 2, 6, 5],
    [2, 4, 1, 3], [3, 1, 4, 2], [6, 1, 4, 5], [5, 4, 1, 6],
    [5, 2, 3, 6], [6, 3, 2, 5], [3, 2, 5, 1], [1, 5, 2, 3],
    [2, 4, 6, 3], [3, 6, 4, 2], [1, 5, 3, 6], [6, 3, 5, 1],
    [6, 5, 2, 4], [4, 2, 5, 6], [3, 1, 4, 5], [5, 4, 1, 3],
    [4, 3, 5, 2], [2, 5, 3, 4], [4, 6, 1, 2], [2, 1, 6, 4],
]
assert len(SF_COMBOS) == 24

SF_DAYS = [
    ("2027-02-25", 2, "19:30"), ("2027-02-26", 2, "19:30"), ("2027-02-28", 4, "14:00"),
    ("2027-03-04", 2, "19:30"), ("2027-03-05", 2, "19:30"), ("2027-03-07", 4, "14:00"),
    ("2027-03-11", 2, "19:30"), ("2027-03-12", 2, "19:30"), ("2027-03-14", 4, "14:00"),
]
sf_cursor = 0
for d, (date_s, count, time_s) in enumerate(SF_DAYS):
    day = datetime.date.fromisoformat(date_s)
    tables = []
    for j in range(count):
        tables.append(dict(no=j+1, teams=[], seedIdx=SF_COMBOS[sf_cursor], halves=1))
        sf_cursor += 1
    schedule.append(dict(
        id=f"sf{d+1}", no=22+d, stage="semifinal", label=f"半决赛 · DAY {d+1}",
        date=day.isoformat(), time=time_s, weekday=wd_cn(day),
        slot="半决赛 · 午场" if time_s == "14:00" else "半决赛 · 夜场",
        halves=1, tables=tables
    ))
assert sf_cursor == 24

FINAL_DAYS = [
    ("2027-03-18", 2, "19:30"), ("2027-03-19", 2, "19:30"),
    ("2027-03-25", 2, "19:30"), ("2027-03-26", 2, "19:30"),
    ("2027-03-28", 4, "14:00"),
]
for d, (date_s, count, time_s) in enumerate(FINAL_DAYS):
    day = datetime.date.fromisoformat(date_s)
    tables = []
    for j in range(count):
        tables.append(dict(no=j+1, teams=[], seedIdx=[1, 2, 3, 4], halves=1))
    schedule.append(dict(
        id=f"final{d+1}", no=31+d, stage="final", label=f"决赛 · DAY {d+1}",
        date=day.isoformat(), time=time_s, weekday=wd_cn(day),
        slot="决赛 · 午场" if time_s == "14:00" else "决赛 · 夜场",
        halves=1, tables=tables
    ))

# ---------- scoring ----------
def half_pts(scores, uma=(45, 5, -15, -35), ret=25000):
    order = sorted(range(4), key=lambda i: scores[i], reverse=True)
    out = [0.0]*4
    i = 0
    while i < 4:
        j = i
        while j < 4 and scores[order[j]] == scores[order[i]]:
            j += 1
        avg = sum(uma[i:j]) / (j-i)
        for k in range(i, j):
            idx = order[k]
            out[idx] = (scores[idx]-ret)/1000 + avg
        i = j
    return out

def gen_scores(rng):
    base = [rng.gauss(38000, 7000), rng.gauss(29000, 5500), rng.gauss(22000, 4500), rng.gauss(11000, 4500)]
    rng.shuffle(base)
    base = [max(3000, x) for x in base]
    total = sum(base)
    scores = [int(round(x*100000/total/100))*100 for x in base]
    diff = 100000 - sum(scores)
    scores[scores.index(max(scores))] += diff
    return scores

def team_standings(results, stage, teams):
    st = {t["id"]: 0.0 for t in teams}
    for r in results:
        if r["stage"] != stage: continue
        for h in r["halves"]:
            sc = [s["score"] for s in h["seats"]]
            pts = half_pts(sc)
            for s, p in zip(h["seats"], pts):
                st[s["teamId"]] += p
    return st

def player_index(day, table, half, k):
    base = (day*2 + table + half) % 4
    if half == 1 and (day + k) % 3 == 0:
        base = (base + 1) % 4
    return (base + k) % 4

demo_results = []
rng2 = random.Random(424242)
for entry in schedule:
    if entry["stage"] != "regular":
        continue
    day = entry["no"]
    for tb in entry["tables"]:
        halves = []
        for half in range(2):
            seats = []
            for k, tid in enumerate(tb["teams"]):
                p = TEAMS[int(tid[1:])-1]["players"][player_index(day, tb["no"], half, k)]
                seats.append(dict(teamId=tid, playerId=p["id"], score=0))
            scores = gen_scores(rng2)
            for s, sc in zip(seats, scores): s["score"] = sc
            halves.append(dict(seats=seats))
        demo_results.append(dict(id=f"{entry['id']}-t{tb['no']}", dayId=entry["id"], stage="regular",
                                 table=tb["no"], halves=halves))

# semifinal: top 6, one half per table, 4 of 6 teams per half
reg = team_standings(demo_results, "regular", TEAMS)
qualified = sorted([t["id"] for t in TEAMS], key=lambda x: -reg[x])[:6]
for entry in (e for e in schedule if e["stage"] == "semifinal"):
    for tb in entry["tables"]:
        ids = [qualified[i-1] for i in tb["seedIdx"]]
        tb["teams"] = ids
        seats = []
        for k, tid in enumerate(ids):
            p = TEAMS[int(tid[1:])-1]["players"][(entry["no"] + tb["no"] + k) % 4]
            seats.append(dict(teamId=tid, playerId=p["id"], score=0))
        scores = gen_scores(rng2)
        for s, sc in zip(seats, scores): s["score"] = sc
        demo_results.append(dict(id=f"{entry['id']}-t{tb['no']}", dayId=entry["id"], stage="semifinal",
                                 table=tb["no"], halves=[dict(seats=seats)]))

def stage_total(stage):
    base = {}
    if stage == "semifinal":
        for k, v in reg.items(): base[k] = round(v/2, 1)
    elif stage == "final":
        sf = team_standings(demo_results, "semifinal", TEAMS)
        for k in sf: sf[k] = round(reg[k]/2, 1) + sf[k]
        top = sorted(sf, key=lambda x: -sf[x])[:4]
        for k in top: base[k] = round(sf[k]/2, 1)
    earn = team_standings(demo_results, stage, TEAMS)
    for k in base: base[k] += earn.get(k, 0)
    return base

sf_total = stage_total("semifinal")
finalists = sorted(qualified, key=lambda x: -sf_total[x])[:4]
final_half_no = 0
for entry in (e for e in schedule if e["stage"] == "final"):
    for tb in entry["tables"]:
        tb["teams"] = finalists
        half_no = final_half_no
        final_half_no += 1
        seats = []
        for k, tid in enumerate(finalists):
            p = TEAMS[int(tid[1:])-1]["players"][(half_no + k) % 4]
            seats.append(dict(teamId=tid, playerId=p["id"], score=0))
        scores = gen_scores(rng2)
        for s, sc in zip(seats, scores): s["score"] = sc
        demo_results.append(dict(id=f"{entry['id']}-t{tb['no']}", dayId=entry["id"], stage="final",
                                 table=tb["no"], halves=[dict(seats=seats)]))

# ---------- meta ----------
meta = dict(
    name="SSPU SP.League", fullName="上海第二工业大学 麻雀联赛", shortName="SP.League",
    edition="第二届", season=2, year=2027,
    tagline="向顶点，出手。", enTagline="AIM FOR THE TOP.",
    dates="2027.01.07 — 2027.03.28", regularDates="2027.01.07 — 2027.02.19",
    venue="雀魂 · 比赛场", organizer="SSPU 麻雀部", city="上海",
    draft=True, placeholder=True,
    returnPoints=25000, uma=[45, 5, -15, -35], carryRatio=0.5,
    regularMatchDays=21, halvesPerDay=2, semifinalHalves=16, finalHalves=12,
    semifinalTeamCount=6, finalTeamCount=4, advanceFromRegular=6, advanceFromSemifinal=4,
    teamCount=8, playerCount=4, minGames=0,
    leagueId="460732", rosterSource="第二届名单筹备中",
    previousEdition="第一届", previousChampion="唐诗麻将",
    bilibiliName="SSPU麻雀部", liveName="土浦高校",
    opening="2027-01-07T19:30:00+08:00",
    finalDate="2027-03-28T14:00:00+08:00",
    links=dict(qq="", bilibili="", contact=""),
    notes="第二届队伍、选手、队长与队徽仍在筹备；当前名单为上届信息，仅作版式占位，公布后统一替换。"
)

data = dict(meta=meta, teams=TEAMS, schedule=schedule, results=demo_results, penalties=[])
# base = the real, currently empty second-season file
base = json.loads(json.dumps(data, ensure_ascii=False))
base["results"] = []
for entry in base["schedule"]:
    if entry["stage"] != "regular":
        for tb in entry["tables"]:
            tb["teams"] = []
(DATA / "league.js").write_text("/* 第二届 SSPU SP.League — 赛事数据\n   修改此文件即可更新网站；建议先备份。 */\nwindow.LEAGUE_DATA = "
                                + json.dumps(base, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")

# demo file: full season, for visual preview only
(DATA / "demo.js").write_text("/* 演示数据：仅用于预览完整赛季效果，不参与正式站。 */\nwindow.LEAGUE_DATA = "
                              + json.dumps(data, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")

print("teams", len(TEAMS), "players", sum(len(t["players"]) for t in TEAMS),
      "days", len(schedule), "demo results", len(demo_results))
print("data bytes", (DATA / "league.js").stat().st_size)
print("regular dates", dates[0][0], dates[-1][0])
