from __future__ import annotations

import io
import json
import os
import socket
import ssl
import stat
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import archive_paipu_validation as validation  # noqa: E402
from tools import fetch_archive_desktop as desktop  # noqa: E402
from tools import fetch_archive_paipu as public  # noqa: E402


def make_round(*, result=None, with_seed=True):
    round_data = [[] for _ in range(17)]
    if with_seed:
        round_data[0] = [0, 0, 0]
    round_data[1] = [25000, 25000, 25000, 25000]
    for index in range(8, 16):
        round_data[index] = []
    round_data[16] = ["和了", 0, [0, 1]] if result is None else result
    return round_data


def make_record(game, *, ref=None, names=None, log=None):
    return {
        "ref": game["id"] if ref is None else ref,
        "name": [seat["account"] for seat in game["seats"]] if names is None else names,
        "log": [make_round()] if log is None else log,
    }


class ArchiveData:
    def __init__(self, root: Path):
        self.root = root
        self.cache = root / "cache"
        self.cache.mkdir()
        self.archive = root / "archive-games.js"
        self.games = []
        for index in range(2):
            game_id = f"260208-00000000-0000-4000-8000-{index:012d}"
            self.games.append(
                {
                    "id": game_id,
                    "stage": "regular",
                    "official": True,
                    "seats": [
                        {
                            "rank": seat + 1,
                            "name": f"Player {index}-{seat}",
                            "account": f"account-{index}-{seat}",
                            "playerId": index * 10 + seat,
                        }
                        for seat in range(4)
                    ],
                    "link": f"https://example.invalid/?paipu={game_id}",
                }
            )
        self.write_archive()

    def write_archive(self):
        official = sum(1 for game in self.games if game.get("official"))
        payload = {
            "officialGames": official,
            "extraGames": len(self.games) - official,
            "games": self.games,
        }
        self.archive.write_text(
            "window.SPL_ARCHIVE_GAMES = " + json.dumps(payload, ensure_ascii=False) + ";\n",
            encoding="utf-8",
        )

    def write_record(self, game, record=None):
        path = self.cache / f"{game['id']}.json"
        path.write_text(
            json.dumps(make_record(game) if record is None else record, ensure_ascii=False),
            encoding="utf-8",
        )
        return path


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = ArchiveData(Path(self.temp.name))
        self.game = self.data.games[0]

    def test_valid_record_passes(self):
        validation.validate_record(make_record(self.game), self.game)

    def test_ref_must_match(self):
        with self.assertRaises(validation.CacheValidationError):
            validation.validate_record(make_record(self.game, ref="other"), self.game)

    def test_names_must_be_four_unique_matching_accounts(self):
        bad_names = [seat["account"] for seat in self.game["seats"]]
        for names in (
            bad_names[:3],
            bad_names[:3] + [bad_names[0]],
            bad_names[:3] + ["unknown-account"],
        ):
            with self.subTest(names=names):
                with self.assertRaises(validation.CacheValidationError):
                    validation.validate_record(make_record(self.game, names=names), self.game)

    def test_empty_log_is_rejected(self):
        with self.assertRaises(validation.CacheValidationError):
            validation.validate_record(make_record(self.game, log=[]), self.game)

    def test_malformed_round_and_result_are_rejected(self):
        bad_round = make_round()
        bad_round[9] = "not-a-list"
        bad_result = make_round(result=["和了", 0])
        for log in ([bad_round], [bad_result], [[1]]):
            with self.subTest(log=log):
                with self.assertRaises(validation.CacheValidationError):
                    validation.validate_record(make_record(self.game, log=log), self.game)

    def test_short_log_entry_is_skipped_without_rejecting_record(self):
        validation.validate_record(
            make_record(self.game, log=[[1], make_round()]), self.game
        )

    def test_short_entries_alone_are_not_a_usable_record(self):
        with self.assertRaises(validation.CacheValidationError):
            validation.validate_record(make_record(self.game, log=[[1]]), self.game)

    def test_full_dict_log_entry_is_not_safe_for_parser(self):
        bad = {index: [] for index in range(17)}
        bad[16] = ["和了", 0, [0, 1]]
        with self.assertRaises(validation.CacheValidationError):
            validation.validate_record(make_record(self.game, log=[bad]), self.game)

    def test_account_set_ignores_seat_order(self):
        names = [seat["account"] for seat in self.game["seats"]]
        names = [names[2], names[0], names[3], names[1]]
        validation.validate_record(make_record(self.game, names=names), self.game)

    def test_storage_low_uses_error_fields_not_replay_content(self):
        self.assertTrue(
            validation.is_storage_low({"error": {"code": "STORAGE_LOW"}})
        )
        self.assertFalse(
            validation.is_storage_low(
                {"name": ["STORAGE_LOW", "other", "third", "fourth"], "log": []}
            )
        )

    def test_archive_loader_excludes_non_official_games(self):
        self.data.games[1]["official"] = False
        self.data.games[1]["stage"] = "extra"
        self.data.write_archive()
        official = validation.load_official_games(self.data.archive)
        self.assertEqual([game["id"] for game in official], [self.data.games[0]["id"]])

    def test_select_games_rejects_unknown_uuid(self):
        with self.assertRaises(validation.SelectionError):
            validation.select_games(self.data.games, "not-in-archive")


