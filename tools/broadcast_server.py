#!/usr/bin/env python3
"""SSPU SP.League broadcast director server.

Runs a local control surface for the static broadcast overlay:
  GET  /api/state           current overlay state
  POST /api/state           update state
  POST /api/screen          grab the primary screen (for OCR preview)
  POST /api/ocr             OCR four configured score boxes
  GET  /broadcast.html      overlay (also works as a plain static file)
  GET  /director.html       control desk

This is intentionally local-only: it binds 127.0.0.1 and authenticates API requests.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import ctypes
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import stat
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO, Callable
from urllib.parse import urlsplit

from PIL import Image, ImageGrab, ImageOps

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "data" / "broadcast-state.json"
SCREEN_FILE = ROOT / "data" / "broadcast-screen.png"
API_TOKEN = secrets.token_urlsafe(32)
API_TOKEN_HEADER = "X-Director-Token"
MAX_JSON_BODY = 64 * 1024
MAX_TEXT_LENGTH = 160
MAX_OCR_BOX_AREA = 2_000_000
PLAYER_ASSET_PATHS = frozenset(
    f"/assets/archive/players/t{team}p{player}.svg"
    for team in range(1, 9)
    for player in range(1, 5)
)
TILE_NAMES = (
    "Chun", "Haku", "Hatsu",
    *(f"Man{number}" for number in range(1, 10)), "Man5-Dora",
    "Nan", "Pei",
    *(f"Pin{number}" for number in range(1, 10)), "Pin5-Dora",
    "Shaa",
    *(f"Sou{number}" for number in range(1, 10)), "Sou5-Dora",
    "Ton",
)
STATIC_FILES = frozenset({
    "/director.html",
    "/broadcast.html",
    "/assets/css/director.css",
    "/assets/css/broadcast.css",
    "/assets/js/director.js",
    "/assets/js/broadcast.js",
    "/assets/brand/league-mark-2026-27.png",
}) | PLAYER_ASSET_PATHS | frozenset(f"/assets/tiles/{name}.svg" for name in TILE_NAMES)
LOCAL_HTML_FILES = frozenset({"/director.html", "/broadcast.html"})
API_PATHS = frozenset({"/api/state", "/api/screen", "/api/ocr"})

DEFAULT_STATE = {
    "event": "第二届 SSPU SP.League",
    "date": "2027.03.07",
    "stage": "SEMI FINAL",
    "match": "第 1 试合",
    "round": "东 1 局",
    "table": "TABLE 01",
    "time": "19:30",
    "players": [
        {"seat": "东", "team": "唐诗麻将", "name": "灰流晴", "score": 25000, "avatar": "assets/archive/players/t1p1.svg", "tenpai": False, "wait": ""},
        {"seat": "南", "team": "女仆战争", "name": "芳芳", "score": 25000, "avatar": "assets/archive/players/t3p1.svg", "tenpai": False, "wait": ""},
        {"seat": "西", "team": "蔚蓝超算", "name": "云迪娅", "score": 25000, "avatar": "assets/archive/players/t4p1.svg", "tenpai": False, "wait": ""},
        {"seat": "北", "team": "特级保护动物会", "name": "青里纱", "score": 25000, "avatar": "assets/archive/players/t6p1.svg", "tenpai": False, "wait": ""},
    ],
    # relative to the full screen captured by /api/screen
    "ocr_boxes": [
        {"x": 150, "y": 300, "w": 220, "h": 90, "rotate": 0},
        {"x": 150, "y": 500, "w": 220, "h": 90, "rotate": 270},
        {"x": 150, "y": 700, "w": 220, "h": 90, "rotate": 180},
        {"x": 150, "y": 900, "w": 220, "h": 90, "rotate": 90},
    ],
}

_state_lock = threading.Lock()
_screen_lock = threading.Lock()
_ocr_engine = None
_ocr_engine_tried = False


LEGACY_OPTIONAL_STATE_FIELDS = frozenset({
    "event", "date", "stage", "match", "round", "table", "time", "ocr_boxes",
})
LEGACY_OPTIONAL_PLAYER_FIELDS = frozenset(
    {"team", "name", "avatar", "tenpai", "wait"}
)


class StateFileError(RuntimeError):
    """The persisted state is unreadable, invalid, or could not be saved."""


class StatePersistenceError(StateFileError):
    """An atomic state or screenshot write failed."""


def _reject_json_constant(value: str):
    raise ValueError(f"JSON 常量 {value} 不受支持")


def _valid_text(value: object, max_length: int) -> bool:
    if not isinstance(value, str) or len(value) > max_length:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _validate_ocr_boxes(boxes: object, allow_missing_rotate: bool = True) -> list[dict]:
    if not isinstance(boxes, list) or len(boxes) != 4:
        raise ValueError("boxes 必须是包含四个裁切框的数组")
    validated = []
    for index, box in enumerate(boxes):
        if not isinstance(box, dict) or set(box) - {"x", "y", "w", "h", "rotate"}:
            raise ValueError(f"第 {index + 1} 个裁切框格式无效")
        if not {"x", "y", "w", "h"}.issubset(box):
            raise ValueError(f"第 {index + 1} 个裁切框缺少坐标")
        if not allow_missing_rotate and "rotate" not in box:
            raise ValueError(f"第 {index + 1} 个裁切框缺少 rotate")
        values = [box.get(key) for key in ("x", "y", "w", "h")]
        if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
            raise ValueError(f"第 {index + 1} 个裁切框坐标必须是整数")
        x, y, width, height = values
        rotate = box.get("rotate", (0, 270, 180, 90)[index])
        if (x < 0 or y < 0 or width <= 0 or height <= 0 or
                width * height > MAX_OCR_BOX_AREA or
                x + width > 32768 or y + height > 32768 or
                isinstance(rotate, bool) or not isinstance(rotate, int) or
                rotate not in (0, 90, 180, 270)):
            raise ValueError(f"第 {index + 1} 个裁切框超出允许范围")
        validated.append({"x": x, "y": y, "w": width, "h": height, "rotate": rotate})
    return validated


def _validate_state_update(data: object, require_complete: bool = True) -> dict:
    if not isinstance(data, dict):
        raise ValueError("状态必须是 JSON 对象")
    allowed = set(DEFAULT_STATE)
    if set(data) - allowed:
        raise ValueError("状态包含不支持的字段")
    required = allowed if require_complete else allowed - LEGACY_OPTIONAL_STATE_FIELDS
    missing = required - set(data)
    if missing:
        raise ValueError("状态缺少必需字段: " + ", ".join(sorted(missing)))

    validated = copy.deepcopy(DEFAULT_STATE)
    validated.update(data)
    for key in ("event", "date", "stage", "match", "round", "table", "time"):
        value = validated[key]
        if not _valid_text(value, MAX_TEXT_LENGTH):
            raise ValueError(f"{key} 必须是长度不超过 {MAX_TEXT_LENGTH} 的文本")

    players = data["players"]
    if not isinstance(players, list) or len(players) != 4:
        raise ValueError("players 必须包含四名选手")
    player_fields = {"seat", "team", "name", "score", "avatar", "tenpai", "wait"}
    required_player_fields = (
        player_fields if require_complete else player_fields - LEGACY_OPTIONAL_PLAYER_FIELDS
    )
    expected_seats = ("东", "南", "西", "北")
    checked_players = []
    for index, player in enumerate(players):
        if not isinstance(player, dict) or set(player) - player_fields:
            raise ValueError(f"第 {index + 1} 名选手的数据格式无效")
        missing_player_fields = required_player_fields - set(player)
        if missing_player_fields:
            raise ValueError(f"第 {index + 1} 名选手缺少必需字段")
        normalized_player = copy.deepcopy(DEFAULT_STATE["players"][index])
        normalized_player.update(player)
        if normalized_player["seat"] != expected_seats[index]:
            raise ValueError("选手座位顺序无效")
        for key in ("team", "name", "wait"):
            value = normalized_player[key]
            if not _valid_text(value, MAX_TEXT_LENGTH):
                raise ValueError(f"第 {index + 1} 名选手的 {key} 字段无效")
        score = normalized_player["score"]
        try:
            finite_score = (
                not isinstance(score, bool)
                and isinstance(score, (int, float))
                and math.isfinite(float(score))
            )
        except (OverflowError, TypeError, ValueError):
            finite_score = False
        if not finite_score:
            raise ValueError(f"第 {index + 1} 名选手的 score 必须是有限数值")
        if not _validate_avatar(normalized_player["avatar"]):
            raise ValueError(f"第 {index + 1} 名选手的头像必须是白名单本地头像或 HTTPS URL")
        if not isinstance(normalized_player["tenpai"], bool):
            raise ValueError(f"第 {index + 1} 名选手的 tenpai 必须是布尔值")
        checked_players.append(normalized_player)
    validated["players"] = checked_players
    validated["ocr_boxes"] = _validate_ocr_boxes(
        validated["ocr_boxes"], allow_missing_rotate=not require_complete
    )
    return validated


def _read_state_unlocked() -> dict:
    try:
        data = json.loads(
            STATE_FILE.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
    except FileNotFoundError:
        return copy.deepcopy(DEFAULT_STATE)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise StateFileError("状态文件无法读取或不是有效 JSON") from exc
    try:
        return _validate_state_update(data, require_complete=False)
    except ValueError as exc:
        raise StateFileError(f"状态文件结构无效：{exc}") from exc


def read_state() -> dict:
    with _state_lock:
        return _read_state_unlocked()


def _atomic_replace(target: Path, write_content: Callable[[BinaryIO], None]) -> None:
    temporary_path = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w+b",
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            write_content(temporary_file)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, target)
        temporary_path = None
    except (OSError, ValueError) as exc:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                raise StatePersistenceError(
                    "原子写入失败，且临时文件清理失败"
                ) from cleanup_error
        raise StatePersistenceError("原子写入失败，原文件未主动覆盖") from exc


def write_state(data: dict, reset: bool = False) -> dict:
    with _state_lock:
        if reset:
            if data != {}:
                raise ValueError("显式重置只接受空对象")
            candidate = copy.deepcopy(DEFAULT_STATE)
        else:
            _read_state_unlocked()
            candidate = _validate_state_update(data, require_complete=True)
        serialized = json.dumps(candidate, ensure_ascii=False, indent=2).encode("utf-8")
        _atomic_replace(STATE_FILE, lambda temporary_file: temporary_file.write(serialized))
        return candidate


def _validate_avatar(value: object) -> bool:
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if not value:
        return True
    local_path = value if value.startswith("/") else "/" + value
    if local_path in PLAYER_ASSET_PATHS:
        return True
    parsed = urlsplit(value)
    return (
        parsed.scheme.lower() == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and not any(ord(char) < 32 or char.isspace() for char in value)
    )


def _has_reparse_component(root: Path, target: Path) -> bool:
    current = root
    try:
        relative = target.relative_to(root)
        for part in relative.parts:
            current = current / part
            info = current.lstat()
            attributes = getattr(info, "st_file_attributes", 0)
            if stat.S_ISLNK(info.st_mode) or attributes & 0x400:
                return True
        resolved_root = root.resolve(strict=True)
        resolved_target = target.resolve(strict=True)
        return os.path.commonpath((str(resolved_root), str(resolved_target))) != str(resolved_root)
    except (OSError, ValueError):
        return True


def _director_windows():
    """Return visible top-level windows whose title looks like the director."""
    user32 = ctypes.windll.user32
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if "导播台" in title or "Director Console" in title:
            found.append((hwnd, bool(user32.IsZoomed(hwnd))))
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return found


def _restore_window(hwnd: int, was_zoomed: bool) -> None:
    try:
        ctypes.windll.user32.ShowWindow(hwnd, 3 if was_zoomed else 9)
    except Exception:
        pass


def capture_screen(minimize_director: bool = False) -> Image.Image:
    with _screen_lock:
        windows = []
        if minimize_director:
            windows = _director_windows()
            for hwnd, _zoomed in windows:
                try:
                    ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
                except Exception:
                    pass
            if windows:
                time.sleep(0.55)

        try:
            img = ImageGrab.grab(all_screens=True)
        finally:
            for hwnd, was_zoomed in windows:
                _restore_window(hwnd, was_zoomed)
                time.sleep(0.08)

        _atomic_replace(
            SCREEN_FILE,
            lambda temporary_file: img.save(temporary_file, format="PNG"),
        )
        return img


def _win_ocr(img: Image.Image) -> str:
    import winocr

    async def run():
        return await winocr.recognize_pil(img, "zh-Hans-CN")

    result = asyncio.run(run())
    return getattr(result, "text", "") or ""


def _rapid_ocr(img: Image.Image) -> str:
    global _ocr_engine, _ocr_engine_tried
    if not _ocr_engine_tried:
        _ocr_engine_tried = True
        try:
            from rapidocr import RapidOCR
            _ocr_engine = RapidOCR()
        except Exception:
            _ocr_engine = None
    if _ocr_engine is None:
        raise RuntimeError("rapidocr unavailable")
    result = _ocr_engine(img)
    # rapidocr 3.x returns an object with .txts; 1.x returns list[list].
    txts = getattr(result, "txts", None)
    if txts is not None:
        return "\n".join(str(x) for x in (txts or []))
    out = []
    for item in result or []:
        if isinstance(item, (list, tuple)) and len(item) > 1:
            out.append(str(item[1]))
    return "\n".join(out)


def ocr_text(img: Image.Image) -> str:
    # Prefer RapidOCR; fall back to Windows OCR (digits are readable with zh engine).
    try:
        return _rapid_ocr(img)
    except Exception:
        try:
            return _win_ocr(img)
        except Exception as exc:
            raise RuntimeError(f"OCR 引擎不可用: {exc}") from exc


def digits_to_score(text: str) -> int | None:
    # A score box contains one score. Joining digits keeps "25 000" / "25,000" compatible.
    if not isinstance(text, str):
        return None
    leading_text = text.lstrip()
    if leading_text and re.match(r"^[^\w\s,，]", leading_text):
        if leading_text[0] not in "+-\u2212\uff0d·":
            return None

    sign = 1
    if "·" in text:
        normalized_text = text.strip()
        if normalized_text.count("·") != 1 or re.match(r"^·\s*\d", normalized_text) is None:
            return None
        text = normalized_text[1:].lstrip()
        if re.search(r"[+\-\u2212\uff0d]", text):
            return None
        sign = -1

    digit_matches = list(re.finditer(r"\d", text))
    if not digit_matches:
        return None

    sign_matches = list(re.finditer(r"[+\-\u2212\uff0d]", text))
    if sign_matches:
        if len(sign_matches) != 1 or sign_matches[0].start() > digit_matches[0].start():
            return None
        if sign_matches[0].group() in ("-", "\u2212", "\uff0d"):
            sign = -1

    digits = "".join(re.findall(r"\d", text))
    # The first 5 digits are the score; OCR may also see a tiny label number.
    if len(digits) > 7:
        digits = digits[:7]
    value = sign * int(digits)
    if -300000 <= value <= 300000:
        return value
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "SSPU-Director"
    sys_version = ""

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def _json(self, status: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _request_path(self) -> str | None:
        try:
            path = urlsplit(self.path).path
        except ValueError:
            return None
        if (not path.startswith("/") or "%" in path or "\\" in path or
                any(ord(char) < 32 or ord(char) == 127 for char in path)):
            return None
        segments = path.split("/")[1:]
        if not segments or any(segment in ("", ".", "..") for segment in segments):
            return None
        return path

    def _host_allowed(self) -> bool:
        host, port = self.server.server_address[:2]
        expected = f"{host}:{port}"
        return self.headers.get("Host", "").lower() == expected.lower()

    def _request_origin_allowed(self) -> bool:
        host, port = self.server.server_address[:2]
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}:{port}":
            return False
        fetch_site = self.headers.get("Sec-Fetch-Site")
        return fetch_site is None or fetch_site == "same-origin"

    def _authorized(self) -> bool:
        if not self._host_allowed() or not self._request_origin_allowed():
            self._json(403, {"ok": False, "error": "forbidden"})
            return False
        candidate = self.headers.get(API_TOKEN_HEADER, "")
        if len(candidate) > 256:
            candidate = ""
        supplied_hash = hashlib.sha256(candidate.encode("utf-8")).digest()
        expected_hash = hashlib.sha256(API_TOKEN.encode("ascii")).digest()
        if not hmac.compare_digest(supplied_hash, expected_hash):
            self._json(401, {"ok": False, "error": "unauthorized"})
            return False
        return True

    def _body_json(self, max_bytes: int = MAX_JSON_BODY) -> dict:
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ValueError("Content-Type 必须是 application/json")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as exc:
            raise ValueError("Content-Length 无效") from exc
        if length < 0 or length > max_bytes:
            raise ValueError("请求体大小无效或超过限制")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError("请求体不完整")
        try:
            data = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            raise ValueError("请求体不是有效 JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def _serve_static(self, path: str, head_only: bool = False):
        if path not in STATIC_FILES:
            return self._json(404, {"ok": False, "error": "not found"})
        root = Path(ROOT).resolve(strict=True)
        target = root.joinpath(*path.lstrip("/").split("/"))
        if _has_reparse_component(root, target) or not target.is_file():
            return self._json(404, {"ok": False, "error": "not found"})
        try:
            raw = target.read_bytes()
        except OSError:
            return self._json(404, {"ok": False, "error": "not found"})
        if path in LOCAL_HTML_FILES:
            marker = (
                f'<meta name="director-local-mode" content="1">\n'
                f'<meta name="director-api-token" content="{API_TOKEN}">'
            ).encode("ascii")
            lower = raw.lower()
            insert_at = lower.find(b"</head>")
            if insert_at < 0:
                return self._json(500, {"ok": False, "error": "local page template invalid"})
            raw = raw[:insert_at] + marker + b"\n" + raw[insert_at:]
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
        }.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        if path in LOCAL_HTML_FILES:
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head_only:
            self.wfile.write(raw)

    def _method_not_allowed(self):
        self._json(405, {"ok": False, "error": "method not allowed"})

    def do_GET(self):
        path = self._request_path()
        if path is None:
            return self._json(404, {"ok": False, "error": "not found"})
        if path == "/api/state":
            if not self._authorized():
                return
            try:
                return self._json(200, read_state())
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        if path == "/api/screen":
            if not self._authorized():
                return
            try:
                img = capture_screen(minimize_director=True)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return self._json(200, {"ok": True, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "width": img.width, "height": img.height})
            except Exception:
                return self._json(500, {"ok": False, "error": "screen capture failed"})
        if path == "/api/ocr":
            if not self._authorized():
                return
            return self._method_not_allowed()
        if not self._host_allowed():
            return self._json(403, {"ok": False, "error": "forbidden"})
        return self._serve_static(path)

    def do_POST(self):
        path = self._request_path()
        if path is None:
            return self._json(404, {"ok": False, "error": "not found"})
        if path not in API_PATHS:
            return self._json(404, {"ok": False, "error": "not found"})
        if not self._authorized():
            return
        if path == "/api/state":
            try:
                data = self._body_json()
                state = write_state(data, reset=(data == {}))
                return self._json(200, {"ok": True, "state": state})
            except ValueError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        if path == "/api/screen":
            if self.headers.get("Content-Length", "0") not in ("", "0"):
                return self._json(400, {"ok": False, "error": "screen 请求不接受请求体"})
            try:
                img = capture_screen(minimize_director=True)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return self._json(200, {"ok": True, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "width": img.width, "height": img.height})
            except Exception:
                return self._json(500, {"ok": False, "error": "screen capture failed"})
        if path == "/api/ocr":
            try:
                data = self._body_json(max_bytes=16 * 1024)
                if set(data) - {"boxes", "minimize"}:
                    raise ValueError("OCR 请求包含不支持的字段")
                minimize = data.get("minimize", True)
                if not isinstance(minimize, bool):
                    raise ValueError("minimize 必须是布尔值")
                boxes = _validate_ocr_boxes(data.get("boxes", read_state().get("ocr_boxes", [])))
                img = capture_screen(minimize_director=bool(data.get("minimize", True)))
                if any(box["x"] + box["w"] > img.width or box["y"] + box["h"] > img.height for box in boxes):
                    raise ValueError("OCR 裁切框超出当前屏幕范围")
                scores, texts = [], []
                for i, b in enumerate(boxes[:4]):
                    box = (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"])
                    crop = img.crop(box)
                    rotate = b["rotate"]
                    if rotate:
                        crop = crop.rotate(rotate, expand=True, resample=Image.BICUBIC)
                    crop = ImageOps.autocontrast(crop.convert("RGB"))
                    # scale up for small HUD digits
                    crop = crop.resize((crop.width * 3, crop.height * 3), Image.LANCZOS)
                    try:
                        text = ocr_text(crop)
                        score = digits_to_score(text)
                    except Exception as exc:
                        text = f"OCR错误: {exc}"
                        score = None
                    texts.append(text.replace("\n", " ").strip())
                    scores.append(score)
                return self._json(200, {"ok": True, "scores": scores, "texts": texts, "width": img.width, "height": img.height})
            except ValueError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except Exception:
                return self._json(500, {"ok": False, "error": "OCR processing failed"})

    def do_OPTIONS(self):
        return self._method_not_allowed()

    def do_HEAD(self):
        path = self._request_path()
        if path is None or path not in STATIC_FILES or not self._host_allowed():
            return self._json(404, {"ok": False, "error": "not found"})
        return self._serve_static(path, head_only=True)

    def do_PUT(self):
        return self._method_not_allowed()

    def do_PATCH(self):
        return self._method_not_allowed()

    def do_DELETE(self):
        return self._method_not_allowed()

    def log_message(self, fmt, *args):
        # keep the console readable during a stream
        return


def main():
    host, port = "127.0.0.1", 8770
    print(f"Director: http://{host}:{port}/director.html")
    print(f"Overlay:  http://{host}:{port}/broadcast.html")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
