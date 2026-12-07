#!/usr/bin/env python3
"""SSPU SP.League broadcast director server.

Runs a local control surface for the static broadcast overlay:
  GET  /api/state           current overlay state
  POST /api/state           update state
  POST /api/screen          grab the primary screen (for OCR preview)
  POST /api/ocr             OCR four configured score boxes
  GET  /broadcast.html      overlay (also works as a plain static file)
  GET  /director.html       control desk

This is intentionally local-only: it binds 127.0.0.1 and has no auth.
"""
from __future__ import annotations

import asyncio
import base64
import ctypes
import io
import json
import re
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageGrab, ImageOps

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "data" / "broadcast-state.json"
SCREEN_FILE = ROOT / "data" / "broadcast-screen.png"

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
_ocr_engine = None
_ocr_engine_tried = False


def read_state() -> dict:
    with _state_lock:
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                return {**DEFAULT_STATE, **data}
            except Exception:
                pass
        return dict(DEFAULT_STATE)


def write_state(data: dict) -> dict:
    merged = {**DEFAULT_STATE, **data}
    with _state_lock:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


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

    SCREEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    img.save(SCREEN_FILE)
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
    # A score box contains a single score. Joining digits makes "25 000" / "25,000" work.
    digits = "".join(re.findall(r"\d", text))
    if not digits:
        return None
    # The first 5 digits are the score; OCR may also see a tiny label number.
    if len(digits) > 7:
        digits = digits[:7]
    value = int(digits)
    if 0 <= value <= 300000:
        return value
    return None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def _json(self, status: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            return self._json(200, read_state())
        if path == "/api/screen":
            try:
                img = capture_screen(minimize_director=True)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return self._json(200, {"ok": True, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "width": img.width, "height": img.height})
            except Exception as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            data = self._body_json()
            return self._json(200, {"ok": True, "state": write_state(data)})
        if path == "/api/screen":
            try:
                img = capture_screen(minimize_director=True)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return self._json(200, {"ok": True, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "width": img.width, "height": img.height})
            except Exception as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        if path == "/api/ocr":
            data = self._body_json()
            try:
                img = capture_screen(minimize_director=bool(data.get("minimize", True)))
                boxes = data.get("boxes") or read_state().get("ocr_boxes") or []
                scores, texts = [], []
                for i, b in enumerate(boxes[:4]):
                    try:
                        box = (int(b["x"]), int(b["y"]), int(b["x"]) + int(b["w"]), int(b["y"]) + int(b["h"]))
                    except Exception:
                        scores.append(None); texts.append(""); continue
                    crop = img.crop(box)
                    rotate = int(b.get("rotate", [0, 270, 180, 90][i] if i < 4 else 0) or 0) % 360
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
            except Exception as exc:
                return self._json(500, {"ok": False, "error": str(exc)})
        return self._json(404, {"ok": False, "error": "not found"})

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
