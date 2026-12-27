#!/usr/bin/env python3
"""Fetch first-season Mahjong Soul replays through ninklang's public endpoint.

This legacy route requires a captcha.  Automatic captcha generation/solving and
unbounded retries have been disabled.  A caller may supply an explicit,
human-provided captcha id/answer for one request; otherwise the public route
does not submit anything and fails with a clear error.  The desktop route is
provided by ``fetch_archive_desktop.py``.

Usage:
    python tools/fetch_archive_paipu.py --uuid <official-uuid> --cache-dir <dir>

All batch/cache validation lives in ``archive_paipu_validation``.
"""
from __future__ import annotations

import argparse
import base64
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from . import archive_paipu_validation as validation
except ImportError:  # running tools/*.py directly
    import archive_paipu_validation as validation

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "paipu-cache"
GAMES_JS = ROOT / "data" / "archive-games.js"
BASE = "https://ninklang.tech"


def load_games(path: Path | None = None) -> list[dict]:
    """Load the official archive games using the shared strict validator."""
    return validation.load_official_games(GAMES_JS if path is None else path)


def request_json(
    url: str,
    payload: dict | None = None,
    headers: dict | None = None,
    timeout: int = 30,
) -> tuple[int, dict, dict]:
    """Make one HTTP request and classify transport/protocol errors.

    HTTP error statuses are returned for the caller to classify; non-HTTP
    transport errors and malformed JSON are raised immediately.  No retry is
    performed here.
    """
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            status = response.status
            response_headers = dict(response.headers)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        response_headers = dict(exc.headers)
        try:
            raw = exc.read()
        except Exception:
            raw = b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = {
                "error": {
                    "code": f"HTTP_{status}",
                    "message": "上游返回了非 JSON 错误响应",
                }
            }
        if not isinstance(body, dict):
            body = {
                "error": {
                    "code": f"HTTP_{status}",
                    "message": "上游返回的错误响应不是对象",
                }
            }
        return status, response_headers, body
    except urllib.error.URLError as exc:
        raise validation.classify_network_error(exc.reason) from exc
    except TimeoutError as exc:
        raise validation.classify_network_error(exc) from exc
    except ssl.SSLError as exc:
        raise validation.classify_network_error(exc) from exc
    except OSError as exc:
        raise validation.classify_network_error(exc) from exc

    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise validation.ProtocolError("上游响应不是有效的 UTF-8 JSON。") from exc
    if not isinstance(body, dict):
        raise validation.ProtocolError("上游响应顶层不是 JSON 对象。")
    return status, response_headers, body


def get_captcha() -> tuple[str, bytes]:
    """Legacy helper retained for an explicit future human workflow.

    This function is intentionally never called automatically.  A caller that
    chooses to implement a human captcha UI can call it, display the image, and
    pass the manually typed id/answer to ``create_public_request``.
    """
    status, headers, data = request_json(f"{BASE}/api/v1/public/captcha")
    if status != 200:
        validation.raise_upstream_error(status, headers, data)
        raise validation.ProtocolError("获取验证码失败。")
    try:
        return data["captcha_id"], base64.b64decode(data["image_base64"])
    except (KeyError, TypeError, ValueError) as exc:
        raise validation.ProtocolError("验证码响应结构不完整。") from exc


_ocr = None


def solve_captcha(image_bytes: bytes) -> str:
    """Legacy helper retained but deliberately not called by any fetch path."""
    global _ocr
    if _ocr is None:
        import ddddocr

        _ocr = ddddocr.DdddOcr(show_ad=False)
    text = _ocr.classification(image_bytes)
    answer = "".join(ch for ch in text.upper() if ch.isalnum())
    if len(answer) != 5:
        raise ValueError(f"local OCR returned {text!r}")
    return answer


