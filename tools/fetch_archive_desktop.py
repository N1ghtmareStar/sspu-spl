#!/usr/bin/env python3
"""Fetch first-season replays through ninklang's desktop endpoint.

The desktop endpoint is the usable route when the public endpoint's captcha is
not being solved.  All requests are single-attempt and fail-fast: no 300-loop
retry, no long sleep, and STORAGE_LOW always stops the whole batch.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from . import archive_paipu_validation as validation
    from . import fetch_archive_paipu as public
except ImportError:  # running tools/*.py directly
    import archive_paipu_validation as validation
    import fetch_archive_paipu as public

ROOT = public.ROOT
BASE = public.BASE
CACHE = public.CACHE


def create_desktop_request(share_url: str) -> dict:
    """Make exactly one desktop request; never retry or fall back to public."""
    status, headers, data = public.request_json(
        f"{BASE}/api/v1/desktop/requests", {"share_url": share_url}
    )
    if status in (200, 202):
        validation.raise_if_storage_low(data)
        return data
    validation.raise_upstream_error(status, headers, data)
    raise validation.ProtocolError("创建桌面请求失败。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--uuid", default=None)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--sleep", type=float, default=0.5)
    args = parser.parse_args(argv)

    if args.limit < 0:
        print("error: --limit 不能为负数。", file=sys.stderr)
        return validation.EXIT_ERROR
    if args.sleep < 0 or args.sleep > validation.MAX_BATCH_SLEEP_SECONDS:
        print(
            f"error: --sleep 必须在 0 到 {int(validation.MAX_BATCH_SLEEP_SECONDS)} 秒之间。",
            file=sys.stderr,
        )
        return validation.EXIT_ERROR

    try:
        games = public.load_games()
        games = validation.select_games(games, args.uuid)
        if args.limit:
            games = games[: args.limit]
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return validation.EXIT_ERROR

    cache_dir = args.cache_dir if args.cache_dir is not None else CACHE
    try:
        if args.cache_dir is not None:
            validation.reject_formal_cache_dir(args.cache_dir, CACHE)
        return validation.run_fetch_batch(
            games,
            cache_dir,
            create_desktop_request,
            public.wait_for_result,
            sleep_seconds=args.sleep,
        )
    except validation.PaipuFetchError as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return validation.EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
