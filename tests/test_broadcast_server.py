import copy
import contextlib
import gc
import http.client
import importlib.util
import io
import json
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import weakref
from dataclasses import replace
from pathlib import Path
from unittest import mock


if importlib.util.find_spec("PIL") is None:
    pil = types.ModuleType("PIL")
    pil.Image = types.SimpleNamespace(Image=object, BICUBIC=3, LANCZOS=1)
    pil.ImageGrab = types.SimpleNamespace()
    pil.ImageOps = types.SimpleNamespace(autocontrast=lambda image: image)
    sys.modules["PIL"] = pil

from tools import broadcast_server as service
from tools import window_capture as wc
from tools.window_capture import (
    BlackFrameError,
    CalibrationRequiredError,
    NoFrameError,
    StaleFrameError,
    TargetWindowError,
    WindowCaptureError,
    WindowCaptureManager,
    WindowInfo,
    WindowMinimizedError,
    WindowSizeChangedError,
    enumerate_windows,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeImage:
    width = 1920
    height = 1080

    def save(self, target, format=None):
        target.write(b"synthetic-png")

    def crop(self, _box):
        return self

    def rotate(self, _angle, **_kwargs):
        return self

    def convert(self, _mode):
        return self

    def resize(self, _size, *_args, **_kwargs):
        return self


class FakeCaptureSnapshot:
    def __init__(self, width=100, height=100, sequence=7, is_black=False, image=None):
        self.width = width
        self.height = height
        self.sequence = sequence
        self.is_black = is_black
        self.image = image or FakeImage()


class FakeCaptureManager:
    def __init__(self):
        self.selected = None
        self.stopped = False
        self.latest_error = None
        self.ocr_error = None
        self.snapshot = FakeCaptureSnapshot()
        self.select_error = None

    def select_window(self, info):
        if self.select_error is not None:
            raise self.select_error
        self.selected = info
        return info

    def latest_snapshot(self):
        if self.latest_error is not None:
            raise self.latest_error
        return self.snapshot

    def ocr_snapshot(self, expected_size):
        if self.ocr_error is not None:
            raise self.ocr_error
        if expected_size is None:
            raise CalibrationRequiredError("ROI 未校准")
        if self.snapshot.is_black:
            raise BlackFrameError("全黑")
        if expected_size != (self.snapshot.width, self.snapshot.height):
            raise WindowSizeChangedError("尺寸变化")
        return self.snapshot

    def stop(self):
        self.stopped = True


class BroadcastServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state_file = self.root / "data" / "broadcast-state.json"
        self.screen_file = self.root / "data" / "broadcast-screen.png"
        self.token = "synthetic-process-token"
        self._originals = {
            "ROOT": service.ROOT,
            "STATE_FILE": service.STATE_FILE,
            "SCREEN_FILE": service.SCREEN_FILE,
            "API_TOKEN": service.API_TOKEN,
        }
        service.ROOT = self.root
        service.STATE_FILE = self.state_file
        service.SCREEN_FILE = self.screen_file
        service.API_TOKEN = self.token
        self._assert_isolated_paths()

        for route in service.STATIC_FILES:
            target = self.root.joinpath(*route.lstrip("/").split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"<html><head></head><body></body></html>" if target.suffix == ".html" else b"synthetic-public-asset")

        self.private_paths = (
            "data/broadcast-state.json",
            "data/broadcast-screen.png",
            "data/paipu-cache/synthetic-cache.json",
            "tools/broadcast_server.py",
            ".git/config",
            "tests/test_broadcast_server.py",
            "README.md",
        )
        for relative in self.private_paths:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("synthetic-private-data", encoding="utf-8")
        self.state_file.write_text(
            json.dumps(service.DEFAULT_STATE, ensure_ascii=False),
            encoding="utf-8",
        )
        service.reset_capture_service()

        self._start_server()

    def _assert_isolated_paths(self):
        project_data = (PROJECT_ROOT / "data").resolve()
        temporary_root = self.root.resolve()
        for path, real_path in (
            (service.STATE_FILE, project_data / "broadcast-state.json"),
            (service.SCREEN_FILE, project_data / "broadcast-screen.png"),
        ):
            resolved = path.resolve()
            self.assertNotEqual(resolved, real_path.resolve())
            try:
                resolved.relative_to(temporary_root)
            except ValueError:
                self.fail(f"test data path is outside TemporaryDirectory: {resolved}")

    def tearDown(self):
        self._stop_server()
        service.reset_capture_service()
        for name, value in self._originals.items():
            setattr(service, name, value)
        self.temp.cleanup()

    def _start_server(self):
        self.httpd = service.ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.httpd.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"

    def _stop_server(self):
        if getattr(self, "httpd", None):
            self.httpd.shutdown()
            self.httpd.server_close()
            self.thread.join(timeout=3)
            self.httpd = None

    def _request(self, method, path, token=None, origin=None, body=None, content_type=None):
        headers = {}
        if token is not None:
            headers[service.API_TOKEN_HEADER] = token
        if origin is not None:
            headers["Origin"] = origin
        if body is not None:
            headers["Content-Type"] = content_type or "application/json"
            body = json.dumps(body).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def _authorized_headers(self):
        return {"token": self.token, "origin": self.origin}

    def _install_capture_service(self, manager, windows=None):
        self.windows = list(windows or [])
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: self.windows,
        )
        service._capture_service = capture
        service._capture_service_path = str(service.STATE_FILE.resolve())
        return capture

    def _assert_no_temporary_file(self, target):
        self.assertEqual(list(target.parent.glob(f".{target.name}.*.tmp")), [])

    def _node_test(self, source):
        result = subprocess.run(
            ["node", "-e", source, str(PROJECT_ROOT)],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_digits_to_score_preserves_explicit_sign_and_rejects_invalid_text(self):
        cases = {
            "25000": 25000,
            "25 000": 25000,
            "-1200": -1200,
            "-500": -500,
            "-100": -100,
            "−1200": -1200,
            "+25000": 25000,
            "· 4300": -4300,
            "·4300": -4300,
            "  · 4300 ": -4300,
            "38300": 38300,
            "-4300": -4300,
            "4300": 4300,
            "· 23800": -23800,
            "·23800": -23800,
            "23800": 23800,
            "0": 0,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(service.digits_to_score(text), expected)

        for text in (
            "", "   ", "-", "unknown", "1200-", "--1200",
            "·", "· unknown", "4300·", "43·00", "· -4300",
            "• 4300", "~4300",
        ):
            with self.subTest(text=text):
                self.assertIsNone(service.digits_to_score(text))

    def test_ocr_keeps_four_seat_results_independent(self):
        boxes = [
            {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
            for index in range(4)
        ]
        state_before = self.state_file.read_bytes()
        with (
            mock.patch.object(service, "capture_screen", return_value=FakeImage()),
            mock.patch.object(service.ImageOps, "autocontrast", side_effect=lambda image: image),
            mock.patch.object(
                service,
                "ocr_text",
                side_effect=["25000", "-1200", "", "unreadable"],
            ),
        ):
            status, _, body = self._request(
                "POST",
                "/api/ocr",
                body={"boxes": boxes, "minimize": False},
                **self._authorized_headers(),
            )

        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["scores"], [25000, -1200, None, None])
        self.assertEqual(self.state_file.read_bytes(), state_before)

    def test_ocr_uses_the_same_sign_parser_for_all_four_seats(self):
        boxes = [
            {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
            for index in range(4)
        ]
        with (
            mock.patch.object(service, "capture_screen", return_value=FakeImage()),
            mock.patch.object(service.ImageOps, "autocontrast", side_effect=lambda image: image),
            mock.patch.object(
                service,
                "ocr_text",
                side_effect=["38300", "· 4300", "23800", "·23800"],
            ),
        ):
            status, _, body = self._request(
                "POST",
                "/api/ocr",
                body={"boxes": boxes, "minimize": False},
                **self._authorized_headers(),
            )

        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["scores"], [38300, -4300, 23800, -23800])

    def test_local_html_injects_fresh_token_without_caching(self):
        for page in ("/director.html", "/broadcast.html"):
            status, headers, body = self._request("GET", page)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            text = body.decode("utf-8")
            self.assertIn('name="director-local-mode" content="1"', text)
            self.assertIn(f'name="director-api-token" content="{self.token}"', text)

    def test_all_apis_reject_missing_and_wrong_tokens_before_side_effects(self):
        self.state_file.write_text(json.dumps(service.DEFAULT_STATE), encoding="utf-8")
        original_state = self.state_file.read_bytes()
        valid_state = {"event": "not-authorized"}
        valid_ocr = {
            "boxes": [
                {"x": 0, "y": 0, "w": 10, "h": 10, "rotate": 0},
                {"x": 10, "y": 0, "w": 10, "h": 10, "rotate": 90},
                {"x": 20, "y": 0, "w": 10, "h": 10, "rotate": 180},
                {"x": 30, "y": 0, "w": 10, "h": 10, "rotate": 270},
            ]
        }
        requests = (
            ("GET", "/api/state", None, None),
            ("GET", "/api/state", "wrong-token", None),
            ("POST", "/api/state", None, valid_state),
            ("POST", "/api/state", "wrong-token", valid_state),
            ("GET", "/api/screen", None, None),
            ("GET", "/api/screen", "wrong-token", None),
            ("POST", "/api/screen", None, None),
            ("POST", "/api/screen", "wrong-token", None),
            ("POST", "/api/ocr", None, valid_ocr),
            ("POST", "/api/ocr", "wrong-token", valid_ocr),
            ("GET", "/api/ocr", None, None),
            ("GET", "/api/ocr", "wrong-token", None),
            ("GET", "/api/capture", None, None),
            ("GET", "/api/capture", "wrong-token", None),
            ("POST", "/api/capture", None, {"mode": "desktop"}),
            ("POST", "/api/capture", "wrong-token", {"mode": "desktop"}),
            ("GET", "/api/windows", None, None),
            ("GET", "/api/windows", "wrong-token", None),
        )
        captured_stderr = io.StringIO()
        with (
            mock.patch.object(service, "read_state", wraps=service.read_state) as read_state,
            mock.patch.object(service, "write_state", wraps=service.write_state) as write_state,
            mock.patch.object(service, "capture_screen") as capture_screen,
            contextlib.redirect_stderr(captured_stderr),
        ):
            for method, path, token, body in requests:
                status, _, _ = self._request(method, path, token=token, body=body)
                self.assertEqual(status, 401, f"{method} {path} should require the token")
            read_state.assert_not_called()
            write_state.assert_not_called()
            capture_screen.assert_not_called()
        self.assertNotIn(self.token, captured_stderr.getvalue())
        self.assertEqual(self.state_file.read_bytes(), original_state)

    def test_authorized_state_screen_and_ocr_requests_work(self):
        status, _, body = self._request("GET", "/api/state", **self._authorized_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["event"], service.DEFAULT_STATE["event"])
        self.assertNotIn(self.token.encode("ascii"), body)

        state_update = copy.deepcopy(service.DEFAULT_STATE)
        state_update["event"] = "Synthetic event"
        state_update["players"][0]["avatar"] = "https://cdn.example.test/player.svg"
        status, _, body = self._request(
            "POST", "/api/state", body=state_update, **self._authorized_headers()
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["state"]["event"], "Synthetic event")
        self.assertIn("https://cdn.example.test/player.svg", self.state_file.read_text(encoding="utf-8"))
        self.assertNotIn(self.token, self.state_file.read_text(encoding="utf-8"))

        boxes = [
            {"x": 0, "y": 0, "w": 10, "h": 10, "rotate": 0},
            {"x": 10, "y": 0, "w": 10, "h": 10, "rotate": 90},
            {"x": 20, "y": 0, "w": 10, "h": 10, "rotate": 180},
            {"x": 30, "y": 0, "w": 10, "h": 10, "rotate": 270},
        ]
        with (
            mock.patch.object(service, "capture_screen", return_value=FakeImage()) as capture_screen,
            mock.patch.object(service.ImageOps, "autocontrast", side_effect=lambda image: image),
            mock.patch.object(service, "ocr_text", return_value="25000"),
        ):
            for method in ("GET", "POST"):
                status, _, body = self._request(
                    method, "/api/screen", **self._authorized_headers()
                )
                self.assertEqual(status, 200)
                self.assertIn("data:image/png;base64,", json.loads(body)["image"])
            status, _, body = self._request(
                "POST",
                "/api/ocr",
                body={"boxes": boxes, "minimize": False},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 200, body.decode("utf-8"))
            self.assertEqual(json.loads(body)["scores"], [25000] * 4)
            self.assertEqual(capture_screen.call_count, 3)

    def test_desktop_mode_does_not_import_window_capture(self):
        with (
            mock.patch.object(
                service, "_load_window_capture", side_effect=AssertionError("must not import")
            ),
            mock.patch.object(service, "capture_screen", return_value=FakeImage()) as screen,
        ):
            status, _, body = self._request(
                "GET", "/api/capture", **self._authorized_headers()
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["capture"]["mode"], "desktop")
            status, _, body = self._request(
                "GET", "/api/screen", **self._authorized_headers()
            )
            self.assertEqual(status, 200)
            self.assertEqual(screen.call_count, 1)

    def test_capture_api_selects_window_and_returns_to_desktop(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])

        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234, "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200, body)
        result = json.loads(body)
        self.assertEqual(result["config"]["mode"], "window")
        self.assertEqual(result["config"]["window"]["pid"], 5678)
        self.assertNotIn("hwnd", result["config"]["window"])
        self.assertIs(manager.selected, window)
        status, _, body = self._request(
            "GET", "/api/capture", **self._authorized_headers()
        )
        self.assertEqual(json.loads(body)["capture"]["state"], "ready")

        status, _, body = self._request(
            "POST", "/api/capture", body={"mode": "desktop"}, **self._authorized_headers()
        )
        self.assertEqual(status, 200, body)
        self.assertTrue(manager.stopped)
        self.assertEqual(json.loads(body)["config"]["mode"], "desktop")

    def test_window_config_recalibrates_roi_without_switching(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = self._install_capture_service(manager, [window])
        initial_roi = {"width": 100, "height": 100}
        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234, "roi": initial_roi},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200, body)

        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200, body)
        result = json.loads(body)
        self.assertEqual(result["config"]["roi"], initial_roi)
        self.assertFalse(capture.is_switching)
        self.assertEqual(
            json.loads(self.state_file.read_text(encoding="utf-8"))["capture"]["roi"],
            initial_roi,
        )
        status, _, body = self._request(
            "GET", "/api/capture", **self._authorized_headers()
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["capture"]["mode"], "window")
        self.assertFalse(json.loads(body)["capture"]["paused"])
        self.assertFalse(capture.frame_result(for_ocr=True)["paused"])

        # A dimension mismatch must not replace the previous calibrated ROI.
        before_state = self.state_file.read_bytes()
        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "roi": {"width": 120, "height": 120}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 400, body)
        self.assertEqual(json.loads(body)["code"], "calibration_required")
        self.assertEqual(self.state_file.read_bytes(), before_state)
        self.assertEqual(capture.config()["roi"], initial_roi)
        self.assertFalse(capture.is_switching)

        # A closed window rejects calibration, but a later calibration works
        # after the manager recovers.
        manager.latest_error = TargetWindowError("window closed")
        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 503, body)
        self.assertEqual(self.state_file.read_bytes(), before_state)
        manager.latest_error = None
        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["config"]["roi"], initial_roi)
        self.assertFalse(capture.is_switching)

    def _window_for_roi_tests(self):
        return WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )

    def test_roi_update_and_window_switch_are_serialized(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingRoiManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.block_roi = False

            def latest_snapshot(self):
                if self.block_roi:
                    entered.set()
                    release.wait(timeout=2)
                return super().latest_snapshot()

        first = BlockingRoiManager()
        second = FakeCaptureManager()
        managers = [first, second]
        window = self._window_for_roi_tests()
        capture = service.CaptureService(
            manager_factory=lambda: managers.pop(0),
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        first.block_roi = True
        roi_result = []
        errors = []

        def run_roi():
            try:
                roi_result.append(capture.set_roi({"width": 100, "height": 100}))
            except Exception as exc:
                errors.append(exc)

        roster = []
        def run_switch():
            try:
                roster.append(capture.select_window(0x1234))
            except Exception as exc:
                errors.append(exc)

        roi_thread = threading.Thread(target=run_roi)
        roi_thread.start()
        self.assertTrue(entered.wait(timeout=2))
        switch_thread = threading.Thread(target=run_switch)
        switch_thread.start()
        time.sleep(0.05)
        self.assertTrue(switch_thread.is_alive(), "switch must wait for ROI")
        self.assertFalse(first.stopped)
        first.block_roi = False
        release.set()
        roi_thread.join(timeout=3)
        switch_thread.join(timeout=3)
        capture.shutdown()
        self.assertEqual(errors, [])
        self.assertEqual(len(roi_result), 1)
        self.assertEqual(len(roster), 1)
        self.assertTrue(first.stopped)
        self.assertIs(capture._manager, None)
        self.assertEqual(capture.mode, "window")

    def test_roi_update_and_desktop_switch_are_serialized(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingRoiManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.block_roi = False

            def latest_snapshot(self):
                if self.block_roi:
                    entered.set()
                    release.wait(timeout=2)
                return super().latest_snapshot()

        manager = BlockingRoiManager()
        window = self._window_for_roi_tests()
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        manager.block_roi = True
        errors = []

        def run_roi():
            try:
                capture.set_roi({"width": 100, "height": 100})
            except Exception as exc:
                errors.append(exc)

        def run_desktop():
            try:
                capture.set_desktop()
            except Exception as exc:
                errors.append(exc)

        roi_thread = threading.Thread(target=run_roi)
        roi_thread.start()
        self.assertTrue(entered.wait(timeout=2))
        desktop_thread = threading.Thread(target=run_desktop)
        desktop_thread.start()
        time.sleep(0.05)
        self.assertTrue(desktop_thread.is_alive(), "desktop switch must wait for ROI")
        self.assertFalse(manager.stopped)
        manager.block_roi = False
        release.set()
        roi_thread.join(timeout=3)
        desktop_thread.join(timeout=3)
        capture.shutdown()
        self.assertEqual(errors, [])
        self.assertEqual(capture.mode, "desktop")
        self.assertTrue(manager.stopped)

    def test_roi_update_and_shutdown_are_serialized(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingRoiManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.block_roi = False

            def latest_snapshot(self):
                if self.block_roi:
                    entered.set()
                    release.wait(timeout=2)
                return super().latest_snapshot()

        manager = BlockingRoiManager()
        window = self._window_for_roi_tests()
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        manager.block_roi = True
        errors = []

        def run_roi():
            try:
                capture.set_roi({"width": 100, "height": 100})
            except Exception as exc:
                errors.append(exc)

        def run_shutdown():
            try:
                capture.shutdown()
            except Exception as exc:
                errors.append(exc)

        roi_thread = threading.Thread(target=run_roi)
        roi_thread.start()
        self.assertTrue(entered.wait(timeout=2))
        shutdown_thread = threading.Thread(target=run_shutdown)
        shutdown_thread.start()
        time.sleep(0.05)
        self.assertTrue(shutdown_thread.is_alive(), "shutdown must wait for ROI")
        self.assertFalse(manager.stopped)
        manager.block_roi = False
        release.set()
        roi_thread.join(timeout=3)
        shutdown_thread.join(timeout=3)
        self.assertEqual(errors, [])
        self.assertTrue(manager.stopped)
        self.assertTrue(capture.is_closed)

    def test_frame_result_waits_for_roi_and_uses_the_new_roi(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingRoiManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.block_roi = False

            def latest_snapshot(self):
                if self.block_roi:
                    entered.set()
                    release.wait(timeout=2)
                return super().latest_snapshot()

        manager = BlockingRoiManager()
        window = self._window_for_roi_tests()
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        manager.block_roi = True
        roi_result = []
        frame_result = []

        def run_roi():
            roi_result.append(capture.set_roi({"width": 100, "height": 100}))

        def run_frame():
            frame_result.append(capture.frame_result(for_ocr=True))

        roi_thread = threading.Thread(target=run_roi)
        roi_thread.start()
        self.assertTrue(entered.wait(timeout=2))
        frame_thread = threading.Thread(target=run_frame)
        frame_thread.start()
        time.sleep(0.05)
        self.assertTrue(frame_thread.is_alive(), "frame read must wait for ROI")
        manager.block_roi = False
        release.set()
        roi_thread.join(timeout=3)
        frame_thread.join(timeout=3)
        capture.shutdown()
        self.assertEqual(len(roi_result), 1)
        self.assertEqual(len(frame_result), 1)
        self.assertFalse(frame_result[0]["paused"])
        self.assertEqual(frame_result[0]["status"]["roi"], {"width": 100, "height": 100})

    def test_capture_api_rejects_invalid_hwnd(self):
        manager = FakeCaptureManager()
        self._install_capture_service(manager, [])
        before = self.state_file.read_bytes()
        status, _, body = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x9999},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["code"], "target_window_invalid")
        self.assertIsNone(manager.selected)
        self.assertFalse(service._capture_service.is_switching)
        self.assertEqual(self.state_file.read_bytes(), before)

    def test_capture_status_reports_window_identity_failure(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        status, _, _ = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234, "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        manager.latest_error = TargetWindowError("identity changed")
        status, _, body = self._request(
            "GET", "/api/capture", **self._authorized_headers()
        )
        self.assertEqual(status, 200)
        result = json.loads(body)["capture"]
        self.assertTrue(result["paused"])
        self.assertEqual(result["code"], "target_window_invalid")
        manager.snapshot = FakeCaptureSnapshot(width=100, height=100, is_black=True)
        manager.latest_error = None
        manager.ocr_error = BlackFrameError("black")
        state_before = self.state_file.read_bytes()
        status, _, body = self._request(
            "POST",
            "/api/ocr",
            body={"boxes": [
                {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
                for index in range(4)
            ]},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["code"], "black_frame")
        self.assertEqual(self.state_file.read_bytes(), state_before)

    def test_window_failure_does_not_fallback_to_desktop(self):
        manager = FakeCaptureManager()
        manager.latest_error = TargetWindowError("window closed")
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        with mock.patch.object(service, "capture_screen") as screen:
            status, _, body = self._request(
                "POST",
                "/api/capture",
                body={"mode": "window", "hwnd": 0x1234, "roi": {"width": 100, "height": 100}},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(body)["code"], "target_window_invalid")
            screen.assert_not_called()

    def test_window_screen_and_ocr_use_the_same_frame(self):
        manager = FakeCaptureManager()
        manager.snapshot = FakeCaptureSnapshot(sequence=7)
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        status, _, _ = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234, "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        boxes = [
            {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
            for index in range(4)
        ]
        with (
            mock.patch.object(service, "capture_screen") as screen,
            mock.patch.object(service.ImageOps, "autocontrast", side_effect=lambda image: image),
            mock.patch.object(service, "ocr_text", return_value="25000"),
        ):
            status, _, body = self._request(
                "GET", "/api/screen", **self._authorized_headers()
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["frame_sequence"], 7)
            status, _, body = self._request(
                "POST",
                "/api/ocr",
                body={"boxes": boxes, "minimize": False},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["frame_sequence"], 7)
            screen.assert_not_called()

    def test_window_ocr_pause_preserves_state_scores(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        status, _, _ = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234, "roi": {"width": 100, "height": 100}},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        before = self.state_file.read_bytes()
        boxes = [
            {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
            for index in range(4)
        ]
        for error in (
            WindowMinimizedError("minimized"),
            BlackFrameError("black"),
            StaleFrameError("stale"),
            WindowSizeChangedError("size"),
            TargetWindowError("closed"),
        ):
            manager.ocr_error = error
            status, _, body = self._request(
                "POST",
                "/api/ocr",
                body={"boxes": boxes},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 200)
            result = json.loads(body)
            self.assertTrue(result["paused"])
            self.assertEqual(result["scores"], [None, None, None, None])
            self.assertEqual(self.state_file.read_bytes(), before)

    def test_window_roi_uncalibrated_pauses_ocr(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        status, _, _ = self._request(
            "POST",
            "/api/capture",
            body={"mode": "window", "hwnd": 0x1234},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        status, _, body = self._request(
            "GET", "/api/capture", **self._authorized_headers()
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["capture"]["code"], "calibration_required")
        status, _, body = self._request(
            "POST",
            "/api/ocr",
            body={"boxes": [
                {"x": index * 10, "y": 0, "w": 10, "h": 10, "rotate": 0}
                for index in range(4)
            ]},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["code"], "calibration_required")
        self.assertEqual(json.loads(body)["scores"], [None, None, None, None])

    def test_cross_site_and_options_requests_get_no_cors_access(self):
        self.state_file.write_text(json.dumps(service.DEFAULT_STATE), encoding="utf-8")
        original_state = self.state_file.read_bytes()
        status, headers, _ = self._request(
            "POST",
            "/api/state",
            token=self.token,
            origin="https://attacker.example",
            body={"event": "forbidden"},
        )
        self.assertEqual(status, 403)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        status, headers, _ = self._request(
            "OPTIONS",
            "/api/state",
            origin="https://attacker.example",
        )
        self.assertEqual(status, 405)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(self.state_file.read_bytes(), original_state)

    def test_token_changes_after_server_restart_and_is_not_in_url_or_logs(self):
        old_token = self.token
        self._stop_server()
        self.token = "rotated-process-token"
        service.API_TOKEN = self.token
        self._start_server()
        status, _, _ = self._request(
            "GET", "/api/state", token=old_token, origin=self.origin
        )
        self.assertEqual(status, 401)
        status, headers, body = self._request("GET", "/director.html")
        self.assertEqual(status, 200)
        self.assertNotIn(self.token, "/director.html")
        self.assertNotIn(self.token, str(headers))
        self.assertIn(self.token.encode("ascii"), body)

    def test_static_allowlist_serves_public_files_and_blocks_private_paths(self):
        for route in service.STATIC_FILES:
            status, _, _ = self._request("GET", route)
            self.assertEqual(status, 200, route)

        for route in (
            "/data/broadcast-state.json",
            "/data/broadcast-screen.png",
            "/data/paipu-cache/synthetic-cache.json",
            "/tools/broadcast_server.py",
            "/.git/config",
            "/tests/test_broadcast_server.py",
            "/README.md",
            "/assets/",
            "/assets/tiles/",
        ):
            status, _, _ = self._request("GET", route)
            self.assertEqual(status, 404, route)

    def test_traversal_encoded_paths_and_backslashes_are_rejected(self):
        for route in (
            "/../data/broadcast-state.json",
            "/%2e%2e/data/broadcast-state.json",
            "/%252e%252e/data/broadcast-state.json",
            "/assets%2f..%2fdata%2fbroadcast-state.json",
            "/assets\\..\\data\\broadcast-state.json",
        ):
            status, _, _ = self._request("GET", route)
            self.assertEqual(status, 404, route)

    def test_symlink_to_private_file_is_rejected(self):
        public_avatar = self.root / "assets" / "archive" / "players" / "t1p1.svg"
        original_lstat = Path.lstat

        def fake_lstat(path):
            if path == public_avatar:
                return types.SimpleNamespace(
                    st_mode=stat.S_IFLNK,
                    st_file_attributes=0,
                )
            return original_lstat(path)

        with mock.patch.object(Path, "lstat", fake_lstat):
            status, _, _ = self._request("GET", "/assets/archive/players/t1p1.svg")
        self.assertEqual(status, 404)

    def test_invalid_state_and_local_avatar_paths_are_rejected(self):
        before = self.state_file.read_bytes() if self.state_file.exists() else None
        invalid = copy.deepcopy(service.DEFAULT_STATE)
        invalid["players"][0]["avatar"] = "../../data/broadcast-state.json"
        status, _, body = self._request(
            "POST", "/api/state", body=invalid, **self._authorized_headers()
        )
        self.assertEqual(status, 400)
        self.assertIn("头像", json.loads(body)["error"])
        if before is None:
            self.assertFalse(self.state_file.exists())
        else:
            self.assertEqual(self.state_file.read_bytes(), before)

    def test_legacy_state_fills_only_known_optional_fields_in_memory(self):
        legacy = {
            "players": [
                {"seat": seat, "score": 25000}
                for seat in ("东", "南", "西", "北")
            ]
        }
        original = json.dumps(legacy, ensure_ascii=False).encode("utf-8")
        self.state_file.write_bytes(original)

        normalized = service.read_state()

        for key, value in service.DEFAULT_STATE.items():
            if key != "players":
                self.assertEqual(normalized[key], value)
        for index, player in enumerate(normalized["players"]):
            self.assertEqual(
                player,
                {**service.DEFAULT_STATE["players"][index], "score": 25000},
            )
        self.assertEqual(self.state_file.read_bytes(), original)

    def test_legacy_state_post_preserves_existing_capture_config(self):
        capture = {
            "mode": "window",
            "window": {
                "title": "Synthetic Game",
                "pid": 5678,
                "process_name": "mahjong.exe",
                "process_path": r"C:\Synthetic\mahjong.exe",
                "window_class": "Game",
                "process_created": 123456,
            },
            "roi": {"width": 100, "height": 100},
        }
        saved = copy.deepcopy(service.DEFAULT_STATE)
        saved["capture"] = capture
        self.state_file.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        payload = copy.deepcopy(service.DEFAULT_STATE)
        payload.pop("capture")
        payload["event"] = "Legacy post"
        status, _, body = self._request(
            "POST",
            "/api/state",
            body=payload,
            **self._authorized_headers(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["state"]["capture"], capture)
        self.assertEqual(
            json.loads(self.state_file.read_text(encoding="utf-8"))["capture"],
            capture,
        )

    def test_missing_state_file_returns_defaults_without_creating_file(self):
        self.state_file.unlink()

        status, _, body = self._request(
            "GET", "/api/state", **self._authorized_headers()
        )

        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), service.DEFAULT_STATE)
        self.assertFalse(self.state_file.exists())

    def test_invalid_disk_states_fail_closed_without_replacing_original(self):
        invalid_documents = (
            b'{"players":',
            json.dumps([]).encode("utf-8"),
            json.dumps({**service.DEFAULT_STATE, "event": 7}).encode("utf-8"),
            json.dumps({"players": "not-a-list"}).encode("utf-8"),
            json.dumps({"players": [None] * 4}).encode("utf-8"),
            json.dumps({**service.DEFAULT_STATE, "future": "keep-me"}).encode("utf-8"),
            json.dumps({**service.DEFAULT_STATE, "ocr_boxes": [{"x": "bad"}]}).encode("utf-8"),
        )
        for original in invalid_documents:
            with self.subTest(original=original[:40]):
                self.state_file.write_bytes(original)
                status, _, _ = self._request(
                    "GET", "/api/state", **self._authorized_headers()
                )
                self.assertEqual(status, 500)
                status, _, _ = self._request(
                    "POST",
                    "/api/state",
                    body=copy.deepcopy(service.DEFAULT_STATE),
                    **self._authorized_headers(),
                )
                self.assertEqual(status, 500)
                self.assertEqual(self.state_file.read_bytes(), original)

    def test_corrupt_or_invalid_capture_state_never_falls_back_to_desktop(self):
        documents = (
            b'{"players":',
            json.dumps({**service.DEFAULT_STATE, "capture": {"mode": "not-a-mode"}}).encode("utf-8"),
            json.dumps({**service.DEFAULT_STATE, "capture": {"mode": "window", "hwnd": "bad"}}).encode("utf-8"),
        )
        for original in documents:
            with self.subTest(original=original[:50]):
                self.state_file.write_bytes(original)
                with mock.patch.object(service, "capture_screen") as screen:
                    status, _, _ = self._request(
                        "GET", "/api/screen", **self._authorized_headers()
                    )
                    self.assertEqual(status, 500)
                    status, _, _ = self._request(
                        "POST",
                        "/api/ocr",
                        body={"boxes": [
                            {"x": 0, "y": 0, "w": 10, "h": 10, "rotate": 0}
                            for _ in range(4)
                        ]},
                        **self._authorized_headers(),
                    )
                    self.assertEqual(status, 500)
                    screen.assert_not_called()
                self.assertEqual(self.state_file.read_bytes(), original)

    def test_window_selection_rejects_incomplete_identity(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=None,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        with mock.patch.object(service, "capture_screen") as screen:
            status, _, body = self._request(
                "POST",
                "/api/capture",
                body={"mode": "window", "hwnd": 0x1234},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["code"], "window_identity_incomplete")
            screen.assert_not_called()
        self.assertIsNone(manager.selected)

    def test_switching_window_mode_is_fail_closed_and_serialized(self):
        events = []
        entered = threading.Event()
        release = threading.Event()

        class LoggingManager(FakeCaptureManager):
            def __init__(self, number):
                super().__init__()
                self.number = number
                events.append(("create", number))

            def select_window(self, info):
                if self.number == 1:
                    entered.set()
                    release.wait(timeout=2)
                return super().select_window(info)

            def stop(self):
                events.append(("stop", self.number))
                super().stop()

        managers = []
        def factory():
            manager = LoggingManager(len(managers) + 1)
            managers.append(manager)
            return manager

        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        first = service.CaptureService(manager_factory=factory, window_enumerator=lambda: [window])
        result = []
        worker = threading.Thread(target=lambda: result.append(first.select_window(0x1234)))
        worker.start()
        self.assertTrue(entered.wait(timeout=2))
        status = first.frame_result(for_ocr=True)
        self.assertTrue(status["paused"])
        self.assertEqual(status["status"]["code"], "capture_switching")

        second_started = threading.Event()
        second_result = []
        second = threading.Thread(
            target=lambda: (
                second_started.set(),
                second_result.append(first.select_window(0x1234)),
            )
        )
        second.start()
        self.assertTrue(second_started.wait(timeout=2))
        # The second request contends for the switch lock while manager 1 is
        # still starting. No second manager may be created yet.
        self.assertEqual(len(managers), 1)
        release.set()
        worker.join(timeout=3)
        second.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(len(result), 1)
        self.assertEqual(len(second_result), 1)
        self.assertIs(first._manager, managers[1])
        self.assertIn(("stop", 1), events)
        self.assertLess(events.index(("stop", 1)), events.index(("create", 2)))
        first.shutdown()

    def test_state_post_does_not_wait_for_wgc_first_frame_wait(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingManager(FakeCaptureManager):
            def select_window(self, info):
                entered.set()
                release.wait(timeout=2)
                return super().select_window(info)

        manager = BlockingManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        switch_result = []
        worker = threading.Thread(
            target=lambda: switch_result.append(
                self._request(
                    "POST",
                    "/api/capture",
                    body={"mode": "window", "hwnd": 0x1234},
                    **self._authorized_headers(),
                )
            )
        )
        worker.start()
        self.assertTrue(entered.wait(timeout=2))
        started = time.monotonic()
        status, _, body = self._request(
            "POST",
            "/api/state",
            body=copy.deepcopy(service.DEFAULT_STATE),
            **self._authorized_headers(),
        )
        elapsed = time.monotonic() - started
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(body)["code"], "capture_switching")
        self.assertLess(elapsed, 1.0)

        started = time.monotonic()
        screen_status, _, screen_body = self._request(
            "GET", "/api/screen", **self._authorized_headers()
        )
        self.assertEqual(screen_status, 503)
        self.assertEqual(json.loads(screen_body)["code"], "capture_switching")
        self.assertLess(time.monotonic() - started, 1.0)

        started = time.monotonic()
        ocr_status, _, ocr_body = self._request(
            "POST",
            "/api/ocr",
            body={"boxes": service.DEFAULT_STATE["ocr_boxes"], "minimize": False},
            **self._authorized_headers(),
        )
        self.assertEqual(ocr_status, 200)
        ocr_payload = json.loads(ocr_body)
        self.assertTrue(ocr_payload["paused"])
        self.assertEqual(ocr_payload["code"], "capture_switching")
        self.assertEqual(ocr_payload["scores"], [None, None, None, None])
        self.assertLess(time.monotonic() - started, 1.0)

        release.set()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(switch_result), 1)
        self.assertEqual(switch_result[0][0], 200)

    def test_window_and_desktop_switches_are_serialized(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingManager(FakeCaptureManager):
            def select_window(self, info):
                entered.set()
                release.wait(timeout=2)
                return super().select_window(info)

        manager = BlockingManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        errors = []

        def select_window():
            try:
                capture.select_window(0x1234)
            except Exception as exc:
                errors.append(exc)

        def select_desktop():
            try:
                capture.set_desktop()
            except Exception as exc:
                errors.append(exc)

        window_thread = threading.Thread(target=select_window)
        window_thread.start()
        self.assertTrue(entered.wait(timeout=2))
        desktop_thread = threading.Thread(target=select_desktop)
        desktop_thread.start()
        time.sleep(0.05)
        self.assertTrue(desktop_thread.is_alive(), "desktop switch must wait for switch lock")
        release.set()
        window_thread.join(timeout=3)
        desktop_thread.join(timeout=3)
        self.assertFalse(window_thread.is_alive())
        self.assertFalse(desktop_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(capture.mode, "desktop")
        capture.shutdown()

    def test_state_post_requires_complete_object_and_empty_object_resets(self):
        original = json.dumps(service.DEFAULT_STATE, ensure_ascii=False).encode("utf-8")
        self.state_file.write_bytes(original)

        status, _, _ = self._request(
            "POST",
            "/api/state",
            body={"event": "partial"},
            **self._authorized_headers(),
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.state_file.read_bytes(), original)

        incomplete_player = copy.deepcopy(service.DEFAULT_STATE)
        incomplete_player["players"][0].pop("name")
        status, _, _ = self._request(
            "POST",
            "/api/state",
            body=incomplete_player,
            **self._authorized_headers(),
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.state_file.read_bytes(), original)

        complete = copy.deepcopy(service.DEFAULT_STATE)
        complete["event"] = "Synthetic event"
        status, _, body = self._request(
            "POST", "/api/state", body=complete, **self._authorized_headers()
        )
        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(json.loads(body)["state"], complete)
        self._assert_no_temporary_file(self.state_file)

        status, _, body = self._request(
            "POST", "/api/state", body={}, **self._authorized_headers()
        )
        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(json.loads(body)["state"], service.DEFAULT_STATE)
        self._assert_no_temporary_file(self.state_file)

    def test_explicit_empty_post_resets_corrupt_state(self):
        self.state_file.write_bytes(b"{broken synthetic JSON")

        status, _, body = self._request(
            "POST", "/api/state", body={}, **self._authorized_headers()
        )

        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(json.loads(body)["state"], service.DEFAULT_STATE)
        self.assertEqual(
            json.loads(self.state_file.read_text(encoding="utf-8")),
            service.DEFAULT_STATE,
        )
        self._assert_no_temporary_file(self.state_file)

    def test_non_finite_json_constant_is_rejected_without_state_change(self):
        original = self.state_file.read_bytes()
        invalid = copy.deepcopy(service.DEFAULT_STATE)
        invalid["players"][0]["score"] = float("nan")

        status, _, body = self._request(
            "POST", "/api/state", body=invalid, **self._authorized_headers()
        )

        self.assertEqual(status, 400, body.decode("utf-8"))
        self.assertEqual(self.state_file.read_bytes(), original)

    def test_atomic_state_write_failure_preserves_original_and_cleans_temp(self):
        original = json.dumps(service.DEFAULT_STATE, ensure_ascii=False).encode("utf-8")
        self.state_file.write_bytes(original)
        replacement = copy.deepcopy(service.DEFAULT_STATE)
        replacement["event"] = "Must not persist"

        for failing_operation in ("fsync", "replace"):
            with self.subTest(operation=failing_operation):
                if failing_operation == "fsync":
                    patcher = mock.patch.object(service.os, "fsync", side_effect=OSError("disk"))
                else:
                    patcher = mock.patch.object(service.os, "replace", side_effect=OSError("locked"))
                with patcher:
                    status, _, body = self._request(
                        "POST",
                        "/api/state",
                        body=replacement,
                        **self._authorized_headers(),
                    )
                self.assertEqual(status, 500, body.decode("utf-8"))
                self.assertEqual(self.state_file.read_bytes(), original)
                self._assert_no_temporary_file(self.state_file)

    def test_atomic_writer_cleans_temp_after_write_failure(self):
        self.state_file.write_bytes(b"old synthetic content")

        def fail_after_partial_temp_write(temporary_file):
            temporary_file.write(b"partial synthetic content")
            raise OSError("simulated temporary write failure")

        with self.assertRaises(service.StatePersistenceError):
            service._atomic_replace(self.state_file, fail_after_partial_temp_write)

        self.assertEqual(self.state_file.read_bytes(), b"old synthetic content")
        self._assert_no_temporary_file(self.state_file)

    def test_screenshot_atomic_write_and_failure_use_only_temp_path(self):
        class ImageWithPayload(FakeImage):
            def __init__(self, payload):
                self.payload = payload

            def save(self, target, format=None):
                target.write(self.payload)

        class FailingImage(ImageWithPayload):
            def save(self, target, format=None):
                target.write(self.payload)
                raise OSError("simulated image write failure")

        self.screen_file.write_bytes(b"old synthetic png")
        with mock.patch.object(
            service.ImageGrab, "grab", return_value=ImageWithPayload(b"new synthetic png"), create=True
        ):
            service.capture_screen(minimize_director=False)
        self.assertEqual(self.screen_file.read_bytes(), b"new synthetic png")
        self._assert_no_temporary_file(self.screen_file)

        for operation in ("write", "fsync", "replace"):
            with self.subTest(operation=operation):
                self.screen_file.write_bytes(b"preserve synthetic png")
                if operation == "write":
                    image = FailingImage(b"partial png")
                else:
                    image = ImageWithPayload(b"replacement png")
                    function = "fsync" if operation == "fsync" else "replace"
                with contextlib.ExitStack() as stack:
                    stack.enter_context(
                        mock.patch.object(service, "_director_windows", return_value=[])
                    )
                    stack.enter_context(
                        mock.patch.object(
                            service.ImageGrab, "grab", return_value=image, create=True
                        )
                    )
                    if operation != "write":
                        stack.enter_context(
                            mock.patch.object(
                                service.os,
                                function,
                                side_effect=OSError("simulated failure"),
                            )
                        )
                    status, _, body = self._request(
                        "POST", "/api/screen", **self._authorized_headers()
                    )
                self.assertEqual(status, 500, body.decode("utf-8"))
                self.assertEqual(self.screen_file.read_bytes(), b"preserve synthetic png")
                self._assert_no_temporary_file(self.screen_file)

    def test_concurrent_state_writes_leave_one_complete_document(self):
        barrier = threading.Barrier(3)
        errors = []

        def save(event):
            candidate = copy.deepcopy(service.DEFAULT_STATE)
            candidate["event"] = event
            barrier.wait()
            try:
                service.write_state(candidate)
            except Exception as exc:
                errors.append(exc)

        workers = [
            threading.Thread(target=save, args=("Synthetic A",)),
            threading.Thread(target=save, args=("Synthetic B",)),
        ]
        for worker in workers:
            worker.start()
        barrier.wait()
        for worker in workers:
            worker.join(timeout=5)

        self.assertFalse(errors)
        final_state = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertIn(final_state["event"], {"Synthetic A", "Synthetic B"})
        self.assertEqual(final_state["players"], service.DEFAULT_STATE["players"])
        self.assertEqual(len(final_state["players"]), 4)
        self._assert_no_temporary_file(self.state_file)

    def test_concurrent_screenshot_writes_leave_complete_synthetic_image(self):
        class ImageWithPayload(FakeImage):
            def __init__(self, payload):
                self.payload = payload

            def save(self, target, format=None):
                target.write(self.payload)

        image_lock = threading.Lock()
        images = iter((ImageWithPayload(b"synthetic A"), ImageWithPayload(b"synthetic B")))
        errors = []

        def grab(**_kwargs):
            with image_lock:
                return next(images)

        def capture():
            try:
                service.capture_screen(minimize_director=False)
            except Exception as exc:
                errors.append(exc)

        with mock.patch.object(service.ImageGrab, "grab", side_effect=grab, create=True):
            workers = [threading.Thread(target=capture) for _ in range(2)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=5)

        self.assertFalse(errors)
        self.assertIn(self.screen_file.read_bytes(), {b"synthetic A", b"synthetic B"})
        self._assert_no_temporary_file(self.screen_file)

    def test_browser_scripts_use_local_token_and_do_not_poll_from_static_host(self):
        script = r"""
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const root = process.argv[1];
const director = fs.readFileSync(path.join(root, 'assets/js/director.js'), 'utf8');
const broadcast = fs.readFileSync(path.join(root, 'assets/js/broadcast.js'), 'utf8');
async function run(source, local) {
  let fetchCount = 0;
  let intervalCount = 0;
  let requestHeaders = null;
  const elements = {};
  function element(id) {
    if (!elements[id]) elements[id] = {
      value: '', disabled: false, textContent: '', className: '',
      classList: { contains() { return true; } },
      addEventListener() {}, setAttribute() {}
    };
    return elements[id];
  }
  const badgeText = { nodeType: 3, nodeValue: 'LIVE' };
  const badge = { childNodes: [badgeText], setAttribute() {}, appendChild(node) { this.childNodes.push(node); } };
  const document = {
    addEventListener() {},
    querySelector(selector) {
      if (selector === 'meta[name="director-local-mode"]') return local ? { getAttribute: () => '1' } : null;
      if (selector === 'meta[name="director-api-token"]') return local ? { getAttribute: () => 'test-page-token' } : null;
      if (selector === '.live-pill') return badge;
      if (selector[0] === '#') return element(selector.slice(1));
      return null;
    },
    querySelectorAll() { return []; },
    getElementById(id) { return element(id); },
    createTextNode(value) { return { nodeType: 3, nodeValue: value }; }
  };
  const fetch = async (_url, options) => {
    fetchCount++;
    requestHeaders = options.headers;
    return {
      ok: true, status: 200,
      text: async () => JSON.stringify({
        event: 'Synthetic', players: [], ocr_boxes: []
      })
    };
  };
  const context = {
    document, fetch, URL, Number, Math, Array, Object, String, Date, JSON,
    setInterval() { intervalCount++; return 1; },
    clearInterval() {},
    window: { addEventListener() {} },
    confirm() { return true; }
  };
  vm.runInNewContext(source, context);
  await new Promise(resolve => setTimeout(resolve, 20));
  return { fetchCount, intervalCount, requestHeaders, status: element('status').textContent, badge: badgeText.nodeValue };
}
(async () => {
  const localDirector = await run(director, true);
  if (localDirector.fetchCount !== 1 || localDirector.requestHeaders['X-Director-Token'] !== 'test-page-token' ||
      localDirector.status !== '已连接导播服务') throw new Error('local director mode failed: ' + JSON.stringify(localDirector));
  const staticDirector = await run(director, false);
  if (staticDirector.fetchCount !== 0 || !staticDirector.status.includes('静态托管')) throw new Error('static director attempted local API');
  const localBroadcast = await run(broadcast, true);
  if (localBroadcast.fetchCount !== 1 || localBroadcast.requestHeaders['X-Director-Token'] !== 'test-page-token' ||
      localBroadcast.badge !== 'LIVE') throw new Error('local broadcast mode did not authenticate and poll');
  const staticBroadcast = await run(broadcast, false);
  if (staticBroadcast.fetchCount !== 0 || staticBroadcast.intervalCount !== 0) throw new Error('static broadcast attempted local API polling');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        self._node_test(script)


    def test_capture_null_and_incomplete_window_config_are_rejected(self):
        with self.assertRaises(ValueError):
            service._validate_capture_config(None)
        with self.assertRaises(ValueError):
            service._validate_capture_config({"mode": "window"})
        original = self.state_file.read_text(encoding="utf-8")
        payload = copy.deepcopy(service.DEFAULT_STATE)
        payload["capture"] = None
        status, _, body = self._request(
            "POST",
            "/api/state",
            body=payload,
            **self._authorized_headers(),
        )
        self.assertEqual(status, 400)
        self.assertIn("capture", json.loads(body)["error"])
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), original)

    def test_window_identity_process_created_must_be_positive(self):
        manager = FakeCaptureManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=0,
            minimized=False,
        )
        self._install_capture_service(manager, [window])
        with mock.patch.object(service, "capture_screen") as screen:
            status, _, body = self._request(
                "POST",
                "/api/capture",
                body={"mode": "window", "hwnd": 0x1234},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["code"], "window_identity_incomplete")
            screen.assert_not_called()

    def test_old_stop_failure_prevents_new_manager_and_fails_closed(self):
        class FailingManager(FakeCaptureManager):
            def __init__(self, number):
                super().__init__()
                self.number = number
                self.fail_stop = False
                self.stop_calls = 0

            def stop(self):
                self.stop_calls += 1
                if self.fail_stop:
                    raise RuntimeError("synthetic stop failure")
                super().stop()

        managers = []
        def factory():
            manager = FailingManager(len(managers) + 1)
            managers.append(manager)
            return manager

        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = service.CaptureService(
            manager_factory=factory,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        first = managers[0]
        first.fail_stop = True
        with self.assertRaises(service.CaptureServiceError) as cm:
            capture.select_window(0x1234)
        self.assertEqual(cm.exception.code, "capture_stop_failed")
        self.assertEqual(len(managers), 1)
        self.assertIs(capture._manager, first)
        self.assertFalse(capture.is_switching)
        status = capture.frame_result(for_ocr=True)
        self.assertTrue(status["paused"])
        self.assertEqual(status["status"]["code"], "capture_stop_failed")
        with self.assertRaises(service.CaptureServiceError):
            capture.frame_result(for_ocr=False)
        first.fail_stop = False
        capture.select_window(0x1234)
        self.assertEqual(len(managers), 2)
        self.assertIs(capture._manager, managers[1])
        capture.shutdown()

    def test_new_manager_start_failure_cleans_up_without_desktop_fallback(self):
        class StartFailManager(FakeCaptureManager):
            def select_window(self, info):
                raise RuntimeError("synthetic start failure")

        manager = StartFailManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        with mock.patch.object(service, "capture_screen") as screen:
            with self.assertRaises(service.CaptureServiceError):
                capture.select_window(0x1234)
            self.assertTrue(manager.stopped)
            self.assertIsNone(capture._manager)
            status = capture.frame_result(for_ocr=True)
            self.assertTrue(status["paused"])
            self.assertIsNone(status["snapshot"])
            with self.assertRaises(service.CaptureServiceError):
                capture.frame_result(for_ocr=False)
            screen.assert_not_called()

    def test_shutdown_stop_failure_keeps_old_service_closed(self):
        class FailingStopManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.fail_stop = False

            def stop(self):
                if self.fail_stop:
                    raise RuntimeError("synthetic shutdown stop failure")
                super().stop()

        manager = FailingStopManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234)
        manager.fail_stop = True
        with self.assertRaises(service.CaptureServiceError) as cm:
            capture.shutdown()
        self.assertEqual(cm.exception.code, "capture_stop_failed")
        self.assertTrue(capture.is_closed)
        status = capture.frame_result(for_ocr=True)
        self.assertTrue(status["paused"])
        self.assertIsNone(status["snapshot"])
        with self.assertRaises(service.CaptureServiceError):
            capture.frame_result(for_ocr=False)
        manager.fail_stop = False
        capture.shutdown()
        self.assertTrue(manager.stopped)

    def test_old_service_reference_after_shutdown_cannot_capture_or_ocr(self):
        calls = []
        entered = threading.Event()
        release = threading.Event()
        errors = []

        def screen_capture(**_kwargs):
            calls.append("screen")
            entered.set()
            self.assertTrue(release.wait(timeout=2))
            return FakeImage()

        old = service.CaptureService(screen_capture=screen_capture)

        def worker():
            try:
                old.frame_result(for_ocr=False)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(entered.wait(timeout=2))

        shutdown_errors = []
        shutdown_thread = threading.Thread(
            target=lambda: shutdown_errors.append(old.shutdown())
        )
        shutdown_thread.start()
        time.sleep(0.05)
        self.assertTrue(shutdown_thread.is_alive(), "shutdown must wait for in-flight capture")
        release.set()
        thread.join(timeout=3)
        shutdown_thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(shutdown_thread.is_alive())
        self.assertEqual(shutdown_errors, [None])
        self.assertEqual(errors, [])
        self.assertEqual(calls, ["screen"])
        self.assertTrue(old.is_closed)

        with self.assertRaises(service.CaptureServiceError) as cm:
            old.frame_result(for_ocr=False)
        self.assertEqual(cm.exception.code, "capture_closed")
        self.assertEqual(calls, ["screen"], "closed service must not start another capture")
        status = old.frame_result(for_ocr=True)
        self.assertTrue(status["paused"])
        self.assertIsNone(status["snapshot"])

    def test_old_window_service_after_shutdown_does_not_call_manager(self):
        class RecordingManager(FakeCaptureManager):
            def __init__(self):
                super().__init__()
                self.ocr_calls = 0
                self.latest_calls = 0

            def latest_snapshot(self):
                self.latest_calls += 1
                return super().latest_snapshot()

            def ocr_snapshot(self, expected_size):
                self.ocr_calls += 1
                return super().ocr_snapshot(expected_size)

        manager = RecordingManager()
        window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Game",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="Game",
            process_created=123456,
            minimized=False,
        )
        capture = service.CaptureService(
            manager_factory=lambda: manager,
            window_enumerator=lambda: [window],
        )
        capture.select_window(0x1234, roi={"width": 100, "height": 100})
        baseline_latest = manager.latest_calls
        capture.shutdown()
        status = capture.frame_result(for_ocr=True)
        self.assertTrue(status["paused"])
        self.assertIsNone(status["snapshot"])
        self.assertEqual(manager.ocr_calls, 0)
        with self.assertRaises(service.CaptureServiceError):
            capture.frame_result(for_ocr=False)
        self.assertEqual(manager.latest_calls, baseline_latest)


    def test_legacy_round_fields_are_ignored_without_resetting_state(self):
        state = copy.deepcopy(service.DEFAULT_STATE)
        state["event"] = "保留的赛事"
        state["players"][0]["name"] = "保留的选手"
        state["round"] = "东1局"
        state["round_locked"] = True
        state["round_epoch"] = 4
        state["round_auto"] = "东1局"
        state["round_auto_apply"] = True
        state["round_roi"] = {
            "x": 100, "y": 100, "w": 300, "h": 80, "rotate": 0,
            "frame_width": 1920, "frame_height": 1080,
        }
        state["round_honba_roi"] = state["round_roi"]
        service.STATE_FILE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        loaded = service.read_state()
        self.assertEqual(loaded["event"], "保留的赛事")
        self.assertEqual(loaded["players"][0]["name"], "保留的选手")
        for key in ("round", "round_locked", "round_epoch", "round_auto",
                    "round_auto_apply", "round_roi", "round_honba_roi"):
            self.assertNotIn(key, loaded)
        payload = copy.deepcopy(loaded)
        payload["round"] = "南2局"
        payload["round_locked"] = False
        payload["round_epoch"] = 999
        status, _, body = self._request(
            "POST", "/api/state", body=payload, **self._authorized_headers()
        )
        self.assertEqual(status, 200)
        result = json.loads(body)["state"]
        self.assertNotIn("round", result)
        self.assertEqual(result["event"], "保留的赛事")
        self.assertEqual(result["players"][0]["name"], "保留的选手")

    def test_round_context_endpoints_are_removed(self):
        for path in ("/api/context", "/api/ocr-context"):
            status, _, _ = self._request(
                "POST", path,
                body={"action": "set_manual", "round": "东2局0本场"},
                **self._authorized_headers(),
            )
            self.assertEqual(status, 404)
        status, _, _ = self._request(
            "GET", "/api/context", **self._authorized_headers()
        )
        self.assertEqual(status, 404)

class FakeWindowApi:
    def __init__(self, windows):
        self.windows = list(windows)

    def enumerate_windows(self):
        return list(self.windows)

    def get_window_info(self, hwnd):
        return next((window for window in self.windows if window.hwnd == hwnd), None)


class FakeCaptureControl:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeWindowCapture:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.handlers = {}
        self.control = FakeCaptureControl()

    def event(self, callback):
        self.handlers[callback.__name__] = callback
        return callback

    def start_free_threaded(self):
        return self.control


class FakeWgcFrame:
    def __init__(self, width=2560, height=1600, is_black=False):
        self.width = width
        self.height = height
        self.is_black = is_black
        self.frame_buffer = object()


class FakeCapturedImage:
    def __init__(self, width, height):
        self.width = width
        self.height = height


class WindowCaptureManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.window = WindowInfo(
            hwnd=0x1234,
            title="Synthetic Mahjong",
            pid=5678,
            process_name="mahjong.exe",
            process_path=r"C:\Synthetic\mahjong.exe",
            window_class="SyntheticGameWindow",
            process_created=123456,
            minimized=False,
        )
        self.window_api = FakeWindowApi([self.window])
        self.captures = []
        self.clock_value = [10.0]

        def capture_factory(**kwargs):
            capture = FakeWindowCapture(**kwargs)
            self.captures.append(capture)
            return capture

        def frame_converter(frame):
            return (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                f"synthetic-{frame.width}x{frame.height}",
                frame.is_black,
            )

        self.manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=capture_factory,
            frame_converter=frame_converter,
            stale_after=5.0,
            monitor_interval=None,
            clock=lambda: self.clock_value[0],
        )

    def tearDown(self):
        try:
            self.manager.stop()
        except WindowCaptureError:
            # UNCONFIRMED is intentionally non-retryable; clear only the
            # synthetic test objects so one failing test cannot poison others.
            with self.manager._lock:
                self.manager._capture = None
                self.manager._control = None
                self.manager._orphan_controls.clear()
                self.manager._orphan_captures.clear()
                self.manager._orphan_failures.clear()
                self.manager._orphan_generations.clear()
                self.manager._unreleased_captures.clear()
                self.manager._control_stop_states.clear()
        self.assertEqual(list(self.root.iterdir()), [])
        self.temp.cleanup()

    def _select_and_send_frame(self, frame=None):
        self.manager.select_window(self.window)
        if frame is None:
            frame = FakeWgcFrame()
        self.captures[-1].handlers["on_frame_arrived"](frame, None)

    def test_window_enumeration_preserves_duplicate_titles_and_identity(self):
        second = replace(self.window, hwnd=0x5678, pid=9876, process_path=r"C:\Other\mahjong.exe")
        rows = enumerate_windows(FakeWindowApi([second, self.window]))

        self.assertEqual([row.hwnd for row in rows], [self.window.hwnd, second.hwnd])
        self.assertEqual([row.pid for row in rows], [self.window.pid, second.pid])
        self.assertTrue(all(row.title == self.window.title for row in rows))

    def test_selection_revalidates_window_identity_before_starting_wgc(self):
        self.window_api.windows[0] = replace(self.window, pid=self.window.pid + 1)

        with self.assertRaises(TargetWindowError):
            self.manager.select_window(self.window)

        self.assertEqual(self.captures, [])

    def test_wgc_uses_selected_hwnd_and_keeps_latest_frame_in_memory(self):
        self._select_and_send_frame()

        snapshot = self.manager.latest_snapshot()
        self.assertEqual(self.captures[0].kwargs["window_hwnd"], self.window.hwnd)
        self.assertEqual((snapshot.width, snapshot.height), (2560, 1600))
        self.assertEqual(snapshot.sequence, 1)
        self.assertIs(self.manager.ocr_snapshot((2560, 1600)), snapshot)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_ocr_requires_calibration_and_rejects_black_or_changed_size(self):
        self._select_and_send_frame()

        with self.assertRaises(CalibrationRequiredError):
            self.manager.ocr_snapshot(None)
        with self.assertRaises(WindowSizeChangedError):
            self.manager.ocr_snapshot((1524, 924))

        self.captures[-1].handlers["on_frame_arrived"](
            FakeWgcFrame(is_black=True), None
        )
        with self.assertRaises(BlackFrameError):
            self.manager.ocr_snapshot((2560, 1600))

    def test_expected_size_mismatch_marks_frame_failure(self):
        self._select_and_send_frame()
        self.manager.set_expected_size((2560, 1600))
        self.captures[-1].handlers["on_frame_arrived"](
            FakeWgcFrame(width=1920, height=1080), None
        )
        with self.assertRaises(WindowSizeChangedError):
            self.manager.latest_snapshot()

    def test_minimized_window_requires_a_new_frame_after_restore(self):
        self._select_and_send_frame()
        self.window_api.windows[0] = replace(self.window, minimized=True)

        with self.assertRaises(WindowMinimizedError):
            self.manager.latest_snapshot()

        self.window_api.windows[0] = self.window
        with self.assertRaises(NoFrameError):
            self.manager.latest_snapshot()

        self.captures[-1].handlers["on_frame_arrived"](
            FakeWgcFrame(width=2560, height=1600), None
        )
        self.assertEqual(self.manager.latest_snapshot().sequence, 2)

    def test_stale_frame_is_not_returned_for_ocr(self):
        self._select_and_send_frame()
        self.clock_value[0] = 16.0

        with self.assertRaises(StaleFrameError):
            self.manager.ocr_snapshot((2560, 1600))

    def test_closed_or_replaced_window_invalidates_the_cached_frame(self):
        self._select_and_send_frame()
        self.window_api.windows[0] = replace(self.window, title="Replacement")

        with self.assertRaises(TargetWindowError):
            self.manager.latest_snapshot()

        self.assertIsNone(self.manager._snapshot)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_startup_close_callback_before_start_returns_is_not_lost(self):
        def capture_factory(**kwargs):
            capture = FakeWindowCapture(**kwargs)
            original_start = capture.start_free_threaded

            def start_free_threaded():
                control = original_start()
                capture.handlers["on_closed"]()
                return control

            capture.start_free_threaded = start_free_threaded
            self.captures.append(capture)
            return capture

        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=capture_factory,
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            with self.assertRaises(TargetWindowError):
                manager.select_window(self.window)
            self.assertTrue(self.captures[-1].control.stopped)
            self.assertIsNone(manager.selected_window)
        finally:
            manager.stop()

    def test_real_manager_retains_failed_control_until_stop_succeeds(self):
        self._select_and_send_frame()
        control = self.manager._control
        original_stop = control.stop
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise WindowCaptureError("synthetic control stop failure")

        control.stop = failing_stop
        with self.assertRaises(WindowCaptureError):
            self.manager.stop()
        self.assertIs(self.manager._control, control)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(
            self.manager._control_stop_state(control).status,
            self.manager._control_stop_state(control).UNCONFIRMED,
        )

        captures_before = len(self.captures)
        with self.assertRaises(WindowCaptureError):
            self.manager.select_window(self.window)
        self.assertEqual(len(self.captures), captures_before)
        self.assertEqual(len(attempts), 1)

        with self.assertRaises(WindowCaptureError):
            self.manager.stop()
        self.assertIs(self.manager._control, control)
        self.assertEqual(len(attempts), 1)

        # UNCONFIRMED is terminal: restoring the fake control's stop method
        # must not make the manager retry the third-party API.
        control.stop = original_stop
        with self.assertRaises(WindowCaptureError):
            self.manager.stop()
        self.assertEqual(len(attempts), 1)


    def test_stop_and_fail_capture_serialize_control_stop_without_resurrection(self):
        self._select_and_send_frame()
        control = self.manager._control
        entered = threading.Event()
        release = threading.Event()
        guard = threading.Lock()
        active = [0]
        max_active = [0]
        calls = []

        def controlled_stop():
            with guard:
                calls.append(1)
                active[0] += 1
                max_active[0] = max(max_active[0], active[0])
            entered.set()
            try:
                if not release.wait(2.0):
                    raise RuntimeError("controlled stop timed out")
            finally:
                with guard:
                    active[0] -= 1
            control.stopped = True

        control.stop = controlled_stop
        generation = self.manager._generation
        errors = []

        def run(action):
            try:
                action()
            except BaseException as exc:  # keeps thread failures visible
                errors.append(exc)

        stop_thread = threading.Thread(
            target=run, args=(self.manager.stop,), daemon=True
        )
        stop_thread.start()
        self.assertTrue(entered.wait(2.0))

        # Start the failure path only after stop owns the control lock. It
        # must record the failure and then wait for the same serialized stop
        # path instead of calling control.stop() concurrently.
        fail_thread = threading.Thread(
            target=run,
            args=(
                lambda: self.manager._fail_capture(
                    WindowCaptureError("synthetic failure"), generation
                ),
            ),
            daemon=True,
        )
        fail_thread.start()
        deadline = time.monotonic() + 2.0
        failed_while_stopping = False
        while time.monotonic() < deadline:
            with self.manager._lock:
                failed_while_stopping = self.manager._failure is not None
            if failed_while_stopping:
                break
            time.sleep(0.01)
        self.assertTrue(failed_while_stopping)

        release.set()
        stop_thread.join(timeout=3.0)
        fail_thread.join(timeout=3.0)
        self.assertFalse(stop_thread.is_alive())
        self.assertFalse(fail_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(max_active[0], 1)
        self.assertEqual(len(calls), 1)
        self.assertTrue(control.stopped)
        self.assertIsNone(self.manager._control)
        self.assertIsNone(self.manager._capture)

    def test_stop_retries_the_same_control_after_consecutive_failures(self):
        self._select_and_send_frame()
        control = self.manager._control
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise RuntimeError("synthetic stop failure")

        control.stop = failing_stop
        with self.assertRaises(WindowCaptureError):
            self.manager.stop()
        self.assertEqual(len(attempts), 1)
        state = self.manager._control_stop_state(control)
        self.assertEqual(state.status, state.UNCONFIRMED)
        self.assertIs(self.manager._control, control)

        for _ in range(2):
            with self.assertRaises(WindowCaptureError):
                self.manager.stop()
        self.assertEqual(len(attempts), 1)
        self.assertIs(self.manager._control, control)
        self.assertIs(self.manager._capture, self.captures[-1])

    def test_startup_failure_without_control_does_not_use_capture_control_fallback(self):
        class StartFailureCapture:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.handlers = {}

            @property
            def control(self):
                raise AssertionError("capture.control must not be probed")

            def event(self, callback):
                self.handlers[callback.__name__] = callback
                return callback

            def start_free_threaded(self):
                raise RuntimeError("synthetic start failure")

        capture = StartFailureCapture()
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: capture,
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            with self.assertRaises(WindowCaptureError):
                manager.select_window(self.window)
            self.assertIs(manager._capture, capture)
            self.assertIsNone(manager._control)
            self.assertIn(id(capture), manager._unreleased_captures)
            generation = manager._generation
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertEqual(manager._generation, generation)
            self.assertIs(manager._capture, capture)
        finally:
            with manager._lock:
                manager._capture = None
                manager._unreleased_captures.clear()
                manager._control = None
            manager.stop()

    def test_generation_mismatch_startup_cleanup_failure_is_unconfirmed(self):
        control = FakeCaptureControl()
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise RuntimeError("synthetic orphan cleanup failure")

        control.stop = failing_stop
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            failure = manager._fail_start(
                None, control, WindowCaptureError("stale generation"), -1
            )
            self.assertIsInstance(failure, WindowCaptureError)
            self.assertIn(control, manager._orphan_controls)
            self.assertEqual(len(attempts), 1)
            state = manager._control_stop_state(control)
            self.assertEqual(state.status, state.UNCONFIRMED)
            retry = manager._stop_orphan_control(
                control, WindowCaptureError("retry")
            )
            self.assertIsInstance(retry, WindowCaptureError)
            self.assertEqual(len(attempts), 1)
            with self.assertRaises(WindowCaptureError):
                manager.stop()
        finally:
            with manager._lock:
                manager._orphan_controls.clear()
                manager._orphan_captures.clear()
                manager._orphan_failures.clear()
                manager._orphan_generations.clear()
                manager._control_stop_states.clear()
            manager.stop()

    def test_startup_closed_callback_cleanup_failure_is_unconfirmed(self):
        control = FakeCaptureControl()
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise RuntimeError("synthetic cleanup failure")

        control.stop = failing_stop
        captures = []

        def capture_factory(**kwargs):
            capture = FakeWindowCapture(**kwargs)
            capture.control = control
            original_start = capture.start_free_threaded

            def start_with_close():
                started_control = original_start()
                capture.handlers["on_closed"]()
                return started_control

            capture.start_free_threaded = start_with_close
            captures.append(capture)
            return capture

        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=capture_factory,
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            with self.assertRaises(WindowCaptureError):
                manager.select_window(self.window)
            self.assertIs(manager._control, control)
            self.assertIs(manager._capture, captures[-1])
            self.assertEqual(len(attempts), 1)
            self.assertEqual(
                manager._control_stop_state(control).status,
                manager._control_stop_state(control).UNCONFIRMED,
            )
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertEqual(len(attempts), 1)
        finally:
            with manager._lock:
                manager._capture = None
                manager._control = None
                manager._control_stop_states.clear()
            manager.stop()

    def test_monitor_join_timeout_keeps_control_for_a_retry(self):
        entered = threading.Event()
        release = threading.Event()
        original_get = self.window_api.get_window_info
        blocked_once = [False]

        def blocking_get(hwnd):
            if (
                threading.current_thread().name == "wgc-window-monitor"
                and not blocked_once[0]
            ):
                blocked_once[0] = True
                entered.set()
                if not release.wait(3.0):
                    raise RuntimeError("synthetic monitor blockage")
            return original_get(hwnd)

        self.window_api.get_window_info = blocking_get
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=0.01,
        )
        try:
            manager.select_window(self.window)
            self.assertTrue(entered.wait(2.0))
            control = manager._control
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertIs(manager._control, control)
            self.assertTrue(control.stopped)
            release.set()
            manager.stop()
            self.assertIsNone(manager._control)
            self.assertTrue(control.stopped)
        finally:
            release.set()
            self.window_api.get_window_info = original_get
            manager.stop()


    def test_orphan_cleanup_success_does_not_poison_current_generation(self):
        self._select_and_send_frame()
        current_capture = self.manager._capture
        current_control = self.manager._control
        current_snapshot = self.manager._snapshot
        old_control = FakeCaptureControl()
        old_capture = FakeWindowCapture()
        old_generation = self.manager._generation - 1
        failure = WindowCaptureError("old generation startup cleanup")

        result = self.manager._fail_start(
            old_capture, old_control, failure, old_generation
        )

        self.assertIs(result, failure)
        self.assertTrue(old_control.stopped)
        self.assertIsNone(self.manager._failure)
        self.assertIs(self.manager._control, current_control)
        self.assertIs(self.manager._capture, current_capture)
        self.assertIs(self.manager._selected, self.window)
        self.assertIs(self.manager._snapshot, current_snapshot)
        self.assertNotIn(old_control, self.manager._orphan_controls)
        self.assertNotIn(id(old_control), self.manager._orphan_captures)
        self.assertNotIn(id(old_control), self.manager._orphan_failures)
        self.assertNotIn(id(old_control), self.manager._orphan_generations)
        self.assertFalse(current_control.stopped)

        self.captures[-1].handlers["on_frame_arrived"](FakeWgcFrame(), None)
        snapshot = self.manager.latest_snapshot()
        self.assertEqual(snapshot.sequence, 2)
        self.assertIs(self.manager._snapshot, snapshot)

    def test_orphan_cleanup_failure_is_isolated_until_retry(self):
        self._select_and_send_frame()
        current_capture = self.manager._capture
        current_control = self.manager._control
        current_snapshot = self.manager._snapshot
        old_control = FakeCaptureControl()
        old_capture = FakeWindowCapture()
        old_generation = self.manager._generation - 1
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise RuntimeError("synthetic orphan stop failure")

        old_control.stop = failing_stop
        failure = WindowCaptureError("old generation startup cleanup")
        result = self.manager._fail_start(
            old_capture, old_control, failure, old_generation
        )

        self.assertIsInstance(result, WindowCaptureError)
        self.assertIsNone(self.manager._failure)
        self.assertIs(self.manager._control, current_control)
        self.assertIs(self.manager._capture, current_capture)
        self.assertIs(self.manager._selected, self.window)
        self.assertIs(self.manager._snapshot, current_snapshot)
        old_state = self.manager._control_stop_state(old_control)
        old_token = old_state.token
        self.assertIn(old_control, self.manager._orphan_controls)
        self.assertIs(self.manager._orphan_captures[old_token], old_capture)
        self.assertIn(old_token, self.manager._orphan_failures)
        self.assertIn(old_token, self.manager._orphan_generations)
        self.assertFalse(current_control.stopped)
        self.assertEqual(
            self.manager._control_stop_state(old_control).status,
            self.manager._control_stop_state(old_control).UNCONFIRMED,
        )

        self.captures[-1].handlers["on_frame_arrived"](FakeWgcFrame(), None)
        snapshot = self.manager.latest_snapshot()
        self.assertEqual(snapshot.sequence, 2)
        self.assertIs(self.manager._snapshot, snapshot)

        retry = self.manager._stop_orphan_control(old_control, failure)
        self.assertIsInstance(retry, WindowCaptureError)
        self.assertEqual(len(attempts), 1)
        self.assertIn(old_control, self.manager._orphan_controls)
        self.assertIsNone(self.manager._failure)
        self.assertIs(self.manager._control, current_control)
        self.assertIs(self.manager._capture, current_capture)
        self.assertFalse(current_control.stopped)

        self.captures[-1].handlers["on_frame_arrived"](FakeWgcFrame(), None)
        self.assertEqual(self.manager.latest_snapshot().sequence, 3)

        with self.manager._lock:
            self.manager._orphan_controls.clear()
            self.manager._orphan_captures.clear()
            self.manager._orphan_failures.clear()
            self.manager._orphan_generations.clear()
            self.manager._control_stop_states.clear()

    def test_orphan_cleanup_failure_preserves_capture_until_stop_retry(self):
        control = FakeCaptureControl()
        attempts = []

        def failing_stop():
            attempts.append(1)
            raise RuntimeError("synthetic orphan capture failure")

        control.stop = failing_stop
        capture = FakeWindowCapture()
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            manager._fail_start(
                capture, control, WindowCaptureError("old generation"), -1
            )
            self.assertIn(control, manager._orphan_controls)
            orphan_state = manager._control_stop_state(control)
            orphan_token = orphan_state.token
            self.assertIs(manager._orphan_captures[orphan_token], capture)
            self.assertEqual(
                manager._control_stop_state(control).status,
                manager._control_stop_state(control).UNCONFIRMED,
            )
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertEqual(len(attempts), 1)
            self.assertIn(control, manager._orphan_controls)
            self.assertIs(manager._orphan_captures[orphan_token], capture)
        finally:
            with manager._lock:
                manager._orphan_controls.clear()
                manager._orphan_captures.clear()
                manager._orphan_failures.clear()
                manager._orphan_generations.clear()
                manager._control_stop_states.clear()
            manager.stop()


    def test_capture_without_control_is_retained_as_unreleased_failure(self):
        class NoControlCapture:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.handlers = {}

            @property
            def control(self):
                raise RuntimeError("control unavailable")

            def event(self, callback):
                self.handlers[callback.__name__] = callback
                return callback

            def start_free_threaded(self):
                raise RuntimeError("startup failed before control returned")

        capture = NoControlCapture()
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: capture,
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            with self.assertRaises(WindowCaptureError):
                manager.select_window(self.window)
            self.assertIs(manager._capture, capture)
            self.assertIsNone(manager._control)
            self.assertIn(id(capture), manager._unreleased_captures)
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertIs(manager._capture, capture)
        finally:
            manager._capture = None
            manager._unreleased_captures.clear()
            manager.stop()

    def test_reentrant_control_stop_callback_does_not_deadlock_or_duplicate(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        generation = manager._generation
        calls = []
        errors = []

        def stopping_with_callback():
            calls.append(1)
            manager._fail_capture(
                WindowCaptureError("synchronous stop callback"), generation
            )
            control.stopped = True

        control.stop = stopping_with_callback
        def run_stop():
            try:
                manager.stop()
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=run_stop, daemon=True)
        worker.start()
        worker.join(timeout=3.0)
        self.assertFalse(worker.is_alive())
        self.assertEqual(calls, [1])
        self.assertEqual(errors, [])
        self.assertIsNone(manager._control)
        self.assertIsNone(manager._capture)

    def test_cross_thread_callback_stop_does_not_wait_for_owner(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        generation = manager._generation
        callback_done = threading.Event()
        stop_calls = []
        errors = []

        def failing_converter(_frame):
            raise RuntimeError("synthetic callback frame failure")

        manager._frame_converter = failing_converter

        def stop_with_cross_thread_callback():
            stop_calls.append(1)

            def callback():
                try:
                    self.captures[-1].handlers["on_frame_arrived"](
                        FakeWgcFrame(), None
                    )
                finally:
                    callback_done.set()

            callback_thread = threading.Thread(target=callback, daemon=True)
            callback_thread.start()
            if not callback_done.wait(2.0):
                raise RuntimeError("callback waited for stop owner")
            control.stopped = True

        control.stop = stop_with_cross_thread_callback

        def run_stop():
            try:
                manager.stop()
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=run_stop, daemon=True)
        worker.start()
        worker.join(timeout=4.0)
        self.assertFalse(worker.is_alive())
        self.assertEqual(stop_calls, [1])
        self.assertEqual(errors, [])
        self.assertIsNone(manager._control)
        self.assertIsNone(manager._capture)

    def test_late_stop_caller_does_not_repeat_successful_control_stop(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        generation = manager._generation
        calls = []
        entered = threading.Event()
        release = threading.Event()

        def controlled_stop():
            calls.append(1)
            entered.set()
            if not release.wait(2.0):
                raise RuntimeError("owner test gate timed out")
            control.stopped = True

        control.stop = controlled_stop
        errors = []

        def owner():
            try:
                manager.stop()
            except BaseException as exc:
                errors.append(exc)

        owner_thread = threading.Thread(target=owner, daemon=True)
        owner_thread.start()
        self.assertTrue(entered.wait(2.0))
        late_started = threading.Event()
        late_result = []

        def late_call():
            late_started.set()
            late_result.append(manager._stop_control(control, generation))

        late_thread = threading.Thread(target=late_call, daemon=True)
        late_thread.start()
        self.assertTrue(late_started.wait(2.0))
        release.set()
        owner_thread.join(timeout=4.0)
        late_thread.join(timeout=4.0)
        self.assertIsNone(late_result[0])
        self.assertFalse(owner_thread.is_alive())
        self.assertFalse(late_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 1)
        self.assertTrue(control.stopped)

        self.assertIsNone(manager._stop_orphan_control(
            control, WindowCaptureError("late orphan duplicate")
        ))
        self.assertEqual(len(calls), 1)

    def test_finalizer_is_non_callback_and_callback_failure_does_not_wait(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        entered = threading.Event()
        release = threading.Event()
        stop_calls = []
        finalizer_thread = []
        internal_calls = []

        class InternalControl:
            def stop(self):
                internal_calls.append(1)

        def controlled_stop():
            stop_calls.append(1)
            finalizer_thread.append(threading.current_thread().name)
            entered.set()
            if not release.wait(2.0):
                raise RuntimeError("finalizer stop timed out")
            control.stopped = True

        control.stop = controlled_stop
        manager._frame_converter = lambda _frame: (_ for _ in ()).throw(
            RuntimeError("synthetic callback failure")
        )
        self.captures[-1].handlers["on_frame_arrived"](
            FakeWgcFrame(), InternalControl()
        )
        self.assertTrue(entered.wait(2.0))
        self.assertEqual(finalizer_thread, ["wgc-stop-finalizer"])
        self.assertEqual(internal_calls, [])
        state = manager._control_stop_state(control)
        self.assertEqual(state.status, state.STOPPING)
        release.set()
        manager.stop()
        self.assertEqual(len(stop_calls), 1)
        self.assertTrue(control.stopped)
        self.assertIsNone(manager._control)

    def test_successful_stop_releases_terminal_resources_without_losing_identity(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        manager.stop()
        state = manager._control_stop_state(control)
        self.assertEqual(state.status, state.STOPPED)
        self.assertIsNone(state.control)
        self.assertIsNone(state.capture)
        self.assertIsNone(state.thread)
        self.assertIs(state.control_ref(), control)

        calls = []
        control.stop = lambda: calls.append(1)
        manager._request_control_stop(control)
        self.assertEqual(calls, [])
        self.assertEqual(state.status, state.STOPPED)

    def test_terminal_state_does_not_follow_reused_object_id(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        manager.stop()
        terminal = manager._control_stop_state(control)
        replacement = FakeCaptureControl()
        state = manager._control_stop_state(replacement)
        self.assertIsNot(state, terminal)
        self.assertIsNot(state.token, terminal.token)
        self.assertIs(state.control, replacement)
        self.assertEqual(state.status, state.RUNNING)
        self.assertIs(terminal.control_ref(), control)

    def test_terminal_state_does_not_follow_real_object_id_reuse(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        old_id = id(control)
        manager.stop()
        terminal = manager._control_stop_state(control)
        self.assertEqual(terminal.status, terminal.STOPPED)
        self.assertNotIn(old_id, manager._control_stop_states)
        self.captures.clear()
        del control
        gc.collect()
        self.assertIsNone(terminal.control_ref())
        self.assertIsNone(manager._control)
        self.assertIsNone(manager._capture)

        replacement = None
        candidates = []
        for _ in range(5000):
            candidate = FakeCaptureControl()
            candidates.append(candidate)
            if id(candidate) == old_id:
                replacement = candidate
                break
        self.assertIsNotNone(replacement, "test allocator did not reuse the object id")
        state = manager._control_stop_state(replacement)
        self.assertIsNot(state, terminal)
        self.assertIs(state.control, replacement)
        self.assertEqual(state.status, state.RUNNING)
        with manager._lock:
            manager._control_stop_states.pop(state.token, None)

    def test_stopped_state_drops_failure_traceback_and_releases_control_capture(self):
        self._select_and_send_frame()
        manager = self.manager
        capture = manager._capture
        control = manager._control
        generation = manager._generation
        capture_ref = weakref.ref(capture)
        control_ref = weakref.ref(control)

        def make_failure():
            local_capture = capture
            local_control = control
            try:
                raise WindowCaptureError("synthetic failure with local refs")
            except WindowCaptureError as exc:
                return exc

        failure = make_failure()
        manager._fail_capture(failure, generation)
        manager.stop()
        state = manager._control_stop_state(control)
        self.assertEqual(state.status, state.STOPPED)
        self.assertIsNone(state.failure)
        self.assertIsNone(state.last_failure)
        self.assertIn("synthetic failure with local refs", state.failure_text)
        self.assertIsNone(manager._capture)
        if manager._failure is not None:
            self.assertIsNone(manager._failure.__traceback__)
            self.assertIsNone(manager._failure.__cause__)
        self.captures.clear()
        del failure, capture, control
        gc.collect()
        self.assertIsNone(capture_ref())
        self.assertIsNone(control_ref())

    def test_stop_timeout_keeps_failure_and_resources_until_owner_finishes(self):
        self._select_and_send_frame()
        manager = self.manager
        capture = manager._capture
        control = manager._control
        generation = manager._generation
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def blocked_stop():
            calls.append(1)
            entered.set()
            if not release.wait(2.0):
                raise RuntimeError("timeout test gate expired")
            control.stopped = True

        control.stop = blocked_stop
        failure = WindowCaptureError("timeout keeps this failure")
        state = manager._request_control_stop(
            control, failure, capture=capture, generation=generation
        )
        try:
            self.assertTrue(entered.wait(2.0))
            confirmed, stop_failure = manager._wait_control_stop(state, timeout=0.05)
            self.assertFalse(confirmed)
            self.assertIsNotNone(stop_failure)
            self.assertEqual(state.status, state.STOPPING_TIMEOUT)
            self.assertIs(state.failure, failure)
            self.assertIs(state.capture, capture)
        finally:
            release.set()
        confirmed, stop_failure = manager._wait_control_stop(state, timeout=2.0)
        self.assertTrue(confirmed)
        self.assertIsNone(stop_failure)
        self.assertEqual(state.status, state.STOPPED)
        self.assertIsNone(state.failure)
        self.assertIn("timeout keeps this failure", state.failure_text)
        self.assertEqual(calls, [1])

    def test_stop_state_uses_identity_token_for_non_weakref_control(self):
        class SlotControl:
            __slots__ = ("__dict__", "stopped")

            def __init__(self):
                self.stopped = False

            def stop(self):
                self.stopped = True

        class SlotCapture:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.handlers = {}
                self.control = SlotControl()

            def event(self, callback):
                self.handlers[callback.__name__] = callback
                return callback

            def start_free_threaded(self):
                return self.control

        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: SlotCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )
        try:
            manager.select_window(self.window)
            control = manager._control
            with self.assertRaises(TypeError):
                weakref.ref(control)
            manager.stop()
            state = manager._control_stop_state(control)
            self.assertEqual(state.status, state.STOPPED)
            self.assertIsNone(state.control)
            self.assertEqual(state.control_identity, "token")
            self.assertIsNotNone(state.control_token)

            calls = []
            control.stop = lambda: calls.append(1)
            manager._request_control_stop(control)
            self.assertEqual(calls, [])

            replacement = SlotControl()
            replacement_state = manager._control_stop_state(replacement)
            self.assertIsNot(replacement_state, state)
            self.assertIs(replacement_state.control, replacement)
            self.assertIsNot(replacement_state.control_token, state.control_token)
        finally:
            with manager._lock:
                manager._control_stop_states.clear()
            manager.stop()

    def test_control_tokens_are_monotonic_and_registry_is_token_keyed(self):
        manager = WindowCaptureManager(window_api=self.window_api, capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs), monitor_interval=None)
        try:
            first = FakeCaptureControl()
            second = FakeCaptureControl()
            first_state = manager._control_stop_state(first)
            second_state = manager._control_stop_state(second)
            self.assertLess(first_state.token, second_state.token)
            self.assertIs(manager._control_stop_state(first), first_state)
            with manager._lock:
                self.assertIn(first_state.token, manager._control_stop_states)
                self.assertNotIn(id(first), manager._control_stop_states)
        finally:
            with manager._lock:
                manager._control_stop_states.clear()

    def test_strong_only_control_keeps_explicit_release_and_tombstone(self):
        class StrictControl:
            __slots__ = ("stopped",)

            def __init__(self):
                self.stopped = False

            def stop(self):
                self.stopped = True

        manager = WindowCaptureManager(window_api=self.window_api, capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs), monitor_interval=None)
        control = StrictControl()
        try:
            state = manager._request_control_stop(control)
            with state.condition:
                self.assertTrue(state.condition.wait_for(lambda: state.status == state.STOPPED, timeout=2.0))
            self.assertTrue(state.release_unsupported)
            self.assertIs(state.control, control)
            self.assertTrue(manager.release_control(control))
            with manager._lock:
                self.assertNotIn(state.token, manager._control_stop_states)
        finally:
            with manager._lock:
                manager._control_stop_states.clear()

    def test_cleanup_failure_is_unconfirmed_and_keeps_resources(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        original = manager._cleanup_control_stop_success
        manager._cleanup_control_stop_success = lambda state: (_ for _ in ()).throw(RuntimeError("synthetic cleanup failure"))
        try:
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            state = manager._control_stop_state(control)
            self.assertEqual(state.status, state.UNCONFIRMED)
            self.assertIs(state.control, control)
            self.assertIsNotNone(state.last_failure)
        finally:
            manager._cleanup_control_stop_success = original
            with manager._lock:
                manager._control_stop_states.clear()

    def test_stop_monitors_skips_unstarted_thread_and_continues_after_join_error(self):
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            monitor_interval=None,
        )

        class FakeThread:
            def __init__(self, ident, alive=False, fail=False):
                self.ident = ident
                self.alive = alive
                self.fail = fail
                self.joins = []

            def join(self, timeout=None):
                self.joins.append(timeout)
                if self.fail:
                    raise RuntimeError("synthetic join failure")
                self.alive = False

            def is_alive(self):
                return self.alive

        class FakeMonitor:
            def __init__(self, thread, started):
                self.stop = threading.Event()
                self.thread = thread
                self.started = started

        unstarted_thread = FakeThread(ident=None)
        unstarted_thread.join = lambda timeout=None: self.fail("unstarted thread was joined")
        failed_thread = FakeThread(ident=1, alive=True, fail=True)
        ok_thread = FakeThread(ident=2, alive=True)
        unstarted = FakeMonitor(unstarted_thread, started=False)
        failed = FakeMonitor(failed_thread, started=True)
        ok = FakeMonitor(ok_thread, started=True)
        manager._monitors = {1: unstarted, 2: failed, 3: ok}
        manager._generation = 3
        try:
            with self.assertRaises(WindowCaptureError) as raised:
                manager._stop_monitors()
            self.assertIn("join 失败", str(raised.exception))
            self.assertEqual(unstarted_thread.joins, [])
            self.assertEqual(len(failed_thread.joins), 1)
            self.assertEqual(len(ok_thread.joins), 1)
            self.assertTrue(unstarted.stop.is_set())
            self.assertTrue(failed.stop.is_set())
            self.assertTrue(ok.stop.is_set())
            self.assertNotIn(1, manager._monitors)
            self.assertIn(2, manager._monitors)
            self.assertNotIn(3, manager._monitors)
        finally:
            manager._monitors.clear()
            manager._failure = None

    def test_monitor_start_failure_does_not_join_unstarted_monitor(self):
        completed = threading.Event()

        class SignallingControl(FakeCaptureControl):
            def stop(self):
                super().stop()
                completed.set()

        class SignallingCapture(FakeWindowCapture):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.control = SignallingControl()

        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: SignallingCapture(**kwargs),
            monitor_interval=0.05,
        )
        original_thread = threading.Thread

        def thread_factory(*args, **kwargs):
            if kwargs.get("name") != "wgc-window-monitor":
                return original_thread(*args, **kwargs)

            class FailingMonitorThread(original_thread):
                def start(self):
                    raise RuntimeError("synthetic monitor start failure")

            return FailingMonitorThread(*args, **kwargs)

        try:
            with mock.patch.object(wc.threading, "Thread", side_effect=thread_factory):
                with self.assertRaises(WindowCaptureError):
                    manager.select_window(self.window)
            self.assertTrue(completed.wait(3))
            self.assertIsNotNone(manager._failure)
            self.assertNotIn(manager._generation, manager._monitors)
        finally:
            try:
                manager.stop()
            except WindowCaptureError:
                pass
            manager._monitors.clear()
            manager._failure = None

    def test_monitor_join_failure_does_not_skip_control_stop(self):
        self._select_and_send_frame()
        manager = self.manager
        control = manager._control
        generation = manager._generation

        class FailingThread:
            ident = 1

            def join(self, timeout=None):
                raise RuntimeError("synthetic monitor join failure")

            def is_alive(self):
                return True

        class Monitor:
            stop = threading.Event()
            thread = FailingThread()
            started = True

        manager._monitors[generation] = Monitor()
        with self.assertRaises(WindowCaptureError):
            manager.stop()
        self.assertTrue(control.stopped)
        self.assertIs(manager._control, control)
        self.assertIsNotNone(manager._capture)
        self.assertEqual(manager._generation, generation)
        manager._monitors.clear()
        manager._failure = None

    def test_stop_timeout_keeps_owner_and_later_success_is_terminal(self):
        self._select_and_send_frame()
        manager = self.manager
        manager._control_stop_timeout = 0.05
        control = manager._control
        entered = threading.Event()
        release = threading.Event()
        calls = []
        errors = []

        def controlled_stop():
            calls.append(1)
            entered.set()
            if not release.wait(2.0):
                raise RuntimeError("controlled stop timed out")
            control.stopped = True

        control.stop = controlled_stop

        def run_stop():
            try:
                manager.stop()
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=run_stop, daemon=True)
        worker.start()
        self.assertTrue(entered.wait(2.0))
        worker.join(timeout=2.0)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 1)
        state = manager._control_stop_state(control)
        self.assertEqual(state.status, state.STOPPING_TIMEOUT)
        self.assertIs(manager._control, control)
        self.assertEqual(len(calls), 1)
        release.set()
        with state.condition:
            self.assertTrue(
                state.condition.wait_for(
                    lambda: state.status == state.STOPPED, timeout=2.0
                )
            )
        manager.stop()
        self.assertEqual(len(calls), 1)
        self.assertIsNone(manager._control)

    def test_stop_timeout_owner_failure_becomes_unconfirmed_without_retry(self):
        self._select_and_send_frame()
        manager = self.manager
        manager._control_stop_timeout = 0.05
        control = manager._control
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def controlled_stop():
            calls.append(1)
            entered.set()
            if not release.wait(2.0):
                raise RuntimeError("controlled stop timed out")
            raise RuntimeError("synthetic final stop failure")

        control.stop = controlled_stop

        def run_stop():
            try:
                manager.stop()
            except BaseException:
                pass

        worker = threading.Thread(target=run_stop, daemon=True)
        worker.start()
        self.assertTrue(entered.wait(2.0))
        worker.join(timeout=2.0)
        state = manager._control_stop_state(control)
        self.assertEqual(state.status, state.STOPPING_TIMEOUT)
        release.set()
        with state.condition:
            self.assertTrue(
                state.condition.wait_for(
                    lambda: state.status == state.UNCONFIRMED, timeout=2.0
                )
            )
        with self.assertRaises(WindowCaptureError):
            manager.stop()
        self.assertEqual(len(calls), 1)
        self.assertIs(manager._control, control)

    def test_late_callback_from_old_generation_is_ignored(self):
        self._select_and_send_frame()
        manager = self.manager
        old_generation = manager._generation
        old_capture = self.captures[-1]
        manager.stop()
        self.assertNotEqual(manager._generation, old_generation)
        converter_calls = []
        manager._frame_converter = lambda _frame: converter_calls.append(1)
        old_capture.handlers["on_frame_arrived"](FakeWgcFrame(), None)
        old_capture.handlers["on_closed"]()
        self.assertEqual(converter_calls, [])
        self.assertIsNone(manager._snapshot)
        self.assertIsNone(manager._failure)

    def test_unreleased_capture_blocks_new_generation_without_increment(self):
        self._select_and_send_frame()
        manager = self.manager
        current_generation = manager._generation
        old_capture = FakeWindowCapture()
        manager._unreleased_captures[id(old_capture)] = (
            old_capture,
            "WindowCaptureError",
            "old capture",
            current_generation - 1,
        )
        try:
            with self.assertRaises(WindowCaptureError):
                manager.stop()
            self.assertEqual(manager._generation, current_generation)
            captures_before = len(self.captures)
            with self.assertRaises(WindowCaptureError):
                manager.select_window(self.window)
            self.assertEqual(manager._generation, current_generation)
            self.assertEqual(len(self.captures), captures_before)
        finally:
            manager._unreleased_captures.clear()
            manager.stop()

    def test_stop_monitors_joins_every_monitor_after_timeout(self):
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=None,
        )

        class FakeThread:
            def __init__(self, alive):
                self.alive = alive
                self.ident = 1
                self.joins = []

            def join(self, timeout=None):
                self.joins.append(timeout)
                if self.alive:
                    return
                self.alive = False

            def is_alive(self):
                return self.alive

        class FakeMonitor:
            def __init__(self, thread):
                self.stop = threading.Event()
                self.thread = thread
                self.started = True

        fast_thread = FakeThread(alive=False)
        slow_thread = FakeThread(alive=True)
        manager._monitors = {
            1: FakeMonitor(slow_thread),
            2: FakeMonitor(fast_thread),
        }
        manager._generation = 1
        try:
            with self.assertRaises(WindowCaptureError) as raised:
                manager._stop_monitors()
            self.assertIn("generation 1", str(raised.exception))
            self.assertTrue(slow_thread.joins)
            self.assertTrue(fast_thread.joins)
            self.assertNotIn(2, manager._monitors)
            self.assertIn(1, manager._monitors)
            self.assertIsNotNone(manager._failure)
        finally:
            manager._monitors.clear()
            manager._failure = None

    def test_stop_keeps_old_generation_unreleased_capture_isolated(self):
        self._select_and_send_frame()
        manager = self.manager
        current_control = manager._control
        current_generation = manager._generation
        old_capture = FakeWindowCapture()
        old_generation = current_generation - 1
        old_failure = WindowCaptureError("old capture was never released")
        manager._unreleased_captures[id(old_capture)] = (
            old_capture,
            "WindowCaptureError",
            "old capture was never released",
            old_generation,
        )
        try:
            with self.assertRaises(WindowCaptureError) as raised:
                manager.stop()
            self.assertIn(f"generation {old_generation}", str(raised.exception))
            self.assertIn(id(old_capture), manager._unreleased_captures)
            self.assertTrue(current_control.stopped)
            self.assertIsNone(manager._capture)
            self.assertIsNotNone(manager._failure)
            self.assertEqual(manager._generation, current_generation)
            self.assertNotIn(id(old_capture), manager._orphan_controls)
        finally:
            manager._unreleased_captures.clear()
            manager.stop()

    def test_monitor_state_is_scoped_to_each_generation(self):
        manager = WindowCaptureManager(
            window_api=self.window_api,
            capture_factory=lambda **kwargs: FakeWindowCapture(**kwargs),
            frame_converter=lambda frame: (
                FakeCapturedImage(frame.width, frame.height),
                frame.width,
                frame.height,
                "synthetic",
                False,
            ),
            monitor_interval=0.01,
        )
        try:
            manager.select_window(self.window)
            first_generation = manager._generation
            first_monitor = manager._monitors[first_generation]
            deadline = time.monotonic() + 2.0
            while first_monitor.thread is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIsNotNone(first_monitor.thread)

            manager.select_window(self.window)
            second_generation = manager._generation
            self.assertNotEqual(first_generation, second_generation)
            self.assertFalse(first_monitor.thread.is_alive())
            self.assertIn(second_generation, manager._monitors)
            self.assertIsNot(manager._monitors[second_generation], first_monitor)
        finally:
            manager.stop()


if __name__ == "__main__":
    unittest.main()
