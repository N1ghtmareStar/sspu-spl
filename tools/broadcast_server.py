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
API_PATHS = frozenset({
    "/api/state", "/api/screen", "/api/ocr", "/api/capture",
})
CAPTURE_MODES = frozenset({"desktop", "window"})
DEFAULT_CAPTURE = {
    "mode": "desktop",
    "window": None,
    "roi": None,
}
WINDOW_IDENTITY_FIELDS = frozenset({
    "title", "pid", "process_name", "process_path", "window_class", "process_created",
})
ROI_FIELDS = frozenset({"width", "height"})

DEFAULT_STATE = {
    "event": "第二届 SSPU SP.League",
    "capture": copy.deepcopy(DEFAULT_CAPTURE),
    "date": "2027.03.07",
    "stage": "SEMI FINAL",
    "match": "第 1 试合",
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

_state_lock = threading.RLock()
_screen_lock = threading.Lock()
_capture_service_lock = threading.RLock()
_capture_config_lock = threading.RLock()
_capture_service = None
_capture_service_path = None
_window_capture_module = None
_ocr_engine = None
_ocr_engine_tried = False


LEGACY_OPTIONAL_STATE_FIELDS = frozenset({
    "event", "date", "stage", "match", "table", "time", "ocr_boxes", "capture",
})
# Fields written by older round-display builds. Accept and discard them so an
# existing state file can still start without resetting any other match state.
LEGACY_ABSORBED_STATE_FIELDS = frozenset({
    "round", "round_locked", "round_epoch",
    "round_auto", "round_auto_apply", "round_roi", "round_honba_roi",
})
LEGACY_OPTIONAL_PLAYER_FIELDS = frozenset(
    {"team", "name", "avatar", "tenpai", "wait"}
)


class StateFileError(RuntimeError):
    """The persisted state is unreadable, invalid, or could not be saved."""


class StatePersistenceError(StateFileError):
    """An atomic state or screenshot write failed."""


class CaptureServiceError(RuntimeError):
    """A capture source failed; callers must not silently fall back to desktop."""

    def __init__(self, message: str, code: str = "capture_failed", http_status: int = 503):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


class OcrPaused(CaptureServiceError):
    """Window capture is intentionally paused; OCR must preserve existing scores."""

    def __init__(self, message: str, code: str):
        super().__init__(message, code=code, http_status=200)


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


def _validate_roi(value: object) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != ROI_FIELDS:
        raise ValueError("capture.roi 必须是 null 或只包含 width、height 的对象")
    width, height = value["width"], value["height"]
    for candidate in (width, height):
        if isinstance(candidate, bool) or not isinstance(candidate, int):
            raise ValueError("capture.roi 的 width、height 必须是整数")
    if width <= 0 or height <= 0 or width > 32768 or height > 32768:
        raise ValueError("capture.roi 尺寸超出允许范围")
    return {"width": width, "height": height}


def _validate_window_identity(value: object) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != WINDOW_IDENTITY_FIELDS:
        raise ValueError("capture.window 必须是窗口身份对象（不包含 HWND）")
    title = value["title"]
    process_name = value["process_name"]
    process_path = value["process_path"]
    window_class = value["window_class"]
    if not _valid_text(title, MAX_TEXT_LENGTH):
        raise ValueError("capture.window.title 无效")
    if not _valid_text(process_name, 1024) or not _valid_text(process_path, 4096):
        raise ValueError("capture.window 的进程信息无效")
    if not _valid_text(window_class, 256):
        raise ValueError("capture.window.window_class 无效")
    if not title.strip() or not process_name.strip() or not process_path.strip() or not window_class.strip():
        raise ValueError("capture.window 的关键身份字段不能为空")
    pid = value["pid"]
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise ValueError("capture.window.pid 必须是正整数")
    process_created = value["process_created"]
    if process_created is None or (
        isinstance(process_created, bool)
        or not isinstance(process_created, int)
        or process_created <= 0
    ):
        raise ValueError("capture.window.process_created 必须是正整数")
    return {
        "title": title,
        "pid": pid,
        "process_name": process_name,
        "process_path": process_path,
        "window_class": window_class,
        "process_created": process_created,
    }


def _validate_capture_config(value: object) -> dict:
    if value is None:
        raise ValueError("capture 不能为 null")
    if not isinstance(value, dict):
        raise ValueError("capture 必须是对象")
    if set(value) - set(DEFAULT_CAPTURE):
        raise ValueError("capture 包含不支持的字段")
    if "mode" not in value:
        raise ValueError("capture.mode 缺失")
    mode = value["mode"]
    if mode not in CAPTURE_MODES:
        raise ValueError("capture.mode 只能是 desktop 或 window")
    window = _validate_window_identity(value.get("window"))
    roi = _validate_roi(value.get("roi"))
    if mode == "window" and window is None:
        raise ValueError("window 模式必须提供窗口身份")
    if mode == "desktop" and (window is not None or roi is not None):
        raise ValueError("desktop 模式不能携带窗口身份或 ROI 校准")
    return {"mode": mode, "window": window, "roi": roi}


def _validate_state_update(data: object, require_complete: bool = True) -> dict:
    if not isinstance(data, dict):
        raise ValueError("状态必须是 JSON 对象")
    allowed = set(DEFAULT_STATE)
    if set(data) - allowed - LEGACY_ABSORBED_STATE_FIELDS:
        raise ValueError("状态包含不支持的字段")
    required = allowed if require_complete else allowed - LEGACY_OPTIONAL_STATE_FIELDS
    missing = required - set(data)
    if missing:
        raise ValueError("状态缺少必需字段: " + ", ".join(sorted(missing)))

    validated = copy.deepcopy(DEFAULT_STATE)
    validated.update({key: value for key, value in data.items() if key in allowed})
    for key in ("event", "date", "stage", "match", "table", "time"):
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
    # Missing `capture` is a legacy state; explicit `capture: null` is invalid.
    if "capture" in data:
        validated["capture"] = _validate_capture_config(data["capture"])
    else:
        validated["capture"] = copy.deepcopy(DEFAULT_CAPTURE)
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
            existing = _read_state_unlocked()
            payload = dict(data)
            if "capture" not in payload:
                payload["capture"] = existing["capture"]
            candidate = _validate_state_update(payload, require_complete=True)
        serialized = json.dumps(candidate, ensure_ascii=False, indent=2).encode("utf-8")
        _atomic_replace(STATE_FILE, lambda temporary_file: temporary_file.write(serialized))
        return candidate


def update_state_capture(capture: dict) -> dict:
    """Atomically replace only capture while preserving the latest other fields.

    Callers may invoke this while a capture switch is in progress. Keep this
    helper on the state lock only: taking the global capture-config lock here
    would invert the switch -> state lock order held by /api/state.
    """
    with _state_lock:
        existing = _read_state_unlocked()
        existing["capture"] = copy.deepcopy(capture)
        return write_state(existing)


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


def _load_window_capture():
    """Import the optional WGC module only when a window-mode operation needs it."""
    global _window_capture_module
    if _window_capture_module is not None:
        return _window_capture_module
    try:
        if __package__:
            from . import window_capture as module
        else:
            import window_capture as module
    except Exception as exc:
        raise CaptureServiceError(
            f"窗口采集模块不可用：{exc}",
            code="window_capture_unavailable",
        ) from exc
    _window_capture_module = module
    return module


def _capture_error_code(exc: object) -> str:
    if isinstance(exc, CaptureServiceError):
        return exc.code
    return {
        "WindowCaptureUnavailable": "window_capture_unavailable",
        "TargetWindowError": "target_window_invalid",
        "WindowMinimizedError": "window_minimized",
        "NoFrameError": "no_frame",
        "StaleFrameError": "stale_frame",
        "BlackFrameError": "black_frame",
        "WindowSizeChangedError": "window_size_changed",
        "CalibrationRequiredError": "calibration_required",
    }.get(type(exc).__name__, "window_capture_failed")


def _window_identity(info: object) -> dict:
    return {
        "title": getattr(info, "title", ""),
        "pid": getattr(info, "pid", 0),
        "process_name": getattr(info, "process_name", ""),
        "process_path": getattr(info, "process_path", ""),
        "window_class": getattr(info, "window_class", ""),
        "process_created": getattr(info, "process_created", None),
    }


def _default_window_manager():
    module = _load_window_capture()
    return module.WindowCaptureManager()


class CaptureService:
    """Own the selected capture source and fail closed when window mode cannot run."""

    def __init__(
        self,
        *,
        manager_factory: Callable[[], object] | None = None,
        window_enumerator: Callable[[], list[object]] | None = None,
        screen_capture: Callable[..., Image.Image] | None = None,
    ) -> None:
        self._manager_factory = manager_factory
        self._window_enumerator = window_enumerator
        self._screen_capture = screen_capture
        self._lock = threading.RLock()
        self._operation_lock = threading.RLock()
        self._switch_lock = threading.Lock()
        self._switching = False
        self._mode = "desktop"
        self._manager = None
        self._identity = None
        self._roi = None
        self._failure: CaptureServiceError | None = None
        self._closed = False
        self._session_token = 0
        self._desktop_sequence = 0

    @classmethod
    def from_config(cls, config: object) -> "CaptureService":
        service = cls()
        service.apply_config(config)
        return service

    def apply_config(self, config: object) -> None:
        validated = _validate_capture_config(config)
        with self._switch_lock:
            with self._lock:
                if self._closed:
                    raise CaptureServiceError(
                        "采集服务已关闭", code="capture_closed", http_status=503
                    )
                old = self._manager
                self._switching = True
            try:
                self._stop_for_switch(old, "旧采集器停止")
            except CaptureServiceError as exc:
                with self._lock:
                    self._failure = exc
                    self._switching = False
                raise
            with self._lock:
                self._manager = None
                self._mode = validated["mode"]
                self._identity = copy.deepcopy(validated["window"]) if validated["mode"] == "window" else None
                self._roi = validated["roi"] if validated["mode"] == "window" else None
                self._failure = None
                self._switching = False
                self._session_token += 1

    def config(self) -> dict:
        with self._lock:
            return {
                "mode": self._mode,
                "window": copy.deepcopy(self._identity),
                "roi": copy.deepcopy(self._roi),
            }

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def session_token(self) -> int:
        with self._lock:
            return self._session_token

    @property
    def is_switching(self) -> bool:
        with self._lock:
            return self._switching

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def failure(self) -> CaptureServiceError | None:
        with self._lock:
            return self._failure

    def _raise_if_closed(self) -> None:
        with self._lock:
            if self._closed:
                raise CaptureServiceError(
                    "采集服务已关闭，不能继续截图或 OCR",
                    code="capture_closed",
                    http_status=503,
                )

    def _stop_for_switch(self, manager: object | None, action: str) -> None:
        if manager is None:
            return
        try:
            manager.stop()
        except Exception as exc:
            raise CaptureServiceError(
                f"{action}失败，旧采集器未确认停止，已保持失败关闭：{exc}",
                code="capture_stop_failed",
                http_status=503,
            ) from exc

    def begin_switch(self) -> None:
        with self._lock:
            self._switching = True

    def abort_switch(self) -> None:
        with self._lock:
            self._switching = False

    def _paused_status(
        self,
        *,
        code: str,
        reason: str,
        identity: dict | None = None,
        roi: dict | None = None,
        sequence: int | None = None,
        mode: str = "window",
    ) -> dict:
        return {
            "mode": mode,
            "state": "paused",
            "paused": True,
            "code": code,
            "reason": reason,
            "window": identity,
            "roi": roi,
            "sequence": sequence,
        }

    def _status_from_snapshot(
        self,
        identity: dict | None,
        roi: dict | None,
        snapshot: object,
    ) -> dict:
        sequence = getattr(snapshot, "sequence", None)
        if roi is None:
            return self._paused_status(
                code="calibration_required",
                reason="窗口 ROI 尚未校准；OCR 已暂停",
                identity=identity,
                roi=roi,
                sequence=sequence,
            )
        if getattr(snapshot, "is_black", False):
            return self._paused_status(
                code="black_frame",
                reason="WGC 捕获到全黑画面；OCR 已暂停",
                identity=identity,
                roi=roi,
                sequence=sequence,
            )
        if (
            getattr(snapshot, "width", 0) != roi["width"]
            or getattr(snapshot, "height", 0) != roi["height"]
        ):
            return self._paused_status(
                code="window_size_changed",
                reason="窗口尺寸已变化；请重新校准 ROI",
                identity=identity,
                roi=roi,
                sequence=sequence,
            )
        return {
            "mode": "window",
            "state": "ready",
            "paused": False,
            "code": None,
            "reason": None,
            "window": identity,
            "roi": roi,
            "sequence": sequence,
        }

    def _public_status(self) -> dict:
        with self._operation_lock:
            with self._lock:
                switching = self._switching
                mode = self._mode
                manager = self._manager
                identity = copy.deepcopy(self._identity)
                roi = copy.deepcopy(self._roi)
                failure = self._failure
                closed = self._closed
            if closed:
                return self._paused_status(
                    code="capture_closed",
                    reason="采集服务已关闭；不会回退到桌面截图",
                    identity=identity,
                    roi=roi,
                    mode=mode,
                )
            if failure is not None:
                return self._paused_status(
                    code=failure.code,
                    reason=str(failure),
                    identity=identity,
                    roi=roi,
                    mode=mode,
                )
            if switching:
                return self._paused_status(
                    code="capture_switching",
                    reason="窗口采集模式正在切换；OCR 已暂停",
                    identity=identity,
                    roi=roi,
                    mode=mode,
                )
            if mode == "desktop":
                return {
                    "mode": "desktop",
                    "state": "desktop",
                    "paused": False,
                    "code": None,
                    "reason": None,
                    "window": None,
                    "roi": None,
                    "sequence": None,
                }
            if manager is None:
                return self._paused_status(
                    code="window_not_selected",
                    reason="尚未选择并验证窗口",
                    identity=identity,
                    roi=roi,
                )
            try:
                snapshot = manager.latest_snapshot()
            except Exception as exc:
                return self._paused_status(
                    code=_capture_error_code(exc),
                    reason=str(exc),
                    identity=identity,
                    roi=roi,
                )
            return self._status_from_snapshot(identity, roi, snapshot)

    def status(self) -> dict:
        return self._public_status()

    def set_desktop(self) -> dict:
        with self._switch_lock:
            with self._lock:
                if self._closed:
                    raise CaptureServiceError(
                        "采集服务已关闭", code="capture_closed", http_status=503
                    )
                old = self._manager
                self._switching = True
            try:
                self._stop_for_switch(old, "旧采集器停止")
            except CaptureServiceError as exc:
                with self._lock:
                    self._failure = exc
                    self._switching = False
                raise
            with self._lock:
                self._manager = None
                self._mode = "desktop"
                self._identity = None
                self._roi = None
                self._failure = None
                self._switching = False
                self._session_token += 1
        return self.config()

    def _enumerate(self) -> list[object]:
        module = _load_window_capture()
        try:
            if self._window_enumerator is not None:
                return list(self._window_enumerator())
            return list(module.enumerate_windows())
        except CaptureServiceError:
            raise
        except Exception as exc:
            raise CaptureServiceError(
                f"窗口枚举失败：{exc}", code="window_capture_unavailable"
            ) from exc

    def list_windows(self) -> list[dict]:
        result = []
        for info in self._enumerate():
            result.append({
                "hwnd": getattr(info, "hwnd", None),
                "minimized": bool(getattr(info, "minimized", False)),
                **_window_identity(info),
            })
        return result

    def select_window(
        self,
        hwnd: int,
        roi: object = None,
        on_ready: Callable[[dict], None] | None = None,
    ) -> dict:
        if isinstance(hwnd, bool) or not isinstance(hwnd, int) or hwnd <= 0:
            raise CaptureServiceError("hwnd 必须是正整数", code="invalid_hwnd", http_status=400)
        selected = next(
            (info for info in self._enumerate() if getattr(info, "hwnd", None) == hwnd),
            None,
        )
        if selected is None:
            raise CaptureServiceError(
                "HWND 不存在或窗口已关闭", code="target_window_invalid", http_status=400
            )
        try:
            identity = _validate_window_identity(_window_identity(selected))
        except ValueError as exc:
            raise CaptureServiceError(
                f"窗口身份信息不完整，拒绝选择：{exc}",
                code="window_identity_incomplete",
                http_status=400,
            ) from exc
        assert identity is not None
        validated_roi = _validate_roi(roi)
        self._raise_if_closed()
        manager_factory = self._manager_factory or _default_window_manager
        with self._switch_lock:
            with self._lock:
                if self._closed:
                    raise CaptureServiceError(
                        "采集服务已关闭", code="capture_closed", http_status=503
                    )
                old = self._manager
                self._switching = True
            try:
                self._stop_for_switch(old, "旧采集器停止")
            except CaptureServiceError as exc:
                # Keep the old reference and failure state so every capture/OCR
                # request fails closed until a later stop succeeds.
                with self._lock:
                    self._failure = exc
                    self._switching = False
                raise
            with self._lock:
                self._manager = None
                self._failure = None
            manager = None
            try:
                manager = manager_factory()
                manager.select_window(selected)
                wait_for_first_frame = getattr(manager, "wait_for_first_frame", None)
                if callable(wait_for_first_frame):
                    frame = wait_for_first_frame()
                else:
                    frame = manager.latest_snapshot()
                if validated_roi is not None and (
                    getattr(frame, "width", None) != validated_roi["width"]
                    or getattr(frame, "height", None) != validated_roi["height"]
                ):
                    raise CaptureServiceError(
                        "ROI 尺寸与窗口首帧不一致；请重新校准",
                        code="calibration_required",
                        http_status=400,
                    )
                set_expected_size = getattr(manager, "set_expected_size", None)
                if callable(set_expected_size):
                    set_expected_size(
                        (validated_roi["width"], validated_roi["height"])
                        if validated_roi is not None
                        else None
                    )
                config = {
                    "mode": "window",
                    "window": identity,
                    "roi": validated_roi,
                }
                if on_ready is not None:
                    on_ready(copy.deepcopy(config))
                with self._lock:
                    self._mode = "window"
                    self._manager = manager
                    self._identity = copy.deepcopy(identity)
                    self._roi = copy.deepcopy(validated_roi)
                    self._failure = None
                    self._switching = False
                    self._session_token += 1
                return config
            except BaseException as exc:
                cleanup_error = None
                if manager is not None:
                    try:
                        manager.stop()
                    except Exception as stop_exc:
                        cleanup_error = CaptureServiceError(
                            f"新采集器清理失败：{stop_exc}",
                            code="capture_stop_failed",
                            http_status=503,
                        )
                if isinstance(exc, CaptureServiceError):
                    failure = exc
                elif isinstance(exc, ValueError):
                    failure = CaptureServiceError(
                        str(exc), code="invalid_capture", http_status=400
                    )
                else:
                    failure = CaptureServiceError(
                        str(exc) or "窗口采集启动失败",
                        code=_capture_error_code(exc),
                        http_status=503,
                    )
                if cleanup_error is not None:
                    failure = cleanup_error
                with self._lock:
                    # If cleanup itself failed, keep the manager reference so a
                    # later switch/shutdown can retry the stop and remain fail-closed.
                    self._manager = manager if cleanup_error is not None else None
                    self._mode = "window"
                    self._identity = None
                    self._roi = None
                    self._failure = failure
                    self._switching = False
                raise failure from exc

    def set_roi(self, roi: object) -> dict:
        validated = _validate_roi(roi)
        with self._operation_lock:
            with self._switch_lock:
                with self._lock:
                    if self._closed:
                        raise CaptureServiceError(
                            "采集服务已关闭", code="capture_closed", http_status=503
                        )
                    if self._failure is not None:
                        raise CaptureServiceError(
                            str(self._failure),
                            code=self._failure.code,
                            http_status=503,
                        )
                    if self._switching:
                        raise CaptureServiceError(
                            "窗口采集模式正在切换", code="capture_switching", http_status=503
                        )
                    if self._mode != "window":
                        raise CaptureServiceError(
                            "只有窗口模式可以设置 ROI 校准", code="not_window_mode", http_status=400
                        )
                    manager = self._manager
                    identity = copy.deepcopy(self._identity)
                if manager is None:
                    raise CaptureServiceError(
                        "尚未选择并验证窗口；不能只设置 ROI",
                        code="window_not_selected",
                        http_status=400,
                    )
                try:
                    frame = manager.latest_snapshot()
                except Exception as exc:
                    raise CaptureServiceError(
                        str(exc) or "窗口首帧不可用",
                        code=_capture_error_code(exc),
                        http_status=503,
                    ) from exc
                if validated is not None and (
                    getattr(frame, "width", None) != validated["width"]
                    or getattr(frame, "height", None) != validated["height"]
                ):
                    raise CaptureServiceError(
                        "ROI 尺寸与当前窗口帧不一致；请重新校准",
                        code="calibration_required",
                        http_status=400,
                    )
                with self._lock:
                    self._identity = identity
                    self._roi = validated
                set_expected_size = getattr(manager, "set_expected_size", None)
                if callable(set_expected_size):
                    set_expected_size(
                        (validated["width"], validated["height"]) if validated else None
                    )
        return self.config()

    def frame_result(
        self, *, for_ocr: bool = False, minimize_director: bool = True
    ) -> dict:
        """Return one mode/frame/status snapshot from one capture transaction."""
        with self._operation_lock:
            with self._lock:
                switching = self._switching
                mode = self._mode
                manager = self._manager
                roi = copy.deepcopy(self._roi)
                identity = copy.deepcopy(self._identity)
                failure = self._failure
                closed = self._closed
            if closed:
                status = self._paused_status(
                    code="capture_closed",
                    reason="采集服务已关闭；不会回退到桌面截图",
                    identity=identity,
                    roi=roi,
                    mode=mode,
                )
                if for_ocr:
                    return {"paused": True, "snapshot": None, "status": status}
                raise CaptureServiceError(
                    "采集服务已关闭；不会回退到桌面截图",
                    code="capture_closed",
                    http_status=503,
                )
            if failure is not None:
                status = self._paused_status(
                    code=failure.code,
                    reason=str(failure),
                    identity=identity,
                    roi=roi,
                    mode=mode,
                )
                if for_ocr:
                    return {"paused": True, "snapshot": None, "status": status}
                raise CaptureServiceError(str(failure), code=failure.code, http_status=503)
            if switching:
                status = self._paused_status(
                    code="capture_switching",
                    reason="窗口采集模式正在切换；OCR 已暂停",
                    identity=identity,
                    roi=roi,
                )
                if for_ocr:
                    return {"paused": True, "snapshot": None, "status": status}
                raise CaptureServiceError(
                    "窗口采集模式正在切换；请稍后重试",
                    code="capture_switching",
                    http_status=503,
                )
            if mode == "desktop":
                if self._screen_capture is None:
                    image = capture_screen(minimize_director=minimize_director)
                else:
                    image = self._screen_capture(minimize_director=minimize_director)
                with self._lock:
                    self._desktop_sequence += 1
                    sequence = self._desktop_sequence
                status = {
                    "mode": "desktop",
                    "state": "desktop",
                    "paused": False,
                    "code": None,
                    "reason": None,
                    "window": None,
                    "roi": None,
                    "sequence": sequence,
                }
                return {"paused": False, "image": image, "snapshot": None, "status": status}
            if manager is None:
                status = self._paused_status(
                    code="window_not_selected",
                    reason="尚未选择并验证窗口；不会回退到桌面截图",
                    identity=identity,
                    roi=roi,
                )
                if for_ocr:
                    return {"paused": True, "snapshot": None, "status": status}
                raise CaptureServiceError(
                    "尚未选择并验证窗口；不会回退到桌面截图",
                    code="window_not_selected",
                    http_status=503,
                )
            if for_ocr:
                if roi is None:
                    status = self._paused_status(
                        code="calibration_required",
                        reason="窗口 ROI 尚未校准；OCR 已暂停",
                        identity=identity,
                        roi=roi,
                    )
                    return {"paused": True, "snapshot": None, "status": status}
                try:
                    snapshot = manager.ocr_snapshot((roi["width"], roi["height"]))
                except Exception as exc:
                    status = self._paused_status(
                        code=_capture_error_code(exc),
                        reason=str(exc) or "窗口采集不可用；OCR 已暂停",
                        identity=identity,
                        roi=roi,
                    )
                    return {"paused": True, "snapshot": None, "status": status}
                status = self._status_from_snapshot(identity, roi, snapshot)
                if status.get("paused"):
                    return {"paused": True, "snapshot": snapshot, "status": status}
                return {
                    "paused": False,
                    "image": snapshot.image,
                    "snapshot": snapshot,
                    "status": status,
                }
            try:
                snapshot = manager.latest_snapshot()
            except Exception as exc:
                raise CaptureServiceError(
                    str(exc) or "窗口采集不可用；不会回退到桌面截图",
                    code=_capture_error_code(exc),
                    http_status=503,
                ) from exc
            status = self._status_from_snapshot(identity, roi, snapshot)
            return {
                "paused": bool(status.get("paused")),
                "image": snapshot.image,
                "snapshot": snapshot,
                "status": status,
            }

    def screen_image(self) -> tuple[Image.Image, object | None]:
        result = self.frame_result(for_ocr=False)
        return result["image"], result["snapshot"]

    def ocr_snapshot(self) -> object:
        result = self.frame_result(for_ocr=True)
        if result.get("paused") or result.get("snapshot") is None:
            status = result.get("status") or {}
            raise OcrPaused(
                status.get("reason") or "OCR 已暂停",
                status.get("code") or "ocr_paused",
            )
        return result["snapshot"]

    def shutdown(self) -> None:
        # Wait for any in-flight capture/OCR transaction before releasing the
        # manager. After shutdown returns, an old service reference must not be
        # able to start another desktop capture or window OCR.
        with self._operation_lock:
            self._shutdown_locked()

    def _shutdown_locked(self) -> None:
        with self._switch_lock:
            with self._lock:
                already_closed = self._closed
                manager = self._manager
                self._closed = True
                self._switching = True
            if already_closed and manager is None:
                return
            try:
                self._stop_for_switch(manager, "采集器关闭")
            except CaptureServiceError as exc:
                with self._lock:
                    self._failure = exc
                    self._switching = False
                raise
            with self._lock:
                self._manager = None
                self._failure = None
                self._switching = False
                self._identity = None
                self._roi = None


def reset_capture_service() -> None:
    global _capture_service, _capture_service_path, _window_capture_module
    with _capture_service_lock:
        old = _capture_service
    if old is not None:
        old.shutdown()
    with _capture_service_lock:
        if _capture_service is old:
            _capture_service = None
            _capture_service_path = None
            _window_capture_module = None


def get_capture_service() -> CaptureService:
    global _capture_service, _capture_service_path
    with _capture_service_lock:
        path = str(STATE_FILE.resolve())
        config = read_state().get("capture", DEFAULT_CAPTURE)
        current = _capture_service
        if current is not None and current.is_closed:
            failure = current.failure
            if failure is not None:
                raise CaptureServiceError(
                    f"旧采集服务关闭失败，禁止创建新采集器：{failure}",
                    code="capture_close_failed",
                    http_status=503,
                )
            current = None
        if current is not None and current.is_switching:
            return current
        if current is None or _capture_service_path != path or current.config() != config:
            if current is not None:
                current.shutdown()
            current = CaptureService.from_config(config)
            _capture_service = current
            _capture_service_path = path
        return current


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
                with _capture_config_lock:
                    with _capture_service_lock:
                        capture = get_capture_service()
                result = capture.frame_result(for_ocr=False)
                img = result["image"]
                status = result["status"]
                if img.width <= 0 or img.height <= 0:
                    raise ValueError("capture image size invalid")
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                payload = {
                    "ok": True,
                    "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                    "width": img.width,
                    "height": img.height,
                    "mode": status.get("mode"),
                    "frame_sequence": status.get("sequence"),
                    "ocr_paused": bool(status.get("paused")),
                    "ocr_pause_code": status.get("code"),
                    "ocr_pause_reason": status.get("reason"),
                }
                return self._json(200, payload)
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
            except Exception:
                return self._json(500, {"ok": False, "error": "screen capture failed"})
        if path == "/api/capture":
            if not self._authorized():
                return
            try:
                return self._json(200, {"ok": True, "capture": get_capture_service().status()})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
        if path == "/api/windows":
            if not self._authorized():
                return
            try:
                return self._json(200, {"ok": True, "windows": get_capture_service().list_windows()})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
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
                with _capture_config_lock:
                    current = _capture_service
                    if current is not None and current.is_switching:
                        return self._json(409, {
                            "ok": False,
                            "error": "窗口采集模式正在切换，请稍后重试",
                            "code": "capture_switching",
                        })
                    if data == {}:
                        state = write_state(data, reset=True)
                        with _capture_service_lock:
                            get_capture_service()
                    else:
                        state = write_state(data)
                        with _capture_service_lock:
                            get_capture_service()
                return self._json(200, {"ok": True, "state": state})
            except ValueError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
        if path == "/api/screen":
            if self.headers.get("Content-Length", "0") not in ("", "0"):
                return self._json(400, {"ok": False, "error": "screen 请求不接受请求体"})
            try:
                with _capture_config_lock:
                    with _capture_service_lock:
                        capture = get_capture_service()
                result = capture.frame_result(for_ocr=False)
                img = result["image"]
                status = result["status"]
                if img.width <= 0 or img.height <= 0:
                    raise ValueError("capture image size invalid")
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                payload = {
                    "ok": True,
                    "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                    "width": img.width,
                    "height": img.height,
                    "mode": status.get("mode"),
                    "frame_sequence": status.get("sequence"),
                    "ocr_paused": bool(status.get("paused")),
                    "ocr_pause_code": status.get("code"),
                    "ocr_pause_reason": status.get("reason"),
                }
                return self._json(200, payload)
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
            except Exception:
                return self._json(500, {"ok": False, "error": "screen capture failed"})
        if path == "/api/capture":
            try:
                data = self._body_json()
                if set(data) - {"mode", "hwnd", "roi"}:
                    raise ValueError("capture 请求包含不支持的字段")
                if "mode" in data and data["mode"] not in CAPTURE_MODES:
                    raise ValueError("mode 只能是 desktop 或 window")
                if "mode" not in data and "hwnd" not in data and "roi" not in data:
                    raise ValueError("capture 请求至少需要 mode、hwnd 或 roi")
                mode = data.get("mode")
                if "hwnd" in data and mode != "desktop":
                    switch_kind = "window"
                elif mode == "desktop":
                    if "hwnd" in data or "roi" in data:
                        raise ValueError("desktop 模式不接受 hwnd 或 roi")
                    switch_kind = "desktop"
                elif mode == "window":
                    switch_kind = "window-config"
                else:
                    raise ValueError("窗口模式必须提供 hwnd")

                # Reserve the transition while holding the short global lock.
                # Never hold this lock while starting WGC or waiting for its
                # first frame; state reads/writes must remain responsive.
                with _capture_config_lock:
                    with _capture_service_lock:
                        capture = get_capture_service()
                    if capture.is_switching:
                        return self._json(409, {
                            "ok": False,
                            "error": "窗口采集模式正在切换，请稍后重试",
                            "code": "capture_switching",
                        })
                    if switch_kind == "window-config":
                        if capture.mode != "window":
                            raise ValueError("切换到窗口模式必须提供 hwnd")
                        # ROI-only updates never change the capture source, so
                        # they must not mark the service as switching. Keep the
                        # short config lock through the state commit so another
                        # window/desktop transition cannot begin in between.
                        if "roi" in data:
                            old_config = capture.config()
                            updated = capture.set_roi(data["roi"])
                            try:
                                update_state_capture(updated)
                            except BaseException:
                                try:
                                    capture.set_roi(old_config.get("roi"))
                                except Exception:
                                    pass
                                raise
                        else:
                            updated = capture.config()
                            update_state_capture(updated)
                        with _capture_service_lock:
                            status = capture.status()
                        return self._json(200, {
                            "ok": True,
                            "capture": status,
                            "config": updated,
                        })
                    capture.begin_switch()
                try:
                    if switch_kind == "window":
                        updated = capture.select_window(
                            data["hwnd"],
                            data.get("roi"),
                            on_ready=update_state_capture,
                        )
                    else:
                        old_config = capture.config()
                        update_state_capture({"mode": "desktop", "window": None, "roi": None})
                        try:
                            updated = capture.set_desktop()
                        except BaseException:
                            update_state_capture(old_config)
                            raise
                except BaseException:
                    capture.abort_switch()
                    raise
                with _capture_service_lock:
                    status = capture.status()
                return self._json(200, {
                    "ok": True,
                    "capture": status,
                    "config": updated,
                })
            except ValueError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        if path == "/api/ocr":
            try:
                data = self._body_json(max_bytes=16 * 1024)
                if set(data) - {"boxes", "minimize"}:
                    raise ValueError("OCR 请求包含不支持的字段")
                minimize = data.get("minimize", True)
                if not isinstance(minimize, bool):
                    raise ValueError("minimize 必须是布尔值")
                boxes = _validate_ocr_boxes(data.get("boxes", read_state().get("ocr_boxes", [])))
                with _capture_config_lock:
                    with _capture_service_lock:
                        capture = get_capture_service()
                result = capture.frame_result(
                    for_ocr=True, minimize_director=minimize
                )
                status = result["status"]
                if result.get("paused"):
                    reason = status.get("reason") or "OCR 已暂停"
                    return self._json(200, {
                        "ok": True,
                        "mode": status.get("mode"),
                        "paused": True,
                        "code": status.get("code"),
                        "reason": reason,
                        "scores": [None] * 4,
                        "texts": [reason] * 4,
                        "frame_sequence": status.get("sequence"),
                    })
                img = result["image"]
                snapshot = result.get("snapshot")
                if any(box["x"] + box["w"] > img.width or box["y"] + box["h"] > img.height for box in boxes):
                    raise ValueError("OCR 裁切框超出当前采集画面范围")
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
                payload = {
                    "ok": True,
                    "scores": scores,
                    "texts": texts,
                    "width": img.width,
                    "height": img.height,
                    "mode": status.get("mode"),
                    "frame_sequence": status.get("sequence"),
                    "paused": False,
                    "code": None,
                    "reason": None,
                }
                return self._json(200, payload)
            except ValueError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except StateFileError as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
            except CaptureServiceError as exc:
                return self._json(exc.http_status, {"ok": False, "error": str(exc), "code": exc.code})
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
