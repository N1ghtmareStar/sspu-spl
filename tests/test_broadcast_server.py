import copy
import contextlib
import http.client
import importlib.util
import io
import json
import stat
import subprocess
import sys
import tempfile
import threading
import types
import unittest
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
from tools.window_capture import (
    BlackFrameError,
    CalibrationRequiredError,
    NoFrameError,
    StaleFrameError,
    TargetWindowError,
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
        self.manager.stop()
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


if __name__ == "__main__":
    unittest.main()
