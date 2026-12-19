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

# The CSV export ranks same-score players by seat order, while SPL applies
# its same-score uma/tie-break rule.  In one regular-season game this changes
# the official distribution for 青里纱 / 居云 by 10 PT.  Keep the workbook's
# official totals in the archive; records.html still shows the raw replay
# rows exactly as exported by Mahjong Soul.
OFFICIAL_REGULAR_PLAYER_FIX = {
    "青里纱": {"pt": 10.0, "seconds": 1, "thirds": -1, "avgRank": 3.57},
    "居云": {"pt": -10.0},
}
OFFICIAL_REGULAR_TEAM_FIX = {"t6": 10.0, "t7": -10.0}
# Both tied players count as second for SPL placements; PT remains split above.
OFFICIAL_REGULAR_TEAM_RANK_FIX = {
    "t6": {"second": 1, "third": -1},
}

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

stage_names = {"regular": "常规赛", "semifinal": "半决赛", "final": "决赛", "extra": "表演赛"}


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

    def aggregate(stage):
        teams = {}
        players = {}

        def team_row(team, team_name):
            return teams.setdefault(team, {
                "team": team, "teamName": team_name, "games": 0, "pt": 0.0,
                "first": 0, "second": 0, "third": 0, "fourth": 0,
            })

        for game in games:
            if game["stage"] != stage or not game["official"]:
                continue
            for seat in game["seats"]:
                if not seat["team"]:
                    continue
                tr = team_row(seat["team"], seat["teamName"])
                tr["games"] += 1
                tr["pt"] += seat["pt"]
                tr[("first", "second", "third", "fourth")[seat["rank"] - 1]] += 1

                key = seat["playerId"]
                pr = players.setdefault(key, {
                    "playerId": key, "name": seat["name"], "team": seat["team"],
                    "teamName": seat["teamName"], "sub": seat["sub"],
                    "games": 0, "pt": 0.0, "raw": 0.0, "firsts": 0, "seconds": 0,
                    "thirds": 0, "fourths": 0, "rankSum": 0, "best": -10**9,
                })
                pr["games"] += 1
                pr["pt"] += seat["pt"]
                pr["raw"] += (seat["score"] - 25000) / 1000
                pr["rankSum"] += seat["rank"]
                pr["best"] = max(pr["best"], seat["score"])
                pr[("firsts", "seconds", "thirds", "fourths")[seat["rank"] - 1]] += 1

        if stage == "regular":
            for row in players.values():
                fix = OFFICIAL_REGULAR_PLAYER_FIX.get(row["name"])
                if not fix:
                    continue
                row["pt"] += fix.get("pt", 0)
                row["firsts"] += fix.get("firsts", 0)
                row["seconds"] += fix.get("seconds", 0)
                row["thirds"] += fix.get("thirds", 0)
                row["fourths"] += fix.get("fourths", 0)
                if "avgRank" in fix:
                    row["avgRank"] = fix["avgRank"]
            for team_id, delta in OFFICIAL_REGULAR_TEAM_FIX.items():
                if team_id in teams:
                    teams[team_id]["pt"] += delta
            for team_id, fix in OFFICIAL_REGULAR_TEAM_RANK_FIX.items():
                row = teams[team_id]
                row["second"] += fix["second"]
                row["third"] += fix["third"]

        team_rows = sorted(teams.values(), key=lambda r: (-round(r["pt"], 1), r["team"]))
        for i, row in enumerate(team_rows, 1):
            row["rank"] = i
            row["ptRaw"] = round(row["pt"], 4)
            row["pt"] = round(row["pt"], 1)
            row["totalRaw"] = row["ptRaw"]
            row["total"] = row["pt"]

        player_rows = []
        for row in players.values():
            row["pt"] = round(row["pt"], 1)
            row["raw"] = round(row["raw"], 1)
            row["avgRank"] = round(row["rankSum"] / row["games"], 2) if row["games"] else 0
            if stage == "regular":
                fix = OFFICIAL_REGULAR_PLAYER_FIX.get(row["name"], {})
                if "avgRank" in fix:
                    row["avgRank"] = fix["avgRank"]
            row["topRate"] = round(row["firsts"] / row["games"] * 100, 2) if row["games"] else 0
            row["rentaiRate"] = round((row["firsts"] + row["seconds"]) / row["games"] * 100, 2) if row["games"] else 0
            row["avoidRate"] = round((row["games"] - row["fourths"]) / row["games"] * 100, 2) if row["games"] else 0
            row["best"] = int(row["best"]) if row["games"] else 0
            row.pop("rankSum", None)
            player_rows.append(row)
        player_rows.sort(key=lambda r: (-r["pt"], r["games"], r["name"]))
        for i, row in enumerate(player_rows, 1):
            row["rank"] = i
        return {"teams": team_rows, "players": player_rows}

    archive_stages = {stage: aggregate(stage) for stage in ("regular", "semifinal", "final")}
    regular_raw = {r["team"]: r["totalRaw"] for r in archive_stages["regular"]["teams"]}
    for row in archive_stages["semifinal"]["teams"]:
        row["totalRaw"] = round(regular_raw.get(row["team"], 0) * 0.5 + row["ptRaw"], 4)
        row["total"] = round(row["totalRaw"], 1)
    semi_raw = {r["team"]: r["totalRaw"] for r in archive_stages["semifinal"]["teams"]}
    for row in archive_stages["final"]["teams"]:
        row["totalRaw"] = round(semi_raw.get(row["team"], 0) * 0.5 + row["ptRaw"], 4)
        row["total"] = round(row["totalRaw"], 1)
    archive_stages["semifinal"]["teams"].sort(key=lambda r: (-r["total"], r["team"]))
    archive_stages["final"]["teams"].sort(key=lambda r: (-r["total"], r["team"]))
    for stage in ("semifinal", "final"):
        for i, row in enumerate(archive_stages[stage]["teams"], 1):
            row["rank"] = i
    for stage in ("regular", "semifinal", "final"):
        rows = archive_stages[stage]["teams"]
        cut = {"regular": 6, "semifinal": 4, "final": None}[stage]
        for i, row in enumerate(rows):
            row["gap"] = None if i == 0 else round(rows[i - 1]["total"] - row["total"], 1)
            row["cutGap"] = None
            if cut is not None and len(rows) > cut:
                ref = rows[cut] if i < cut else rows[cut - 1]
                row["cutGap"] = round(row["total"] - ref["total"], 1)
    archive_payload = {
        "source": "第一届 SSPU SP.League 牌谱记录",
        "sourceFile": csv_path.name,
        "edition": "第一届",
        "season": "2025-26",
        "officialGames": sum(1 for g in games if g["official"]),
        "exhibitionGames": stages["extra"],
        "exhibitionDates": sorted({g["date"] for g in games if g["stage"] == "extra"}),
        "stageCounts": {k: stages[k] for k in ("regular", "semifinal", "final", "extra")},
        "stages": archive_stages,
    }
    stats_out = OUT.parent / "archive-stats.js"
    stats_out.write_text(
        "/* 第一届 SSPU SP.League（2025-26）完整数据。\n"
        "   由 tools/import_archive_csv.py 根据赛事牌谱 CSV 生成，勿手改。\n"
        "   表演赛（最早两个半庄）不计入正赛与排名。 */\n"
        "window.SPL_ARCHIVE_STATS = " + json.dumps(archive_payload, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {stats_out} ({stats_out.stat().st_size} bytes)")
    for stage, data in archive_stages.items():
        print(stage, "teams", [(r["team"], r["pt"], r["games"]) for r in data["teams"]])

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
