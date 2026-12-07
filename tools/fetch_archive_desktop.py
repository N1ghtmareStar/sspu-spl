import argparse
import json
import time
from pathlib import Path

from fetch_archive_paipu import BASE, CACHE, load_games, request_json, wait_for_result


def create_desktop_request(share_url: str) -> dict:
    last = None
    for _ in range(300):
        status, headers, data = request_json(
            f"{BASE}/api/v1/desktop/requests", {"share_url": share_url}
        )
        if status in (200, 202):
            return data
        if status == 429:
            retry = int(headers.get("Retry-After") or 600)
            print(f"    desktop rate limited, sleeping {retry}s", flush=True)
            time.sleep(min(retry, 700))
            last = data
            continue
        if status == 409:
            print(f"    desktop protection: {str(data)[:200]}", flush=True)
            time.sleep(545)
            last = data
            continue
        raise RuntimeError(f"desktop request HTTP {status}: {data}")
    raise RuntimeError(f"desktop request repeatedly failed: {last}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    games = load_games()
    CACHE.mkdir(parents=True, exist_ok=True)
    pending = [g for g in games if not (CACHE / f"{g['id']}.json").exists()]
    if args.limit:
        pending = pending[: args.limit]
    print(f"official games: {len(games)}, pending: {len(pending)}", flush=True)
    for index, game in enumerate(pending, 1):
        uuid = game["id"]
        print(f"[{index}/{len(pending)}] {uuid}", flush=True)
        try:
            request = create_desktop_request(game["link"])
            result = wait_for_result(request)
            (CACHE / f"{uuid}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            print(f"    cached {len(json.dumps(result))} bytes", flush=True)
        except Exception as exc:
            print(f"    FAILED: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
