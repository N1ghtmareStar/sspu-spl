from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "assets" / "brand" / "league-mark-2026-27.png"
OUT = ROOT / "第二届SP.League赛事细则.docx"

NAVY = "0B1B3A"
GOLD = "B08A45"
MUTED = "666B73"
PAPER = "F7F3E8"
LINE = "D8D0BF"


def set_run_font(run, name="宋体", size=10.5, bold=None, color=None, italic=None):
    run.font.name = "Aptos"
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)


def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def borders(table, color=LINE, size=4):
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    old = tbl_pr.find(qn("w:tblBorders"))
    if old is not None:
        tbl_pr.remove(old)
    el = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(size))
        e.set(qn("w:color"), color)
        el.append(e)
    tbl_pr.append(el)


def no_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    tr_pr.append(el)


def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    tr_pr.append(el)


def cell_text(cell, text, size=9.5, bold=False, color="20242B", align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.line_spacing = 1.35
    r = p.add_run(text)
    set_run_font(r, "宋体", size, bold, color)


def table(doc, headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    borders(t)
    hdr = t.rows[0]
    repeat_header(hdr)
    for i, h in enumerate(headers):
        c = hdr.cells[i]
        c.width = Cm(widths[i])
        shade(c, NAVY)
        cell_text(c, h, 9.0, True, "FFFFFF")
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    for idx, values in enumerate(rows):
        r = t.add_row()
        no_split(r)
        for i, v in enumerate(values):
            c = r.cells[i]
            c.width = Cm(widths[i])
            if idx % 2 == 1:
                shade(c, "FBFAF6")
            cell_text(c, v, 9.3, False, "20242B")
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    return t


def body(doc, text, indent=True, space_after=5, color="20242B", size=10.5):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.55
    p.paragraph_format.space_after = Pt(space_after)
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    r = p.add_run(text)
    set_run_font(r, "宋体", size, False, color)
    return p


def bullet(doc, number, text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.78)
    p.paragraph_format.first_line_indent = Cm(-0.78)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(f"{number}　")
    set_run_font(r, "宋体", 10.5, True, GOLD)
    r2 = p.add_run(text)
    set_run_font(r2, "宋体", 10.5, False, "20242B")


def heading(doc, text, sub=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    set_run_font(r, "微软雅黑", 15.5, True, NAVY)
    p_pr = p._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "8")
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), "C9A45C")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)
    if sub:
        q = doc.add_paragraph()
        q.paragraph_format.space_after = Pt(6)
        rr = q.add_run(sub)
        set_run_font(rr, "微软雅黑", 8.5, False, "8B8F96")


