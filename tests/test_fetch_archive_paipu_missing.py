from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import types
import unittest
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import fetch_archive_paipu_missing as fetch  # noqa: E402


class ArchiveFixture:
    def __init__(self, root: Path):
        self.root = root
        self.cache_dir = root / "cache"
        self.cache_dir.mkdir()
        self.archive_path = root / "archive-games.js"
        self.games = []
        self.official = []
        self.extra = []
        for index in range(122):
            is_extra = index >= 120
            game_id = f"260101-00000000-0000-4000-8000-{index:012d}"
            game = {
                "id": game_id,
                "stage": "extra" if is_extra else "regular",
                "official": not is_extra,
                "seats": [
                    {
                        "rank": seat + 1,
                        "name": f"选手{index}-{seat}",
                        "account": f"account-{index}-{seat}",
                        "playerId": index * 10 + seat,
                    }
                    for seat in range(4)
                ],
                "link": "https://example.invalid/?paipu=" + game_id,
            }
            self.games.append(game)
            (self.extra if is_extra else self.official).append(game)
        self.write_archive()

    def write_archive(self):
        payload = {
            "officialGames": 120,
            "extraGames": 2,
            "games": self.games,
        }
        self.archive_path.write_text(
            "window.SPL_ARCHIVE_GAMES = " + json.dumps(payload, ensure_ascii=False) + ";\n",
            encoding="utf-8",
        )

    def record(self, game, *, names=None, ref=None, log=None):
        return {
            "ref": game["id"] if ref is None else ref,
            "name": [seat["account"] for seat in game["seats"]] if names is None else names,
            "log": [[1]] if log is None else log,
        }

    def write_cache(self, game, *, filename=None, **overrides):
        payload = self.record(game, **overrides)
        path = self.cache_dir / (filename or (game["id"] + ".json"))
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def write_standard(self):
        for game in self.official[:75] + self.extra:
            self.write_cache(game)


class FetchArchiveInventoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture = ArchiveFixture(Path(self.temp.name))

    def inventory(self):
        return fetch.inventory(self.fixture.archive_path, self.fixture.cache_dir)

    def write_payload(self, payload):
        self.fixture.archive_path.write_text(
            "window.SPL_ARCHIVE_GAMES = " + json.dumps(payload, ensure_ascii=False) + ";\n",
            encoding="utf-8",
        )

    def _fresh_fixture(self):
        root = Path(tempfile.mkdtemp(dir=self.temp.name))
        return ArchiveFixture(root)

    def test_archive_rejects_invalid_game_records(self):
        cases = {
            "non_dict_game": lambda games: games.append("bad"),
            "missing_id": lambda games: games[0].update(id=""),
            "missing_seat_object": lambda games: games[0]["seats"].__setitem__(0, "bad"),
            "wrong_seat_count": lambda games: games[0].update(seats=games[0]["seats"][:3]),
            "missing_account": lambda games: games[0]["seats"][0].pop("account"),
            "empty_account": lambda games: games[0]["seats"][0].update(account=""),
            "duplicate_account": lambda games: games[0]["seats"][1].update(
                account=games[0]["seats"][0]["account"]
            ),
            "non_bool_official": lambda games: games[0].update(official=1),
            "conflicting_stage": lambda games: games[0].update(
                official=False, stage="regular"
            ),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                fixture = self._fresh_fixture()
                mutate(fixture.games)
                fixture.write_archive()
                with self.assertRaises(fetch.ArchiveError):
                    fetch.load_archive(fixture.archive_path)

    def test_archive_requires_valid_declared_counts(self):
        base = {
            "officialGames": 120,
            "extraGames": 2,
            "games": copy.deepcopy(self.fixture.games),
        }
        cases = {
            "missing_official": lambda payload: payload.pop("officialGames"),
            "missing_extra": lambda payload: payload.pop("extraGames"),
            "string_official": lambda payload: payload.update(officialGames="120"),
            "bool_extra": lambda payload: payload.update(extraGames=True),
            "negative_extra": lambda payload: payload.update(extraGames=-1),
            "official_mismatch": lambda payload: payload.update(officialGames=119),
            "extra_mismatch": lambda payload: payload.update(extraGames=1),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                payload = copy.deepcopy(base)
                mutate(payload)
                self.write_payload(payload)
                with self.assertRaises(fetch.ArchiveError):
                    fetch.load_archive(self.fixture.archive_path)

    def test_archive_file_safety_and_explicit_errors(self):
        missing = self.fixture.root / "missing-archive.js"
        with self.assertRaisesRegex(fetch.ArchiveError, "does not exist"):
            fetch.load_archive(missing)

        with self.assertRaisesRegex(fetch.ArchiveError, "regular file"):
            fetch.load_archive(self.fixture.root)

        with mock.patch.object(
            Path,
            "lstat",
            autospec=True,
            return_value=types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777),
        ):
            with self.assertRaisesRegex(fetch.ArchiveError, "symbolic link"):
                fetch.load_archive(self.fixture.archive_path)

        with mock.patch.object(
            Path,
            "lstat",
            autospec=True,
            return_value=types.SimpleNamespace(st_mode=stat.S_IFIFO | 0o600),
        ):
            with self.assertRaisesRegex(fetch.ArchiveError, "regular file"):
                fetch.load_archive(self.fixture.archive_path)

        with mock.patch.object(
            Path, "read_text", autospec=True, side_effect=PermissionError("denied")
        ):
            with self.assertRaisesRegex(fetch.ArchiveError, "cannot read"):
                fetch.load_archive(self.fixture.archive_path)

    def test_cache_path_checks_every_component(self):
        nested = self.fixture.root / "nested" / "cache"
        nested.mkdir(parents=True)
        self.fixture.write_cache(self.fixture.official[0])
        (nested / (self.fixture.official[0]["id"] + ".json")).write_text(
            json.dumps(self.fixture.record(self.fixture.official[0])), encoding="utf-8"
        )
        inv = fetch.inventory(self.fixture.archive_path, nested)
        self.assertEqual(inv.official_present_count, 1)

        with self.assertRaisesRegex(fetch.ArchiveError, "does not exist"):
            fetch.inventory(self.fixture.archive_path, self.fixture.root / "missing" / "cache")

        not_dir = self.fixture.root / "not-a-directory"
        not_dir.write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(fetch.ArchiveError, "not a directory"):
            fetch.inventory(self.fixture.archive_path, not_dir)

        target = self.fixture.root / "outside"
        target.mkdir()
        (target / "cache").mkdir()
        parent_link = self.fixture.root / "parent-link"
        final_link = self.fixture.root / "final-link"
        middle_parent = self.fixture.root / "middle"
        middle_parent.mkdir()
        middle_link = middle_parent / "link"
        try:
            os.symlink(target, parent_link, target_is_directory=True)
            os.symlink(target / "cache", final_link, target_is_directory=True)
            os.symlink(target, middle_link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is not available")

        with self.assertRaisesRegex(fetch.ArchiveError, "symbolic link"):
            fetch.inventory(self.fixture.archive_path, parent_link / "cache")
        with self.assertRaisesRegex(fetch.ArchiveError, "symbolic link"):
            fetch.inventory(self.fixture.archive_path, final_link)
        with self.assertRaisesRegex(fetch.ArchiveError, "symbolic link"):
            fetch.inventory(self.fixture.archive_path, middle_link / "cache")

    def test_cache_path_rejects_simulated_symlink_components(self):
        root = self.fixture.root
        final_dir = root / "simulated-final"
        final_dir.mkdir()
        parent_dir = root / "simulated-parent"
        (parent_dir / "cache").mkdir(parents=True)
        middle_dir = root / "simulated-middle"
        (middle_dir / "link" / "cache").mkdir(parents=True)
        real_lstat = Path.lstat

        cases = [
            ("final", final_dir, final_dir),
            ("parent", parent_dir / "cache", parent_dir),
            ("middle", middle_dir / "link" / "cache", middle_dir / "link"),
        ]
        for name, cache_dir, symlink_path in cases:
            with self.subTest(name=name):

                def lstat(path_obj):
                    if path_obj == symlink_path:
                        return types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)
                    return real_lstat(path_obj)

                with mock.patch.object(Path, "lstat", lstat):
                    with self.assertRaisesRegex(fetch.ArchiveError, "symbolic link"):
                        fetch.inventory(self.fixture.archive_path, cache_dir)

    def test_archive_duplicate_uuid_is_rejected_globally(self):
        cross = self._fresh_fixture()
        cross.extra[0]["id"] = cross.official[0]["id"]
        cross.write_archive()
        with self.assertRaises(fetch.ArchiveError):
            fetch.load_archive(cross.archive_path)

        same = self._fresh_fixture()
        same.extra[1]["id"] = same.extra[0]["id"]
        same.write_archive()
        with self.assertRaises(fetch.ArchiveError):
            fetch.load_archive(same.archive_path)

    def test_invalid_cache_is_reported_and_excluded_from_plan(self):
        cases = {
            "corrupt_json": ("cache_invalid_json", lambda path: path.write_text("{")),
            "non_object": ("record_invalid", lambda path: path.write_text("null")),
            "ref_mismatch": (
                "ref_mismatch",
                lambda path: path.write_text(
                    json.dumps(
                        self.fixture.record(
                            self.fixture.official[0], ref="different-ref"
                        )
                    ),
                    encoding="utf-8",
                ),
            ),
            "name_mismatch": (
                "name_mismatch",
                lambda path: path.write_text(
                    json.dumps(
                        self.fixture.record(
                            self.fixture.official[0],
                            names=[
                                seat["account"]
                                for seat in self.fixture.official[0]["seats"][:3]
                            ]
                            + ["wrong-account"],
                        )
                    ),
                    encoding="utf-8",
                ),
            ),
            "empty_log": (
                "log_empty",
                lambda path: path.write_text(
                    json.dumps(self.fixture.record(self.fixture.official[0], log=[])),
                    encoding="utf-8",
                ),
            ),
        }
        for name, (code, mutate) in cases.items():
            with self.subTest(name=name):
                for path in self.fixture.cache_dir.iterdir():
                    if path.is_file():
                        path.unlink()
                self.fixture.write_standard()
                game = self.fixture.official[0]
                mutate(self.fixture.cache_dir / (game["id"] + ".json"))
                inv = self.inventory()
                self.assertEqual(inv.official_present_count, 74)
                self.assertEqual(inv.official_invalid_count, 1)
                self.assertEqual(inv.official_missing_count, 45)
                self.assertIn(code, inv.issue_codes())
                self.assertEqual(len(fetch.plan_missing(inv)), 45)
                self.assertNotIn(game["id"], fetch.plan_missing(inv))
                self.assertEqual(fetch.plan_missing(inv, uuid=game["id"]), [])
                data = inv.to_dict()
                self.assertEqual(data["valid_cached"], 74)
                self.assertEqual(data["missing"], 45)
                self.assertEqual(data["invalid_cached"], 1)
                self.assertEqual(data["extra_cached"], 2)

    def test_normal_counts_and_semantic_json(self):
        self.fixture.write_standard()
        inv = self.inventory()
        self.assertEqual(inv.valid_cached_count, 75)
        self.assertEqual(inv.missing_count, 45)
        self.assertEqual(inv.invalid_cached_count, 0)
        self.assertEqual(inv.extra_cached_count, 2)
        data = inv.to_dict()
        self.assertEqual(
            (data["valid_cached"], data["missing"], data["invalid_cached"], data["extra_cached"]),
            (75, 45, 0, 2),
        )

    def test_file_safety_rejects_directory_and_non_json_entries(self):
        game = self.fixture.official[0]
        (self.fixture.cache_dir / (game["id"] + ".json")).mkdir()
        (self.fixture.cache_dir / "note.txt").write_text("x", encoding="utf-8")
        inv = self.inventory()
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertEqual(inv.official_present_count, 0)
        self.assertIn(game["id"], inv.official_invalid)
        self.assertIn("cache_file_not_regular", inv.issue_codes())
        self.assertIn("cache_extension_invalid", inv.issue_codes())
        self.assertIn("note.txt", inv.orphan_files)

    def test_symlink_cache_is_rejected_without_following_it(self):
        game = self.fixture.official[0]
        target = self.fixture.root / "outside-valid.json"
        target.write_text(
            json.dumps(self.fixture.record(game)),
            encoding="utf-8",
        )
        link = self.fixture.cache_dir / (game["id"] + ".json")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is not available")
        inv = self.inventory()
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertIn("cache_symlink", inv.issue_codes())

    def test_special_cache_file_modes_are_rejected(self):
        path = self.fixture.cache_dir / "entry.json"
        for mode, expected_code in (
            (stat.S_IFLNK | 0o777, "cache_symlink"),
            (stat.S_IFIFO | 0o600, "cache_file_not_regular"),
        ):
            with self.subTest(mode=mode), mock.patch.object(Path, "lstat", autospec=True) as lstat:
                lstat.return_value = types.SimpleNamespace(st_mode=mode)
                issues, can_read = fetch._cache_entry_issues(path, "official")
                self.assertFalse(can_read)
                self.assertEqual(issues[0]["code"], expected_code)

    def test_plan_cli_warns_when_invalid_caches_exist(self):
        self.fixture.write_standard()
        game = self.fixture.official[0]
        (self.fixture.cache_dir / (game["id"] + ".json")).write_text(
            "{",
            encoding="utf-8",
        )
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = fetch.main(
                [
                    "plan",
                    "--archive",
                    str(self.fixture.archive_path),
                    "--cache-dir",
                    str(self.fixture.cache_dir),
                    "--limit",
                    "3",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("warning:", errors.getvalue())
        self.assertEqual(output.getvalue().splitlines()[0], "plan: 3 missing official games")

    def test_classification_and_counts(self):
        self.fixture.write_standard()
        inv = self.inventory()
        self.assertEqual((inv.official_total, inv.extra_total), (120, 2))
        self.assertEqual(inv.cache_files, 77)
        self.assertEqual(inv.official_present_count, 75)
        self.assertEqual(inv.official_missing_count, 45)
        self.assertEqual(inv.extra_present_count, 2)
        self.assertEqual(inv.orphan_files, [])
        self.assertEqual(inv.duplicate_uuids, {})
        self.assertNotIn(self.fixture.extra[0]["id"], inv.official_missing)

    def test_name_order_is_compared_as_an_account_set(self):
        game = self.fixture.official[0]
        accounts = [seat["account"] for seat in game["seats"]]
        self.fixture.write_cache(game, names=list(reversed(accounts)))
        inv = self.inventory()
        self.assertEqual(inv.official_present_count, 1)
        self.assertNotIn("name_mismatch", inv.issue_codes())
        self.assertEqual(inv.checks[0].issues, [])

    def test_ref_mismatch_is_reported(self):
        game = self.fixture.official[0]
        self.fixture.write_cache(game, ref="different-ref")
        inv = self.inventory()
        self.assertIn("ref_mismatch", inv.issue_codes())
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertEqual(inv.official_missing_count, 119)

    def test_name_problems_are_reported(self):
        game = self.fixture.official[0]
        accounts = [seat["account"] for seat in game["seats"]]
        cases = {
            "name_missing": {"names": None},
            "name_count_invalid": {"names": accounts[:3]},
            "name_duplicate": {"names": [accounts[0], accounts[0], accounts[1], accounts[2]]},
            "name_mismatch": {"names": [accounts[0], accounts[1], accounts[2], "wrong-account"]},
        }
        for expected_code, overrides in cases.items():
            with self.subTest(code=expected_code):
                for path in self.fixture.cache_dir.glob("*.json"):
                    path.unlink()
                if expected_code == "name_missing":
                    payload = self.fixture.record(game)
                    payload.pop("name")
                    (self.fixture.cache_dir / (game["id"] + ".json")).write_text(
                        json.dumps(payload), encoding="utf-8"
                    )
                else:
                    self.fixture.write_cache(game, **overrides)
                codes = self.inventory().issue_codes()
                self.assertIn(expected_code, codes)

    def test_empty_log_is_reported(self):
        game = self.fixture.official[0]
        self.fixture.write_cache(game, log=[])
        inv = self.inventory()
        self.assertIn("log_empty", inv.issue_codes())
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)

    def test_related_cache_files_are_classified_exclusively(self):
        game = self.fixture.official[0]
        other = self.fixture.official[1]

        def clear_cache():
            for path in self.fixture.cache_dir.iterdir():
                if path.is_file():
                    path.unlink()

        cases = {
            "only_json": [lambda: self.fixture.write_cache(game)],
            "only_txt": [
                lambda: (self.fixture.cache_dir / (game["id"] + ".txt")).write_text(
                    json.dumps(self.fixture.record(game)), encoding="utf-8"
                )
            ],
            "json_and_txt": [
                lambda: self.fixture.write_cache(game),
                lambda: (self.fixture.cache_dir / (game["id"] + ".txt")).write_text(
                    json.dumps(self.fixture.record(game)), encoding="utf-8"
                ),
            ],
            "only_uppercase_json": [
                lambda: (self.fixture.cache_dir / (game["id"] + ".JSON")).write_text(
                    json.dumps(self.fixture.record(game)), encoding="utf-8"
                )
            ],
        }
        for name, writers in cases.items():
            with self.subTest(name=name):
                clear_cache()
                for writer in writers:
                    writer()
                inv = self.inventory()
                if name == "only_json":
                    expected_valid, expected_invalid = 1, 0
                else:
                    expected_valid, expected_invalid = 0, 1
                self.assertEqual(inv.official_present_count, expected_valid)
                self.assertEqual(inv.official_invalid_count, expected_invalid)
                self.assertEqual(inv.official_missing_count, 120 - expected_valid - expected_invalid)
                self.assertEqual(
                    inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count,
                    inv.official_total,
                )
                self.assertFalse(set(inv.official_present) & set(inv.official_invalid))
                self.assertFalse(set(inv.official_present) & set(inv.official_missing))
                self.assertFalse(set(inv.official_invalid) & set(inv.official_missing))

        if os.name != "nt":
            clear_cache()
            self.fixture.write_cache(game)
            (self.fixture.cache_dir / (game["id"] + ".JSON")).write_text(
                json.dumps(self.fixture.record(game)), encoding="utf-8"
            )
            inv = self.inventory()
            self.assertEqual(inv.official_present_count, 0)
            self.assertEqual(inv.official_invalid_count, 1)
            self.assertEqual(inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count, 120)

        class FakeCachePath:
            def __init__(self, name, payload):
                self.name = name
                self._payload = json.dumps(payload)

            @property
            def stem(self):
                return Path(self.name).stem

            @property
            def suffix(self):
                return Path(self.name).suffix

            def lstat(self):
                return types.SimpleNamespace(st_mode=stat.S_IFREG | 0o644)

            def read_text(self, encoding="utf-8"):
                return self._payload

            def __str__(self):
                return self.name

        with mock.patch.object(
            Path,
            "iterdir",
            autospec=True,
            return_value=[
                FakeCachePath(game["id"] + ".json", self.fixture.record(game)),
                FakeCachePath(game["id"] + ".JSON", self.fixture.record(game)),
            ],
        ):
            inv = self.inventory()
        self.assertEqual(inv.cache_files, 2)
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertEqual(inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count, 120)

        clear_cache()
        self.fixture.write_cache(game)
        (self.fixture.cache_dir / (game["id"] + ".txt")).write_text("not json", encoding="utf-8")
        self.fixture.write_cache(other)
        in_mix = self.inventory()
        self.assertEqual(in_mix.official_present_count, 1)
        self.assertEqual(in_mix.official_invalid_count, 1)
        self.assertEqual(in_mix.missing_count, 118)

    def test_duplicate_ref_invalidates_all_related_official_uuids(self):
        game = self.fixture.official[0]
        second = self.fixture.official[1]
        self.fixture.write_cache(game)
        self.fixture.write_cache(game, filename="orphan-cache.json")
        inv = self.inventory()
        self.assertIn("orphan-cache.json", inv.orphan_files)
        self.assertIn("duplicate_cache_ref", inv.issue_codes())
        self.assertIn(game["id"], inv.duplicate_uuids)
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertIn(game["id"], inv.official_invalid)
        self.assertEqual(
            inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count,
            inv.official_total,
        )

        for path in self.fixture.cache_dir.iterdir():
            if path.is_file():
                path.unlink()
        self.fixture.write_cache(game)
        self.fixture.write_cache(second, ref=game["id"])
        inv = self.inventory()
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 2)
        self.assertIn(game["id"], inv.official_invalid)
        self.assertIn(second["id"], inv.official_invalid)
        self.assertEqual(
            inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count,
            inv.official_total,
        )

        for path in self.fixture.cache_dir.iterdir():
            if path.is_file():
                path.unlink()
        self.fixture.write_cache(game, filename="orphan-a.json")
        self.fixture.write_cache(game, filename="orphan-b.json")
        inv = self.inventory()
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertIn(game["id"], inv.official_invalid)
        self.assertEqual(
            inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count,
            inv.official_total,
        )

        for path in self.fixture.cache_dir.iterdir():
            if path.is_file():
                path.unlink()
        self.fixture.write_cache(game)
        (self.fixture.cache_dir / (game["id"] + ".txt")).write_text("x", encoding="utf-8")
        self.fixture.write_cache(game, filename="orphan-cache.json")
        inv = self.inventory()
        self.assertEqual(inv.official_present_count, 0)
        self.assertEqual(inv.official_invalid_count, 1)
        self.assertIn("duplicate_cache_ref", inv.issue_codes())
        self.assertEqual(
            inv.valid_cached_count + inv.invalid_cached_count + inv.missing_count,
            inv.official_total,
        )

    def test_plan_limit_uuid_and_filters(self):
        self.fixture.write_standard()
        inv = self.inventory()
        missing = inv.official_missing
        self.assertEqual(len(fetch.plan_missing(inv)), 45)
        self.assertEqual(fetch.plan_missing(inv, limit=5), missing[:5])
        self.assertEqual(fetch.plan_missing(inv, uuid=missing[0]), [missing[0]])
        self.assertEqual(fetch.plan_missing(inv, uuid=self.fixture.official[0]["id"]), [])
        with self.assertRaises(fetch.PlanError):
            fetch.plan_missing(inv, uuid="unknown-uuid")
        self.assertEqual(fetch.plan_missing(inv, limit=0), [])

    def test_inventory_and_plan_do_not_modify_any_files(self):
        self.fixture.write_standard()

        def snapshot():
            paths = sorted(self.fixture.root.rglob("*"))
            return {
                str(path.relative_to(self.fixture.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in paths
                if path.is_file()
            }

        before = snapshot()
        inv = self.inventory()
        fetch.plan_missing(inv, limit=10)
        fetch.inventory(self.fixture.archive_path, self.fixture.cache_dir)
        self.assertEqual(snapshot(), before)

    def test_cli_plan_after_subcommand_options(self):
        self.fixture.write_standard()
        output = io.StringIO()
        with redirect_stdout(output):
            code = fetch.main(
                [
                    "plan",
                    "--archive",
                    str(self.fixture.archive_path),
                    "--cache-dir",
                    str(self.fixture.cache_dir),
                    "--limit",
                    "3",
                ]
            )
        self.assertEqual(code, 0)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[0], "plan: 3 missing official games")
        self.assertEqual(len(lines), 4)

    def test_no_network_or_tensoul_imports(self):
        self.assertNotIn("tensoul", sys.modules)
        self.assertNotIn("tensoul_py_ng", sys.modules)


if __name__ == "__main__":
    unittest.main()