class CacheDirectoryTests(unittest.TestCase):
    def test_ensure_cache_dir_rejects_symlink_without_creating_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.mkdir()
            link = root / "link"
            try:
                os.symlink(target, link, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlink unavailable in test environment: {exc}")
            with self.assertRaises(validation.CacheValidationError):
                validation.ensure_cache_dir(link / "child")
            self.assertFalse((target / "child").exists())

    def test_ensure_cache_dir_rejects_mocked_symlink_component(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            symlink = types.SimpleNamespace(
                st_mode=stat.S_IFLNK,
                st_file_attributes=0,
            )
            original_lstat = Path.lstat

            def fake_lstat(path):
                if path.name == "symlink":
                    return symlink
                return original_lstat(path)

            with mock.patch.object(Path, "lstat", fake_lstat):
                with self.assertRaises(validation.CacheValidationError):
                    validation.ensure_cache_dir(root / "symlink" / "child")
            self.assertFalse((root / "symlink").exists())

    def test_ensure_cache_dir_rejects_mocked_reparse_component(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reparse = types.SimpleNamespace(
                st_mode=stat.S_IFDIR,
                st_file_attributes=getattr(
                    stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400
                ),
            )
            original_lstat = Path.lstat

            def fake_lstat(path):
                if path.name == "junction":
                    return reparse
                return original_lstat(path)

            with mock.patch.object(Path, "lstat", fake_lstat):
                with self.assertRaises(validation.CacheValidationError):
                    validation.ensure_cache_dir(root / "junction" / "child")
            self.assertFalse((root / "junction").exists())

    def test_explicit_cache_dir_equal_formal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            formal = Path(directory) / "formal"
            formal.mkdir()
            with self.assertRaises(validation.SelectionError):
                validation.reject_formal_cache_dir(formal, formal)

    def test_explicit_relative_and_dotdot_forms_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            formal = Path(directory) / "formal"
            formal.mkdir()
            relative = Path(os.path.relpath(formal, Path.cwd()))
            dotdot = formal / ".." / formal.name
            for candidate in (relative, dotdot):
                with self.subTest(candidate=candidate):
                    with self.assertRaises(validation.SelectionError):
                        validation.reject_formal_cache_dir(candidate, formal)

    def test_explicit_mocked_symlink_to_formal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            formal = root / "formal"
            formal.mkdir()
            alias = root / "alias"
            original_resolve = Path.resolve

            def fake_resolve(self, strict=False):
                if self == alias:
                    return formal
                return original_resolve(self, strict=strict)

            with mock.patch.object(Path, "resolve", fake_resolve):
                with self.assertRaises(validation.SelectionError):
                    validation.reject_formal_cache_dir(alias, formal)
            self.assertFalse(alias.exists())

    def test_explicit_symlink_to_formal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            formal = root / "formal"
            formal.mkdir()
            link = root / "alias"
            try:
                os.symlink(formal, link, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlink unavailable in test environment: {exc}")
            with self.assertRaises(validation.SelectionError):
                validation.reject_formal_cache_dir(link, formal)


class AtomicCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = ArchiveData(Path(self.temp.name))
        self.game = self.data.games[0]
        self.target = self.data.cache / f"{self.game['id']}.json"

    def test_atomic_write_does_not_overwrite_existing_file(self):
        record = make_record(self.game)
        validation.atomic_write_cache(self.target, record, self.game)
        original = self.target.read_text(encoding="utf-8")
        with self.assertRaises(validation.CacheExistsError):
            validation.atomic_write_cache(self.target, record, self.game)
        self.assertEqual(self.target.read_text(encoding="utf-8"), original)
        self.assertEqual(
            sorted(path.name for path in self.data.cache.iterdir()),
            [self.target.name],
        )

    def test_failed_link_cleans_temp_and_preserves_absence(self):
        record = make_record(self.game)
        with mock.patch.object(validation.os, "link", side_effect=OSError("disk full")):
            with self.assertRaises(validation.CacheWriteError):
                validation.atomic_write_cache(self.target, record, self.game)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.data.cache.iterdir()), [])

    def test_failed_fsync_cleans_temp_and_preserves_absence(self):
        record = make_record(self.game)
        with mock.patch.object(validation.os, "fsync", side_effect=OSError("io error")):
            with self.assertRaises(OSError):
                validation.atomic_write_cache(self.target, record, self.game)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.data.cache.iterdir()), [])


class FetchScriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = ArchiveData(Path(self.temp.name))
        self.game = self.data.games[0]

    def test_explicit_formal_cache_dir_is_rejected_by_both_entrypoints(self):
        formal = Path(self.temp.name) / "formal-cache"
        formal.mkdir()
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(public, "CACHE", formal), \
             mock.patch.object(desktop, "CACHE", formal), \
             mock.patch.object(public, "create_public_request") as create_public, \
             mock.patch.object(desktop, "create_desktop_request") as create_desktop:
            public_code = public.main(
                ["--uuid", self.game["id"], "--cache-dir", str(formal), "--sleep", "0"]
            )
            desktop_code = desktop.main(
                ["--uuid", self.game["id"], "--cache-dir", str(formal), "--sleep", "0"]
            )
        self.assertEqual(public_code, validation.EXIT_ERROR)
        self.assertEqual(desktop_code, validation.EXIT_ERROR)
        create_public.assert_not_called()
        create_desktop.assert_not_called()
        self.assertEqual(list(formal.iterdir()), [])

    def test_explicit_relative_cache_dir_equal_formal_is_rejected_by_cli(self):
        formal = Path(self.temp.name) / "formal-cache"
        formal.mkdir()
        relative = os.path.relpath(formal, Path.cwd())
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(public, "CACHE", formal), \
             mock.patch.object(public, "create_public_request") as create:
            code = public.main(
                ["--uuid", self.game["id"], "--cache-dir", relative, "--sleep", "0"]
            )
        self.assertEqual(code, validation.EXIT_ERROR)
        create.assert_not_called()

    def test_default_cache_dir_is_used_when_cache_dir_is_omitted(self):
        record = make_record(self.game)
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(public, "CACHE", self.data.cache), \
             mock.patch.object(public, "create_public_request", return_value={"request_id": "r", "request_token": "t"}) as create, \
             mock.patch.object(public, "wait_for_result", return_value=record):
            code = public.main(
                ["--uuid", self.game["id"], "--sleep", "0"]
            )
        self.assertEqual(code, validation.EXIT_OK)
        self.assertEqual(create.call_count, 1)
        self.assertTrue((self.data.cache / f"{self.game['id']}.json").exists())

    def test_public_without_manual_captcha_does_not_network_or_solve(self):
        with mock.patch.object(public, "request_json", side_effect=AssertionError("network")) as req:
            with mock.patch.object(public, "solve_captcha", side_effect=AssertionError("ocr")) as ocr:
                with self.assertRaises(validation.CaptchaRequiredError):
                    public.create_public_request(self.game["link"])
        req.assert_not_called()
        ocr.assert_not_called()

    def test_public_captcha_rejection_is_classified(self):
        with mock.patch.object(
            public,
            "request_json",
            return_value=(403, {}, {"error": {"code": "CAPTCHA_REJECTED"}}),
        ):
            with self.assertRaises(validation.CaptchaRequiredError):
                public.create_public_request(
                    self.game["link"], captcha_id="id", captcha_answer="ABC12"
                )

    def test_desktop_429_is_bounded_single_attempt(self):
        with mock.patch.object(
            public, "request_json", return_value=(429, {"Retry-After": "600"}, {})
        ) as req:
            with self.assertRaises(validation.RateLimitError):
                desktop.create_desktop_request(self.game["link"])
        req.assert_called_once()

    def test_desktop_storage_low_is_fatal_type(self):
        with mock.patch.object(
            public,
            "request_json",
            return_value=(200, {}, {"error": {"code": "STORAGE_LOW"}}),
        ):
            with self.assertRaises(validation.UpstreamStorageLowError):
                desktop.create_desktop_request(self.game["link"])

    def test_public_storage_low_is_fatal_type(self):
        with mock.patch.object(
            public,
            "request_json",
            return_value=(200, {}, {"error": {"code": "STORAGE_LOW"}}),
        ):
            with self.assertRaises(validation.UpstreamStorageLowError):
                public.create_public_request(
                    self.game["link"], captcha_id="captcha", captcha_answer="ABC12"
                )

    def test_desktop_409_is_bounded_single_attempt(self):
        with mock.patch.object(
            public, "request_json", return_value=(409, {}, {"error": {"message": "protected"}})
        ) as req:
            with self.assertRaises(validation.UpstreamProtectionError):
                desktop.create_desktop_request(self.game["link"])
        req.assert_called_once()

    def test_result_poll_is_bounded_without_network_retry(self):
        clock = {"now": 0.0}

        def monotonic():
            return clock["now"]

        def sleep(seconds):
            clock["now"] += seconds

        with mock.patch.object(
            public,
            "request_json",
            return_value=(200, {}, {"status": "pending"}),
        ) as req:
            with self.assertRaises(validation.RequestTimeoutError):
                public.wait_for_result(
                    {"request_id": "r", "request_token": "t"},
                    timeout=3,
                    sleep=sleep,
                    monotonic=monotonic,
                )
        self.assertEqual(req.call_count, 2)

    def test_network_errors_are_distinct(self):
        cases = [
            (socket.gaierror(), validation.NetworkDNSError),
            (TimeoutError(), validation.NetworkTimeoutError),
            (ssl.SSLError(), validation.NetworkTLSError),
        ]
        for reason, expected in cases:
            with self.subTest(reason=reason):
                with mock.patch.object(
                    public.urllib.request, "urlopen", side_effect=urllib.error.URLError(reason)
                ):
                    with self.assertRaises(expected):
                        public.request_json("https://example.invalid")

    def test_invalid_json_is_protocol_error(self):
        class Response:
            status = 200
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b"not-json"

        with mock.patch.object(public.urllib.request, "urlopen", return_value=Response()):
            with self.assertRaises(validation.ProtocolError):
                public.request_json("https://example.invalid")

    def test_storage_low_aborts_after_first_uuid(self):
        calls = []

        def create(link):
            calls.append(link)
            return {"request_id": "r", "request_token": "t"}

        def wait(_request):
            raise validation.UpstreamStorageLowError("STORAGE_LOW")

        with mock.patch.object(validation.time, "sleep") as sleep:
            code = validation.run_fetch_batch(
                self.data.games,
                self.data.cache,
                create,
                wait,
                sleep_seconds=0.5,
                emit=lambda _text: None,
            )
        self.assertEqual(code, validation.EXIT_STORAGE_LOW)
        self.assertEqual(calls, [self.data.games[0]["link"]])
        sleep.assert_not_called()
        self.assertEqual(list(self.data.cache.iterdir()), [])

    def test_existing_valid_cache_is_skipped_without_request(self):
        self.data.write_record(self.game)
        with mock.patch.object(validation.time, "sleep"):
            code = validation.run_fetch_batch(
                [self.game],
                self.data.cache,
                lambda _link: self.fail("must not request valid cache"),
                lambda _request: self.fail("must not wait for valid cache"),
                sleep_seconds=0.5,
                emit=lambda _text: None,
            )
        self.assertEqual(code, validation.EXIT_OK)

    def test_invalid_cached_file_stops_batch_without_request(self):
        path = self.data.write_record(self.game, {"ref": self.game["id"], "log": []})
        original = path.read_text(encoding="utf-8")
        with mock.patch.object(validation.time, "sleep"):
            code = validation.run_fetch_batch(
                [self.game],
                self.data.cache,
                lambda _link: self.fail("must not request"),
                lambda _request: self.fail("must not wait"),
                sleep_seconds=0.5,
                emit=lambda _text: None,
            )
        self.assertEqual(code, validation.EXIT_ERROR)
        self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_fetch_main_uuid_and_cache_dir_isolate_target(self):
        record = make_record(self.game)
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(public, "create_public_request", return_value={"request_id": "r", "request_token": "t"}) as create, \
             mock.patch.object(public, "wait_for_result", return_value=record):
            code = public.main(
                [
                    "--uuid",
                    self.game["id"],
                    "--cache-dir",
                    str(self.data.cache),
                    "--sleep",
                    "0",
                ]
            )
        self.assertEqual(code, validation.EXIT_OK)
        self.assertEqual(create.call_count, 1)
        self.assertTrue((self.data.cache / f"{self.game['id']}.json").exists())
        self.assertFalse((self.data.cache / f"{self.data.games[1]['id']}.json").exists())

    def test_fetch_main_rejects_unknown_uuid_without_request(self):
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(public, "create_public_request") as create:
            code = public.main(["--uuid", "not-official", "--cache-dir", str(self.data.cache)])
        self.assertEqual(code, validation.EXIT_ERROR)
        create.assert_not_called()

    def test_public_main_default_does_not_submit_without_captcha(self):
        with mock.patch.object(public, "load_games", return_value=self.data.games):
            code = public.main(
                [
                    "--uuid",
                    self.game["id"],
                    "--cache-dir",
                    str(self.data.cache),
                    "--sleep",
                    "0",
                ]
            )
        self.assertEqual(code, validation.EXIT_ERROR)
        self.assertFalse((self.data.cache / f"{self.game['id']}.json").exists())

    def test_desktop_main_failure_returns_nonzero(self):
        with mock.patch.object(public, "load_games", return_value=self.data.games), \
             mock.patch.object(
                 desktop,
                 "create_desktop_request",
                 side_effect=validation.UpstreamServiceError("upstream down"),
             ):
            code = desktop.main(
                [
                    "--uuid",
                    self.game["id"],
                    "--cache-dir",
                    str(self.data.cache),
                    "--sleep",
                    "0",
                ]
            )
        self.assertEqual(code, validation.EXIT_ERROR)


if __name__ == "__main__":
    unittest.main()
