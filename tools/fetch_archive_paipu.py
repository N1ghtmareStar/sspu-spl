#!/usr/bin/env python3
"""Fetch first-season Mahjong Soul replays through ninklang's public endpoint.

The public endpoint requires a small image captcha.  It is solved with OCR.space
(the shared test key) and the resulting Tenhou-6 JSON is cached under
``data/paipu-cache/``.  Existing files are reused, so the command can be re-run
safely after a partial run.

Usage:
    python tools/fetch_archive_paipu.py --limit 5
    python tools/fetch_archive_paipu.py
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "paipu-cache"
GAMES_JS = ROOT / "data" / "archive-games.js"
BASE = "https://ninklang.tech"
OCR_URL = "https://api.ocr.space/parse/image"


def load_games() -> list[dict]:
    text = GAMES_JS.read_text(encoding="utf-8-sig")
    match = re.search(r"window\.SPL_ARCHIVE_GAMES\s*=\s*(\{.*\})\s*;", text, re.S)
    if not match:
        raise SystemExit("cannot find SPL_ARCHIVE_GAMES in data/archive-games.js")
    data = json.loads(match.group(1))
    return [g for g in data["games"] if g.get("official")]


def request_json(url: str, payload: dict | None = None, headers: dict | None = None,
                 timeout: int = 30) -> tuple[int, dict, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, dict(response.headers), json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read())
        except Exception:
            body = {"error": str(exc)}
        return exc.code, dict(exc.headers), body


def get_captcha() -> tuple[str, bytes]:
    status, headers, data = request_json(f"{BASE}/api/v1/public/captcha")
    if status != 200:
        raise RuntimeError(f"captcha HTTP {status}: {data}")
    return data["captcha_id"], base64.b64decode(data["image_base64"])


_ocr = None


def solve_captcha(image_bytes: bytes) -> str:
    global _ocr
    if _ocr is None:
        import ddddocr

        _ocr = ddddocr.DdddOcr(show_ad=False)
    text = _ocr.classification(image_bytes)
    answer = "".join(ch for ch in text.upper() if ch.isalnum())
    if len(answer) != 5:
        raise ValueError(f"local OCR returned {text!r}")
    return answer


def wait_for_protection(data: dict) -> None:
    """ninklang's anti-abuse 409 tells us when the same IP may retry."""
    message = str(data.get("error", {}).get("message", ""))
    match = re.search(r"(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})", message)
    if match:
        month, day, hour, minute, second = map(int, match.groups())
        target = time.mktime((time.localtime().tm_year, month, day, hour, minute, second, 0, 0, -1))
        wait = max(5, target - time.time() + 5)
    else:
        wait = 545
    print(f"    fetch protection active, sleeping {int(wait)}s", flush=True)
    time.sleep(wait)


def create_public_request(share_url: str) -> dict:
    last_error = None
    for attempt in range(1, 8):
        captcha_id, image = get_captcha()
        try:
            answer = solve_captcha(image)
        except Exception as exc:
            last_error = exc
            time.sleep(1)
            continue
        status, headers, data = request_json(
            f"{BASE}/api/v1/public/requests",
            {"share_url": share_url, "captcha_id": captcha_id, "captcha_answer": answer},
        )
        if status in (200, 202):
            return data
        if status == 403 and data.get("error", {}).get("code") == "CAPTCHA_REJECTED":
            print(f"    captcha rejected ({answer}), retrying", flush=True)
            last_error = data
            continue
        if status == 429:
            retry = int(headers.get("Retry-After") or 10)
            print(f"    rate limited, sleeping {retry}s", flush=True)
            time.sleep(retry)
            last_error = data
            continue
        if status == 409:
            wait_for_protection(data)
            last_error = data
            continue
        raise RuntimeError(f"public request HTTP {status}: {data}")
    raise RuntimeError(f"could not create public request: {last_error}")


def wait_for_result(request: dict, timeout: int = 90) -> dict:
    request_id = request["request_id"]
    token = request["request_token"]
    headers = {"Authorization": f"Request {token}"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, _, data = request_json(f"{BASE}/api/v1/requests/{request_id}", headers=headers)
        state = data.get("status")
        if state == "ready":
            s2, _, result = request_json(
                f"{BASE}/api/v1/requests/{request_id}/result", headers=headers
            )
            if s2 == 200:
                return result
            raise RuntimeError(f"result HTTP {s2}: {result}")
        if state in ("failed", "error"):
            raise RuntimeError(f"request {state}: {data}")
        time.sleep(1.5)
    raise TimeoutError(f"request {request_id} timed out")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--sleep", type=float, default=0.5)
    args = parser.parse_args()

    games = load_games()
    CACHE.mkdir(parents=True, exist_ok=True)
    pending = [g for g in games if args.force or not (CACHE / f"{g['id']}.json").exists()]
    if args.limit:
        pending = pending[: args.limit]
    print(f"official games: {len(games)}, pending: {len(pending)}", flush=True)

    failures = []
    for index, game in enumerate(pending, 1):
        uuid = game["id"]
        print(f"[{index}/{len(pending)}] {uuid} {game.get('date', '')}", flush=True)
        try:
            request = create_public_request(game["link"])
            result = wait_for_result(request)
            (CACHE / f"{uuid}.json").write_text(
                json.dumps(result, ensure_ascii=False), encoding="utf-8"
            )
            print(f"    cached {len(json.dumps(result))} bytes", flush=True)
        except Exception as exc:  # noqa: BLE001 - keep the batch going
            print(f"    FAILED: {exc}", flush=True)
            failures.append((uuid, str(exc)))
        time.sleep(args.sleep)

    print(f"done: {len(pending) - len(failures)} ok, {len(failures)} failed", flush=True)
    for uuid, error in failures:
        print(f"  {uuid}: {error}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