def callout(doc, title, text, fill=PAPER, border=GOLD):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    c = t.rows[0].cells[0]
    c.width = Cm(16.2)
    shade(c, fill)
    tc_pr = c._tc.get_or_add_tcPr()
    tc_borders = OxmlElement("w:tcBorders")
    for edge in ("top", "bottom", "right"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "nil")
        tc_borders.append(e)
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "18")
    left.set(qn("w:color"), border)
    tc_borders.append(left)
    tc_pr.append(tc_borders)
    c.text = ""
    p = c.paragraphs[0]
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    set_run_font(r, "微软雅黑", 10.5, True, NAVY)
    p2 = c.add_paragraph()
    p2.paragraph_format.space_after = Pt(4)
    p2.paragraph_format.line_spacing = 1.45
    r2 = p2.add_run(text)
    set_run_font(r2, "宋体", 10, False, "343941")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def main():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(1.9)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.4)

    normal = doc.styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    # Icon and masthead
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(str(ICON), width=Cm(2.9))

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("SSPU 第二届 SP.League")
    set_run_font(r, "微软雅黑", 10, True, GOLD)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run("赛 事 细 则")
    set_run_font(r, "微软雅黑", 26, True, NAVY)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("有些牌，这辈子必须胡。")
    set_run_font(r, "宋体", 11, False, MUTED, italic=True)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run("—— 黄思杰《前前前世》")
    set_run_font(r, "宋体", 8.5, False, "9A9A9A")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(12)
    r = p.add_run("筹备版 v1.0　·　2026 年 12 月 5 日")
    set_run_font(r, "微软雅黑", 8.5, False, "8B8F96")

    # Thin gold rule
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(10)
    p_pr = p._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "C9A45C")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)

    callout(
        doc,
        "阅读提示",
        "本细则为第二届 SP.League 筹备版。第五、第六部分“赛程安排”“赛事奖励 / 奖项评选”暂未确定，文中以“待定”标注；其余条款如与赛务组后续公告冲突，以最新公告为准。",
    )

    heading(doc, "一、赛制", "FORMAT / EIGHT CLUBS, THREE STAGES")
    body(
        doc,
        "第二届 SP.League 为固定 32 人、8 支队伍的 M.League 规团体赛。参赛选手应为上海第二工业大学的在校生、毕业生、在校教职工，或得到主办方特许的非本校学生（外卡）。",
    )
    body(
        doc,
        "赛事分为常规赛、半决赛、总决赛三个阶段。常规赛每队 21 个比赛日、42 个半庄；常规赛积分排名前 6 的队伍晋级半决赛。半决赛 6 队单桌轮转，每队 16 个半庄，前 4 名晋级总决赛。总决赛 4 队，每队 12 个半庄，按总决赛积分决出冠军、亚军、季军、殿军。",
    )
    body(
        doc,
        "常规赛积分按 50% 带入半决赛，半决赛积分按 50% 带入总决赛；继承分保留 1 位小数。阶段内弃权、判负等特殊处理，以赛务组公告为准。",
    )
    body(doc, "Bilibili 官方账号：SSPU 麻雀部　｜　Bilibili 直播账号：幻想梦魇星　｜　赛事 ID：460732", indent=False, color=MUTED)

    heading(doc, "二、竞技规则", "RULES / MAJSOUL TOURNAMENT")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("1. 积分规则")
    set_run_font(r, "微软雅黑", 11, True, GOLD)
    body(doc, "每半庄按最终点数和顺位计算 PT：PT =（点数 − 25000）÷ 1000 + 顺位马点。顺位马点为 45 / 5 / −15 / −35。", indent=False)
    table(
        doc,
        ["顺位", "马点", "示例（最终点数 → PT）"],
        [
            ["1 位", "+45", "34,600 →（34,600 − 25,000）÷ 1000 + 45 = +54.6"],
            ["2 位", "+5", "30,000 →（30,000 − 25,000）÷ 1000 + 5 = +10.0"],
            ["3 位", "−15", "20,000 →（20,000 − 25,000）÷ 1000 − 15 = −20.0"],
            ["4 位", "−35", "14,800 →（14,800 − 25,000）÷ 1000 − 35 = −45.2"],
        ],
        [2.4, 2.2, 11.6],
    )

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("2. 行牌规则（标红部分为与雀魂段位场规则不同）")
    set_run_font(r, "微软雅黑", 11, True, GOLD)
    body(doc, "比赛在雀魂 · 比赛场进行，采用四人南。以下为比赛场房间设置；未列出的选项按雀魂比赛场默认规则执行。", indent=False)
    table(
        doc,
        ["项目", "设定"],
        [
            ["模式 / 长考", "四人南 / 5 + 20 秒"],
            ["赤宝牌 / 食断", "3 张 / 有"],
            ["初始点数 / 一位必要点数", "25,000 / 无"],
            ["击飞 / 立直棒 / 场棒", "无 / 1,000 / 300"],
            ["不听罚符", "1,000 / 1,500 / 3,000"],
            ["便捷提示 / 流局满贯", "关闭 / 无"],
            ["切上满贯 / 表宝牌 / 杠表宝牌", "有 / 有 / 有"],
            ["里宝牌 / 杠里宝牌", "有 / 有"],
            ["明杠宝牌即开", "有"],
            ["四风连打 / 四杠散了 / 四家立直", "无 / 无 / 无"],
            ["九种九牌 / 三家和了", "无 / 无"],
            ["和牌头跳 / 和牌连庄 / 听牌连庄", "有 / 有 / 有"],
            ["和了终局 / 听牌终局", "无 / 无"],
            ["一发 / 西入 / 番缚", "有 / 无 / 一番缚"],
            ["双倍役满 / 复合役满", "无 / 有"],
            ["允许食替 / 余牌 4 张以下立直", "关闭 / 开启"],
            ["连风牌 / 国士无双抢暗杠", "2 符 / 关闭"],
            ["人和 / 包牌", "关闭 / 大三元、大四喜、四杠子"],
            ["古役 / 累计役满", "关闭 / 关闭（最高三倍满）"],
            ["对局中发送表情", "开启"],
            ["开赛坐席", "随机"],
        ],
        [7.0, 9.2],
    )

    heading(doc, "三、组队规则", "AUCTION / 8 CAPTAINS, 24 PLAYERS")
    body(doc, "第二届采用暗标竞价选人。8 名队长各持 100 枚代币，在 3 轮内各选 1 名队员；每轮报价上限 50 枚，未用完的代币可留到下一轮。", indent=False)
    table(
        doc,
        ["项目", "规则"],
        [
            ["队长人数", "8 人"],
            ["队员人数", "24 人"],
            ["选人轮数", "3 轮"],
            ["每轮每队选人", "1 人"],
            ["每名队长初始代币", "100 枚"],
            ["每轮每名队长使用上限", "50 枚"],
            ["加价单位", "5 枚"],
            ["竞价方式", "暗标"],
            ["支付规则", "赢家付币，输家不扣币"],
            ["同价处理", "加赛一次暗标；仍同价则抽签"],
            ["落选处理", "按失败出价从高到低补选；同价抽签"],
            ["补选费用", "不扣币"],
            ["代币有效期", "可留到下一轮；第三轮结束作废"],
        ],
        [6.2, 10.0],
    )

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("核心流程")
    set_run_font(r, "微软雅黑", 11, True, GOLD)
    steps = [
        "8 名队长各 100 枚代币，余额公开。",
        "每轮每名队长秘密写下 1 名目标队员和报价，报价 0–50 枚，且为 5 的倍数；不得超过本轮上限和剩余代币。",
        "只有一人选择：免费签下，不扣币。",
        "多人选择同一队员：最高价者签下并扣币，输家不扣币。",
        "同价：加赛一次暗标；仍受 50 枚上限和剩余代币限制；再同价则抽签。",
        "没抢到人的队长，按本轮失败出价从高到低，从剩余队员中补选；同价抽签。补选不扣币。",
        "每轮上限重置，未用完的代币可以留到下一轮。",
        "三轮结束，每队正好选满 3 名队员，24 名队员全部选完。",
    ]
    for i, s in enumerate(steps, 1):
        bullet(doc, str(i), s)

    callout(
        doc,
        "一句话总结",
        "每人 100 枚，每轮最多 50 枚；赢家付币，输家不扣；同价抽签，落选补选。",
    )
    body(
        doc,
        "补充说明：队长不占用 24 名队员名额，每队最终为 1 名队长 + 3 名队员（共 4 人）。已被签下的队员不得再次被选择；补选只能从本轮剩余队员中选择。",
        indent=False,
        color=MUTED,
        size=9.5,
    )

    heading(doc, "四、参赛要求", "ELIGIBILITY / SSPU")
    bullet(doc, "1", "以填写表格的形式报名，以时间顺序排序进入选手池。")
    bullet(doc, "2", "报名选手仅限于上海第二工业大学桌游社竞技麻将部 QQ 群内人员；本校在校生、毕业生、教职人员拥有优先报名权。")
    bullet(doc, "3", "本比赛不对参赛选手的雀魂 / 天凤段位进行限制。")
    bullet(doc, "4", "选手须保证比赛日有足够时间完成基础对局，认真对局、对队伍负责，能与队友互相包容，不与其他选手产生矛盾；严重违反者取消选手资格与获奖资格。")

    heading(doc, "五、赛程安排", "SCHEDULE / TO BE CONFIRMED")
    callout(
        doc,
        "暂未确定",
        "第二届赛程安排尚未确定。报名、队长指名大会、常规赛与季后赛的具体日期、场地与时点，待赛务组确认后另行公布。",
        fill="F3F4F6",
        border="8B8F96",
    )
    body(
        doc,
        "已确定的赛制规模为：常规赛 21 个比赛日、每队 42 个半庄；半决赛每队 16 个半庄；决赛每队 12 个半庄。比赛日节奏拟沿用第一届，最终以正式赛程文档为准。",
        indent=False,
    )

    heading(doc, "六、赛事奖励 / 奖项评选", "AWARDS / TO BE CONFIRMED")
    callout(
        doc,
        "暂未确定",
        "第二届赛事奖励与奖项评选方案尚未确定。奖项设置、评选资格、奖励内容与评选流程，待赛务组另行公布；本节暂不设默认获奖条件。",
        fill="F3F4F6",
        border="8B8F96",
    )

    heading(doc, "七、比赛规章", "CONDUCT / MATCHDAY")
    rules = [
        ("1", "每日比赛开始前，队长 / 副队长须在 17:00 前（14:00 开赛则在 12:00 前）向赛事管理员登记确认当日出场选手，17:00 前可随时修改。常规赛阶段队伍未登记出场达到三次将发 1 个警告，随后每次未登记出场发 1 个警告；季后赛阶段每次未登记出场发 1 个警告。"),
        ("2", "每个半庄开始前，如参赛选手未到比赛场，由队长 / 副队长沟通说明；无说明且总时长超过 15 分钟，队伍自动挂摸切电脑。特殊情况可联系赛管提交换人申请，总换人次数不限。若被挂摸切的队伍正常进行了对局，立即中止对局，该对局作废，挂电脑摸切重开；被挂电脑的队伍发 1 个警告。常规赛除最后一日外，在桌上各队均达成一致时可调整比赛时间；因不可抗力需调整时，请提前至少一天与其他队长沟通。"),
        ("3", "常规赛每队 42 个半庄，每位选手至少出场 6 次且至多出场 15 次；半决赛每队 16 个半庄，每位选手至少 2 次且至多 6 次；决赛每队 12 个半庄，每位选手至少 2 次且至多 4 次。常规赛选手每缺少 1 次出场，该队伍 −25pt 并发 1 个警告；季后赛每缺少 1 次，该队伍 −50pt 并发 1 个警告。若因特殊原因无法上满，在该赛段赛程未过半时允许申请临时换人，新选手的最高段位不得高于被替换选手。"),
        ("4", "警告扣分：每赛段 2 警告 −10pt，3 警告 −15pt，4 警告以上每次 −20pt；并可能取消该队长下赛季队长资格，情节严重者永久取消比赛资格。"),
        ("5", "严禁一切不正打、代打、指挥打牌、开 AI 等不正当行为。视情节给予队伍警告、选手禁赛、取消后续比赛资格、取消比赛奖励等处罚。"),
        ("6", "比赛禁止选手实时直播对局。公共平台开播须延迟 5 分钟及以上；被发现未延时直播将发 1 个警告。欢迎群友直播观战、解说并录屏上传。"),
        ("7", "如对任意对局有疑问或异议，请优先联系赛管和主办方申诉。申诉截止日期为该半庄结束的三个工作日内；赛管将审核牌谱与证据、问询当事人后裁决。"),
        ("8", "比赛期间如出现恶意行为、违反赛事礼仪、对比赛发展构成不正行为等（包括但不限于群聊内发表不当言论、公然挑衅辱骂选手），将视情节给予警告或取消选手资格。希望群友和平、公平竞技。"),
    ]
    for n, text in rules:
        bullet(doc, n, text)

    doc.add_page_break()
    heading(doc, "八、附则", "FINAL PROVISIONS")
    body(doc, "本细则由上海第二工业大学桌游社竞技麻将部制定并解释。未尽事宜由赛事组委会补充公告；本细则与赛务组后续公告不一致的，以最新公告为准。", indent=False)
    body(doc, "本届赛事最终解释权归上海第二工业大学桌游社竞技麻将部所有。", indent=False)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(8)
    r = p.add_run("上海第二工业大学桌游社竞技麻将部")
    set_run_font(r, "宋体", 10, True, NAVY)
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r2 = p2.add_run("2026 年 12 月 5 日")
    set_run_font(r2, "宋体", 9, False, MUTED)

    # Footer
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = footer.add_run("SSPU 第二届 SP.League 赛事细则 · 筹备版 v1.0")
    set_run_font(fr, "微软雅黑", 7.5, False, "9A9EA6")

    doc.save(OUT)
    print(OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
