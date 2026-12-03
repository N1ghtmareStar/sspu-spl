# -*- coding: utf-8 -*-
"""Build data/archive-games.js from the first-season Mahjong Soul CSV export.

The CSV has one row per table-half.  Player cells look like
``[国际中文][51334312]黒いいぬ`` and carry both the raw score and the
already-computed PT (25,000 return / 45-5-15-35).

Run:
    python tools/import_archive_csv.py "path/to/牌谱记录.csv"
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

DEFAULT_CSV = r"C:\Users\疯狂窝瓜\Downloads\牌谱记录-赛事460732-第一届SSPU SP.League.csv"
OUT = Path(__file__).resolve().parent.parent / "data" / "archive-games.js"

# Mahjong Soul account IDs from the first-season registration sheet.
ROSTER = [
    ("t1", "唐诗麻将", "灰流晴", 25327393),
    ("t1", "唐诗麻将", "花花", 14256137),
    ("t1", "唐诗麻将", "'007", 69406744),
    ("t1", "唐诗麻将", "泉泉子", 44513674),
    ("t2", "雨音叙事部", "小黑屋", 65121046),
    ("t2", "雨音叙事部", "qrt", 63283082),
    ("t2", "雨音叙事部", "小枫", 76157194),
    ("t2", "雨音叙事部", "AB", 60806189),
    ("t3", "女仆战争", "芳芳", 30506006),  # registration sheet has a one-digit typo
    ("t3", "女仆战争", "黑狗", 51334312),
    ("t3", "女仆战争", "伯赏无极", 10113177),
    ("t3", "女仆战争", "乐吟", 11703697),
    ("t4", "蔚蓝超算", "云迪娅", 16198936),
    ("t4", "蔚蓝超算", "流觞", 77089064),
    ("t4", "蔚蓝超算", "白石奈奈", 47825576),
    ("t4", "蔚蓝超算", "鳕鱼", 74493741),
    ("t5", "陷阱老字号", "幻想梦魇星", 21833361),
    ("t5", "陷阱老字号", "三饼", 47815957),
    ("t5", "陷阱老字号", "Pk", 41463711),
    ("t5", "陷阱老字号", "w桑", 31492761),
    ("t6", "特级保护动物会", "青里纱", 76126885),
    ("t6", "特级保护动物会", "搬砖鸭", 12895376),
    ("t6", "特级保护动物会", "花绪", 14021769),
    ("t6", "特级保护动物会", "空白", 27464601),
    ("t7", "武装直升机家族", "居云", 54357279),
    ("t7", "武装直升机家族", "落奈", 13801631),
    ("t7", "武装直升机家族", "枫间霗", 27190809),
    ("t7", "武装直升机家族", "奇诺", 21952785),
    ("t8", "三叉戟", "漪漪漪", 45905052),
    ("t8", "三叉戟", "乐安", 49696045),
    ("t8", "三叉戟", "忆离", 56190986),
    ("t8", "三叉戟", "星冉", 13049746),
]
# The final used a substitute for one team.  He is not on the 32-player roster
# but his PT is included in the official final total, so keep him on t6.
GUEST = {24283033: ("t6", "特级保护动物会", "松饼咖啡")}

stage_names = {"regular": "常规赛", "semifinal": "半决赛", "final": "决赛", "extra": "额外对局"}


def stage_of(date: str) -> str:
    if "2026-01-09" <= date <= "2026-02-13":
        return "regular"
    if "2026-02-26" <= date <= "2026-03-15":
        return "semifinal"
    if "2026-03-19" <= date <= "2026-03-29":
        return "final"
    return "extra"


def main() -> int:
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(DEFAULT_CSV)
    if not csv_path.exists():
        print(f"CSV not found: {csv_path}", file=sys.stderr)
        return 1

    by_id = {pid: (team, team_name, name) for team, team_name, name, pid in ROSTER}
    rows = list(csv.DictReader(io.open(csv_path, encoding="utf-8-sig")))
    games = []
    unmatched = Counter()
    for source_index, row in enumerate(rows, 1):
        date = row["开始时间"][:10]
        stage = stage_of(date)
        seats = []
        for rank in range(1, 5):
            raw = row[f"{rank}位玩家"]
            match = re.search(r"\]\[(\d+)\](.*)$", raw)
            if not match:
                unmatched[raw] += 1
                continue
            pid = int(match.group(1))
            account = match.group(2)
            score = int(row[f"{rank}位分数"])
            pt = float(row[f"{rank}位终局点数"])
            if pid in GUEST:
                team, team_name, name = GUEST[pid]
                sub = True
            elif pid in by_id:
                team, team_name, name = by_id[pid]
                sub = False
            else:
                unmatched[raw] += 1
                team, team_name, name = "", "", account
                sub = False
            seats.append({
                "rank": rank,
                "name": name,
                "account": account,
                "playerId": pid,
                "team": team,
                "teamName": team_name,
                "score": score,
                "pt": round(pt, 1),
                "sub": sub,
            })
        game_id = row["牌谱链接"].strip()
        games.append({
            "id": game_id,
            "date": date,
            "start": row["开始时间"],
            "end": row["结束时间"],
            "stage": stage,
            "stageName": stage_names[stage],
            "official": stage != "extra",
            "seats": seats,
            "link": ("https://game.maj-soul.com/1/?paipu=" + game_id) if game_id else "",
            "sourceRow": source_index,
        })

    # Stable chronological order, then number each half inside its day.
    games.sort(key=lambda g: (g["start"], g["sourceRow"]))
    per_day = Counter()
    for game in games:
        per_day[game["date"]] += 1
        game["half"] = per_day[game["date"]]

    stages = Counter(g["stage"] for g in games)
    payload = {
        "source": "第一届 SSPU SP.League 牌谱记录",
        "sourceFile": csv_path.name,
        "edition": "第一届",
        "season": "2025-26",
        "officialGames": sum(1 for g in games if g["official"]),
        "extraGames": stages["extra"],
        "stageCounts": {k: stages[k] for k in ("regular", "semifinal", "final", "extra")},
        "games": games,
    }
    OUT.write_text(
        "/* 第一届 SSPU SP.League（2025-26）牌谱记录。\n"
        "   由 tools/import_archive_csv.py 根据赛事牌谱 CSV 生成，勿手改。 */\n"
        "window.SPL_ARCHIVE_GAMES = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
    print("stages", dict(stages), "unmatched", dict(unmatched))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