def create_public_request(
    share_url: str,
    *,
    captcha_id: str | None = None,
    captcha_answer: str | None = None,
) -> dict:
    """Create one public request only with an explicit human captcha answer."""
    if not captcha_id or not captcha_answer:
        raise validation.CaptchaRequiredError(
            "公开端点需要人工验证码；当前不会自动获取、求解或提交验证码。"
            "当前命令行也不会显示验证码图片，不能直接在此完成人工验证码流程；"
            "请使用桌面端点，或在明确允许的人工流程中获取验证码图片后提供 captcha id/answer。"
        )
    status, headers, data = request_json(
        f"{BASE}/api/v1/public/requests",
        {
            "share_url": share_url,
            "captcha_id": captcha_id,
            "captcha_answer": captcha_answer.strip(),
        },
    )
    if status in (200, 202):
        validation.raise_if_storage_low(data)
        return data
    validation.raise_upstream_error(status, headers, data)
    raise validation.ProtocolError("创建公开请求失败。")


def wait_for_result(
    request: dict,
    timeout: float = 90,
    *,
    sleep=time.sleep,
    monotonic=time.monotonic,
) -> dict:
    """Poll one request until ready or a bounded timeout; never retry errors."""
    if not isinstance(request, dict):
        raise validation.ProtocolError("创建请求没有返回 JSON 对象。")
    request_id = request.get("request_id")
    token = request.get("request_token")
    if not request_id or not token:
        raise validation.ProtocolError("创建请求响应缺少 request_id 或 request_token。")
    headers = {"Authorization": f"Request {token}"}
    deadline = monotonic() + max(timeout, 0)
    while monotonic() < deadline:
        status, _headers, data = request_json(
            f"{BASE}/api/v1/requests/{request_id}", headers=headers
        )
        if status != 200:
            validation.raise_upstream_error(status, _headers, data)
        validation.raise_if_storage_low(data)
        state = data.get("status")
        if state == "ready":
            s2, _h2, result = request_json(
                f"{BASE}/api/v1/requests/{request_id}/result", headers=headers
            )
            if s2 == 200:
                validation.raise_if_storage_low(result)
                return result
            validation.raise_upstream_error(s2, _h2, result)
        if state in ("failed", "error"):
            raise validation.ProtocolError(
                f"上游牌谱请求状态为 {state}：{validation.error_summary(data)}"
            )
        sleep(1.5)
    raise validation.RequestTimeoutError(
        f"上游牌谱请求在 {int(timeout)} 秒内未完成；未继续轮询。"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--uuid", default=None)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--sleep", type=float, default=0.5)
    parser.add_argument("--captcha-id", default=None)
    parser.add_argument("--captcha-answer", default=None)
    args = parser.parse_args(argv)

    if args.limit < 0:
        print("error: --limit 不能为负数。", file=sys.stderr)
        return validation.EXIT_ERROR
    if (args.captcha_id is None) != (args.captcha_answer is None):
        print("error: --captcha-id 和 --captcha-answer 必须同时提供。", file=sys.stderr)
        return validation.EXIT_ERROR
    if args.captcha_id and not args.uuid and args.limit != 1:
        print(
            "error: 手动验证码只能用于单场（--uuid 或 --limit 1），不能批量复用。",
            file=sys.stderr,
        )
        return validation.EXIT_ERROR

    try:
        games = load_games()
        games = validation.select_games(games, args.uuid)
        if args.limit:
            games = games[: args.limit]
    except Exception as exc:  # archive/selection/config errors
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return validation.EXIT_ERROR

    cache_dir = args.cache_dir if args.cache_dir is not None else CACHE

    def create_request(link: str) -> dict:
        return create_public_request(
            link,
            captcha_id=args.captcha_id,
            captcha_answer=args.captcha_answer,
        )

    try:
        if args.cache_dir is not None:
            validation.reject_formal_cache_dir(args.cache_dir, CACHE)
        return validation.run_fetch_batch(
            games,
            cache_dir,
            create_request,
            wait_for_result,
            sleep_seconds=args.sleep,
        )
    except validation.PaipuFetchError as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return validation.EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
