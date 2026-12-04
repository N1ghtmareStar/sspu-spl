from __future__ import annotations
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "paipu-cache"
META = Path(os.environ.get("TEMP", ".")) / "archive-games.json"


def main():
    meta = json.loads(META.read_text(encoding="utf-8"))
    games = {g["id"]: g for g in meta["games"]}
    players = {}
    total_games = 0
    missing = []
    for path in sorted(CACHE.glob("*.json")):
        uuid = path.stem
        game = games.get(uuid)
        if not game:
            missing.append(f"{uuid}: not in archive metadata")
            continue
        if not game.get("official"):
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        names = record.get("name") or []
        by_account = {s["account"]: s for s in game["seats"]}
        seats = []
        for i, account in enumerate(names):
            seat = by_account.get(account)
            if not seat:
                missing.append(f"{uuid}: account {account!r} not found")
            seats.append(seat)
        if len(seats) != 4 or any(s is None for s in seats):
            continue
        total_games += 1
        for seat in seats:
            p = players.setdefault(seat["playerId"], {
                "playerId": seat["playerId"],
                "name": seat["name"],
                "team": seat["team"],
                "teamName": seat["teamName"],
                "hands": 0, "wins": 0, "dealins": 0, "riichi": 0, "calls": 0,
                "games": set(),
            })
            p["games"].add(uuid)
        for round_data in record.get("log") or []:
            if len(round_data) < 17:
                continue
            result = round_data[16]
            winner = result[2][0] if result[0] == "和了" and len(result[2]) > 1 else None
            from_seat = result[2][1] if result[0] == "和了" and len(result[2]) > 1 else None
            for i, seat in enumerate(seats):
                p = players[seat["playerId"]]
                p["hands"] += 1
                if winner == i:
                    p["wins"] += 1
                if winner is not None and from_seat is not None and from_seat != winner and from_seat == i:
                    p["dealins"] += 1
                # calls/riichi can be recorded in either the discard or meld arrays
                marks = []
                for base in (8, 12):
                    arr = round_data[base + i]
                    marks.extend(x for x in arr if isinstance(x, str))
                if any(x.startswith("r") for x in marks):
                    p["riichi"] += 1
                if any(x[:1] in ("c", "p", "k") for x in marks):
                    p["calls"] += 1
    rows = []
    for p in players.values():
        hands = p["hands"]
        p["games"] = len(p["games"])
        for key in ("wins", "dealins", "riichi", "calls"):
            p[key + "Rate"] = round(p[key] * 100 / hands, 1) if hands else None
        rows.append(p)
    rows.sort(key=lambda r: (-(r["raw"] if "raw" in r else 0), r["name"]))
    print(f"official cached games: {total_games}, players: {len(rows)}")
    if missing:
        print("missing:", *missing[:20], sep="\n  ")
    for p in sorted(rows, key=lambda x: (-x["hands"], x["name"]))[:12]:
        print(p["name"], p["teamName"], "hands", p["hands"], "win%", p["winsRate"], "deal%", p["dealinsRate"], "riichi%", p["riichiRate"], "call%", p["callsRate"])
    out = {
        "source": "第一届 SSPU SP.League 牌谱记录",
        "officialGames": total_games,
        "players": rows,
    }
    (ROOT / "data" / "archive-advanced-stats.js").write_text(
        "/* 第一届 SSPU SP.League 和牌率/放铳率/立直率/副露率（由牌谱解析生成）。 */\n"
        "window.SPL_ARCHIVE_ADVANCED = " + json.dumps(out, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
    )
    print("wrote data/archive-advanced-stats.js")


if __name__ == "__main__":
    main()
