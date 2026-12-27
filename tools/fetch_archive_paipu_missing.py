#!/usr/bin/env python3
"""Read-only inventory and planning for missing SSPU archive replays.

This tool intentionally never logs in, imports a network client, downloads, or
writes cache files. ``inventory`` validates the archive metadata and the local
cache directory; ``plan`` prints only official UUIDs that have no cache file.

A cache file with a broken JSON payload, bad identity, wrong account list, or
empty log is reported as ``invalid_cached`` and is never treated as a missing
download candidate.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ARCHIVE = ROOT / "data" / "archive-games.js"
DEFAULT_CACHE = ROOT / "data" / "paipu-cache"
ARCHIVE_MARKER = "window.SPL_ARCHIVE_GAMES"
ARCHIVE_STAGES = frozenset({"regular", "semifinal", "final", "extra"})


class ArchiveError(ValueError):
    """The archive metadata or expected files cannot be trusted."""


class PlanError(ValueError):
    """A plan filter does not describe an official game UUID."""


@dataclass
class CacheCheck:
    path: str
    uuid: str
    kind: str
    issues: list[dict[str, str]] = field(default_factory=list)
    classification: str = "invalid_cached"


@dataclass
class Inventory:
    cache_dir: str
    archive_path: str
    archive_expected_official: int | None
    archive_expected_extra: int | None
    official_total: int
    extra_total: int
    cache_files: int
    official_present: list[str]
    official_missing: list[str]
    official_invalid: list[str]
    extra_present: list[str]
    extra_invalid: list[str]
    orphan_files: list[str]
    duplicate_uuids: dict[str, list[str]]
    checks: list[CacheCheck]
    issues: list[dict[str, str]]

    @property
    def official_present_count(self) -> int:
        return len(self.official_present)

    @property
    def official_missing_count(self) -> int:
        return len(self.official_missing)

    @property
    def official_invalid_count(self) -> int:
        return len(self.official_invalid)

    @property
    def extra_present_count(self) -> int:
        return len(self.extra_present)

    @property
    def extra_invalid_count(self) -> int:
        return len(self.extra_invalid)

    @property
    def valid_cached(self) -> list[str]:
        return self.official_present

    @property
    def missing(self) -> list[str]:
        return self.official_missing

    @property
    def invalid_cached(self) -> list[str]:
        return self.official_invalid

    @property
    def valid_cached_count(self) -> int:
        return self.official_present_count

    @property
    def missing_count(self) -> int:
        return self.official_missing_count

    @property
    def invalid_cached_count(self) -> int:
        return self.official_invalid_count

    @property
    def extra_cached_count(self) -> int:
        return self.extra_present_count

    def issue_codes(self) -> set[str]:
        codes = {issue["code"] for issue in self.issues}
        for check in self.checks:
            codes.update(issue["code"] for issue in check.issues)
        return codes

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.update(
            {
                "valid_cached": self.valid_cached_count,
                "missing": self.missing_count,
                "invalid_cached": self.invalid_cached_count,
                "extra_cached": self.extra_cached_count,
                "valid_cached_uuids": list(self.official_present),
                "missing_uuids": list(self.official_missing),
                "invalid_cached_uuids": list(self.official_invalid),
            }
        )
        return data


def _is_extra(game: dict[str, Any]) -> bool:
    official = game.get("official")
    if not isinstance(official, bool):
        raise ArchiveError("archive game official must be a boolean")
    return not official


def _game_id(game: dict[str, Any]) -> str:
    value = game.get("id")
    if not isinstance(value, str) or not value.strip():
        raise ArchiveError("archive game is missing a non-empty id")
    return value


def _expected_accounts(game: dict[str, Any]) -> list[str]:
    seats = game.get("seats")
    if not isinstance(seats, list) or len(seats) != 4:
        raise ArchiveError("archive game seats must contain exactly four seats")
    accounts: list[str] = []
    for index, seat in enumerate(seats):
        if not isinstance(seat, dict):
            raise ArchiveError(f"archive game seat {index} must be an object")
        account = seat.get("account")
        if not isinstance(account, str) or not account.strip():
            raise ArchiveError(f"archive game seat {index} has an invalid account")
        accounts.append(account)
    if len(set(accounts)) != 4:
        raise ArchiveError("archive game seat accounts must be unique")
    return accounts


def _validate_game(game: Any, index: int, path: Path) -> tuple[str, str, list[str]]:
    if not isinstance(game, dict):
        raise ArchiveError(f"archive games[{index}] must be an object: {path}")
    game_id = _game_id(game)
    official = game.get("official")
    if not isinstance(official, bool):
        raise ArchiveError(
            f"archive game {game_id!r} has non-boolean official: {official!r}"
        )
    stage = game.get("stage")
    if not isinstance(stage, str) or stage not in ARCHIVE_STAGES:
        raise ArchiveError(
            f"archive game {game_id!r} has invalid stage: {stage!r}"
        )
    expected_official = stage != "extra"
    if official != expected_official:
        raise ArchiveError(
            f"archive game {game_id!r} has conflicting official={official!r} "
            f"and stage={stage!r}"
        )
    accounts = _expected_accounts(game)
    category = "official" if official else "extra"
    return game_id, category, accounts


def load_archive(path: Path = DEFAULT_ARCHIVE) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parse and strictly validate the generated archive metadata."""
    path = Path(path)
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise ArchiveError(f"archive metadata does not exist: {path}") from exc
    except OSError as exc:
        raise ArchiveError(f"cannot stat archive metadata: {path}: {exc}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise ArchiveError(f"archive metadata must not be a symbolic link: {path}")
    if not stat.S_ISREG(info.st_mode):
        raise ArchiveError(f"archive metadata must be a regular file: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise ArchiveError(f"archive metadata is not valid UTF-8: {path}: {exc}") from exc
    except OSError as exc:
        raise ArchiveError(f"cannot read archive metadata: {path}: {exc}") from exc
    marker = text.find(ARCHIVE_MARKER)
    if marker < 0:
        raise ArchiveError(f"{ARCHIVE_MARKER} not found in {path}")
    equals = text.find("=", marker)
    start = text.find("{", equals + 1)
    if equals < 0 or start < 0:
        raise ArchiveError(f"archive assignment is malformed: {path}")
    try:
        data, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        raise ArchiveError(f"archive JSON is malformed: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ArchiveError(f"archive metadata must be a JSON object: {path}")
    games = data.get("games")
    if not isinstance(games, list):
        raise ArchiveError(f"archive metadata has no valid games list: {path}")

    expected_official = data.get("officialGames")
    expected_extra = data.get("extraGames")
    for field_name, expected in (
        ("officialGames", expected_official),
        ("extraGames", expected_extra),
    ):
        if not isinstance(expected, int) or isinstance(expected, bool) or expected < 0:
            raise ArchiveError(
                f"archive {field_name} must be a non-negative integer: {expected!r}"
            )

    seen: dict[str, str] = {}
    counts = {"official": 0, "extra": 0}
    validated: list[dict[str, Any]] = []
    for index, game in enumerate(games):
        game_id, category, _accounts = _validate_game(game, index, path)
        if game_id in seen:
            raise ArchiveError(
                f"archive UUID {game_id!r} is duplicated across "
                f"{seen[game_id]} and {category}"
            )
        seen[game_id] = category
        counts[category] += 1
        validated.append(game)

    if counts["official"] != expected_official:
        raise ArchiveError(
            f"archive officialGames says {expected_official}, "
            f"but {counts['official']} official games were parsed"
        )
    if counts["extra"] != expected_extra:
        raise ArchiveError(
            f"archive extraGames says {expected_extra}, "
            f"but {counts['extra']} extra games were parsed"
        )
    return data, validated


def _issue(
    code: str,
    message: str,
    *,
    uuid: str | None = None,
    path: str | None = None,
) -> dict[str, str]:
    issue = {"code": code, "message": message}
    if uuid is not None:
        issue["uuid"] = uuid
    if path is not None:
        issue["path"] = path
    return issue


def _check_name(
    record: dict[str, Any],
    game: dict[str, Any],
    uuid: str,
    issues: list[dict[str, str]],
) -> None:
    names = record.get("name")
    if names is None:
        issues.append(_issue("name_missing", "cache record has no name list", uuid=uuid))
        return
    if not isinstance(names, list) or len(names) != 4:
        issues.append(
            _issue(
                "name_count_invalid",
                f"name must be a list of four accounts, got {names!r}",
                uuid=uuid,
            )
        )
        return
    if any(not isinstance(item, str) or not item.strip() for item in names):
        issues.append(
            _issue("name_invalid", f"name contains an invalid account: {names!r}", uuid=uuid)
        )
        return
    if len(set(names)) != 4:
        issues.append(
            _issue(
                "name_duplicate",
                f"name contains duplicate accounts: {names!r}",
                uuid=uuid,
            )
        )
        return

    expected = _expected_accounts(game)
    if set(names) != set(expected):
        issues.append(
            _issue(
                "name_mismatch",
                "cache account set does not match archive seat account set "
                f"(expected {sorted(expected)!r}, got {sorted(names)!r})",
                uuid=uuid,
            )
        )


def _check_record(
    record: Any,
    game: dict[str, Any],
    uuid: str,
) -> tuple[list[dict[str, str]], str | None]:
    issues: list[dict[str, str]] = []
    if not isinstance(record, dict):
        return [
            _issue("record_invalid", "cache file is not a JSON object", uuid=uuid)
        ], None

    ref = record.get("ref")
    if not isinstance(ref, str) or not ref:
        issues.append(_issue("ref_missing", "cache record has no non-empty ref", uuid=uuid))
    elif ref != uuid:
        issues.append(
            _issue(
                "ref_mismatch",
                f"cache ref {ref!r} does not match archive UUID {uuid!r}",
                uuid=uuid,
            )
        )

    _check_name(record, game, uuid, issues)

    log = record.get("log")
    if not isinstance(log, list) or not log:
        issues.append(_issue("log_empty", "cache record log is empty or not a list", uuid=uuid))
    elif any(not isinstance(item, (list, dict)) for item in log):
        issues.append(
            _issue(
                "log_invalid_structure",
                "cache record log contains a non-object/non-list entry",
                uuid=uuid,
            )
        )

    return issues, ref if isinstance(ref, str) and ref else None


def _cache_entry_issues(
    path: Path,
    category: str,
) -> tuple[list[dict[str, str]], bool]:
    """Return stat-level safety issues and whether the entry is a regular file."""
    try:
        info = path.lstat()
    except OSError as exc:
        return [
            _issue(
                "cache_stat_failed",
                f"cannot stat cache entry: {exc}",
                path=str(path),
            )
        ], False
    if stat.S_ISLNK(info.st_mode):
        return [
            _issue(
                "cache_symlink",
                "cache entry is a symbolic link; refusing to read it",
                path=str(path),
            )
        ], False
    if not stat.S_ISREG(info.st_mode):
        return [
            _issue(
                "cache_file_not_regular",
                "cache entry is not a regular file",
                path=str(path),
            )
        ], False
    if path.suffix != ".json":
        return [
            _issue(
                "cache_extension_invalid",
                "cache entry must have a .json filename",
                path=str(path),
            )
        ], False
    return [], True


def _validate_cache_directory(cache_dir: Path) -> Path:
    """Validate every existing component without resolving symlinks."""
    supplied = Path(cache_dir)
    if not supplied.is_absolute():
        supplied = Path.cwd() / supplied
    if any(part == ".." for part in supplied.parts):
        raise ArchiveError(f"cache path must not contain '..': {cache_dir}")
    path = Path(os.path.normpath(str(supplied)))
    if not path.is_absolute():
        path = Path.cwd() / path
    current = Path(path.anchor) if path.anchor else Path()
    for part in path.parts:
        if part == path.anchor:
            continue
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError as exc:
            raise ArchiveError(f"cache path does not exist: {current}") from exc
        except OSError as exc:
            raise ArchiveError(f"cannot stat cache path component: {current}: {exc}") from exc
        if stat.S_ISLNK(info.st_mode):
            raise ArchiveError(f"cache path contains a symbolic link: {current}")
        is_final = current == path
        if is_final:
            if not stat.S_ISDIR(info.st_mode):
                raise ArchiveError(f"cache directory is not a directory: {current}")
        elif not stat.S_ISDIR(info.st_mode):
            raise ArchiveError(f"cache path component is not a directory: {current}")
    return path


def inventory(
    archive_path: Path = DEFAULT_ARCHIVE,
    cache_dir: Path = DEFAULT_CACHE,
) -> Inventory:
    """Read archive metadata and cache files without writing anything."""
    data, games = load_archive(archive_path)
    official_by_id: dict[str, dict[str, Any]] = {}
    extra_by_id: dict[str, dict[str, Any]] = {}
    for game in games:
        uuid = _game_id(game)
        (extra_by_id if _is_extra(game) else official_by_id)[uuid] = game

    cache_path = _validate_cache_directory(cache_dir)
    try:
        paths = sorted(cache_path.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        raise ArchiveError(f"cannot scan cache directory: {cache_path}: {exc}") from exc

    official_valid: set[str] = set()
    official_invalid: set[str] = set()
    extra_valid: set[str] = set()
    extra_invalid: set[str] = set()
    official_seen: set[str] = set()
    extra_seen: set[str] = set()
    orphan_files: list[str] = []
    duplicate_uuids: dict[str, list[str]] = {}
    ref_occurrences: dict[str, list[str]] = {}
    checks: list[CacheCheck] = []
    entries: list[dict[str, Any]] = []
    official_entries: dict[str, list[dict[str, Any]]] = {}
    extra_entries: dict[str, list[dict[str, Any]]] = {}

    for path in paths:
        stem = path.stem
        is_official = stem in official_by_id
        is_extra = stem in extra_by_id
        kind = "official" if is_official else "extra" if is_extra else "orphan"
        if is_official:
            official_seen.add(stem)
        elif is_extra:
            extra_seen.add(stem)

        issues, can_read = _cache_entry_issues(path, kind)
        record: Any = None
        ref: str | None = None
        if can_read:
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                issues.append(
                    _issue(
                        "cache_unreadable",
                        f"cannot read cache file: {exc}",
                        uuid=stem,
                        path=str(path),
                    )
                )
            except UnicodeError as exc:
                issues.append(
                    _issue(
                        "cache_decode_error",
                        f"cannot decode cache file as UTF-8: {exc}",
                        uuid=stem,
                        path=str(path),
                    )
                )
            else:
                try:
                    record = json.loads(text)
                except json.JSONDecodeError as exc:
                    issues.append(
                        _issue(
                            "cache_invalid_json",
                            f"cannot parse cache JSON: {exc}",
                            uuid=stem,
                            path=str(path),
                        )
                    )

        if kind == "orphan":
            orphan_files.append(path.name)
            issues.append(
                _issue(
                    "orphan_cache",
                    f"cache file is not in archive metadata: {path.name}",
                    uuid=stem,
                    path=str(path),
                )
            )
            if isinstance(record, dict):
                candidate = record.get("ref")
                if isinstance(candidate, str) and candidate:
                    ref = candidate
            check = CacheCheck(str(path), stem, kind, issues, "orphan")
            checks.append(check)
            entries.append(
                {
                    "path": path,
                    "stem": stem,
                    "kind": kind,
                    "issues": issues,
                    "can_read": can_read,
                    "record": record,
                    "ref": ref,
                    "valid": False,
                    "check": check,
                }
            )
            if ref:
                ref_occurrences.setdefault(ref, []).append(path.name)
            continue

        if not isinstance(record, dict):
            if can_read and not any(
                issue["code"] == "cache_invalid_json" for issue in issues
            ):
                issues.append(
                    _issue(
                        "record_invalid",
                        "cache file is not a JSON object",
                        uuid=stem,
                        path=str(path),
                    )
                )
        elif can_read:
            game = official_by_id.get(stem) or extra_by_id[stem]
            record_issues, ref = _check_record(record, game, stem)
            issues.extend(record_issues)
            if ref:
                ref_occurrences.setdefault(ref, []).append(path.name)

        for issue in issues:
            issue.setdefault("path", str(path))

        valid = can_read and isinstance(record, dict) and not issues
        check = CacheCheck(
            str(path),
            stem,
            kind,
            issues,
            "valid_cached" if valid else "invalid_cached",
        )
        checks.append(check)
        entry = {
            "path": path,
            "stem": stem,
            "kind": kind,
            "issues": issues,
            "can_read": can_read,
            "record": record,
            "ref": ref,
            "valid": valid,
            "check": check,
        }
        entries.append(entry)
        if is_official:
            official_entries.setdefault(stem, []).append(entry)
        else:
            extra_entries.setdefault(stem, []).append(entry)

    duplicate_official: set[str] = set()
    duplicate_extra: set[str] = set()
    for ref, filenames in ref_occurrences.items():
        if len(filenames) > 1:
            duplicate_uuids.setdefault(ref, []).extend(filenames)
            if ref in official_by_id:
                duplicate_official.add(ref)
            elif ref in extra_by_id:
                duplicate_extra.add(ref)
            for entry in entries:
                if entry["ref"] != ref:
                    continue
                if entry["kind"] == "official":
                    duplicate_official.add(entry["stem"])
                elif entry["kind"] == "extra":
                    duplicate_extra.add(entry["stem"])
            checks.append(
                CacheCheck(
                    str(cache_path / filenames[0]),
                    ref,
                    "official" if ref in official_by_id else "extra",
                    [
                        _issue(
                            "duplicate_cache_ref",
                            f"cache ref {ref!r} occurs in multiple files: {filenames!r}",
                            uuid=ref,
                        )
                    ],
                    "invalid_cached",
                )
            )

    for uuid, group in official_entries.items():
        invalid = (
            uuid in duplicate_official
            or len(group) != 1
            or any(not entry["valid"] for entry in group)
        )
        if invalid:
            official_invalid.add(uuid)
            for entry in group:
                entry["check"].classification = "invalid_cached"
        elif group[0]["valid"]:
            official_valid.add(uuid)
        else:
            official_invalid.add(uuid)
            entry = group[0]
            entry["check"].classification = "invalid_cached"

    for uuid, group in extra_entries.items():
        invalid = (
            uuid in duplicate_extra
            or len(group) != 1
            or any(not entry["valid"] for entry in group)
        )
        if invalid:
            extra_invalid.add(uuid)
            for entry in group:
                entry["check"].classification = "invalid_cached"
        elif group[0]["valid"]:
            extra_valid.add(uuid)
        else:
            extra_invalid.add(uuid)
            entry = group[0]
            entry["check"].classification = "invalid_cached"

    official_invalid.update(duplicate_official)
    extra_invalid.update(duplicate_extra)
    official_present = [uuid for uuid in official_by_id if uuid in official_valid]
    official_invalid_list = [uuid for uuid in official_by_id if uuid in official_invalid]
    official_missing = [
        uuid
        for uuid in official_by_id
        if uuid not in official_valid and uuid not in official_invalid
    ]
    extra_present = [uuid for uuid in extra_by_id if uuid in extra_valid]
    extra_invalid_list = [uuid for uuid in extra_by_id if uuid in extra_invalid]
    if len(official_valid & official_invalid) or any(
        uuid in official_valid and uuid in official_missing for uuid in official_by_id
    ):
        raise AssertionError("official cache classification is not mutually exclusive")

    return Inventory(
        cache_dir=str(cache_path),
        archive_path=str(archive_path),
        archive_expected_official=data.get("officialGames"),
        archive_expected_extra=data.get("extraGames"),
        official_total=len(official_by_id),
        extra_total=len(extra_by_id),
        cache_files=len(paths),
        official_present=official_present,
        official_missing=official_missing,
        official_invalid=official_invalid_list,
        extra_present=extra_present,
        extra_invalid=extra_invalid_list,
        orphan_files=orphan_files,
        duplicate_uuids=duplicate_uuids,
        checks=checks,
        issues=[],
    )


def plan_missing(
    inv: Inventory,
    *,
    limit: int | None = None,
    uuid: str | None = None,
    archive_path: Path | None = None,
) -> list[str]:
    """Return missing official UUIDs in archive order, applying filters."""
    if limit is not None and limit < 0:
        raise PlanError("--limit must be non-negative")
    official_ids: list[str]
    if uuid is not None:
        _data, games = load_archive(archive_path or Path(inv.archive_path))
        official_ids = [
            _game_id(game)
            for game in games
            if not _is_extra(game)
        ]
        if uuid not in official_ids:
            raise PlanError(f"UUID is not an official archive game: {uuid}")
        if uuid not in inv.official_missing:
            return []
        selected = [uuid]
    else:
        selected = list(inv.official_missing)
    if limit is not None:
        selected = selected[:limit]
    return selected


def _print_inventory(inv: Inventory) -> None:
    print("archive path:", inv.archive_path)
    print("archive official/extra:", inv.official_total, inv.extra_total)
    print("archive declared official/extra:", inv.archive_expected_official, inv.archive_expected_extra)
    print("cache dir:", inv.cache_dir)
    print("cache files:", inv.cache_files)
    print("valid cached (official):", inv.valid_cached_count)
    print("missing (official):", inv.missing_count)
    print("invalid cached (official):", inv.invalid_cached_count)
    print("extra cached:", inv.extra_present_count)
    print("invalid cached (extra):", inv.extra_invalid_count)
    print("orphan files:", len(inv.orphan_files))
    print("duplicate UUIDs:", len(inv.duplicate_uuids))
    if inv.invalid_cached_count:
        print(
            f"WARNING: {inv.invalid_cached_count} official cache files are invalid; "
            "valid coverage is not the full official set and invalid files are not "
            "scheduled for automatic download."
        )
    if inv.orphan_files:
        print("orphans:")
        for name in inv.orphan_files:
            print("  " + name)
    if inv.issues:
        print("archive issues:")
        for issue in inv.issues:
            print(f"  {issue['code']}: {issue['message']}")
    problem_checks = [check for check in inv.checks if check.issues]
    if problem_checks:
        print("cache issues:")
        for check in problem_checks:
            for issue in check.issues:
                print(f"  {check.path}: {issue['code']}: {issue['message']}")
    print("missing official UUIDs:")
    for uuid in inv.official_missing:
        print(uuid)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only missing archive replay inventory and plan (no login, no network)."
    )
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE, help="archive-games.js path")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="cache directory path")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    sub = parser.add_subparsers(dest="command", required=True)
    inventory_cmd = sub.add_parser("inventory", help="validate archive/cache and report counts")
    plan = sub.add_parser("plan", help="list missing official UUIDs; never fetches")
    plan.add_argument("--limit", type=int, default=None, help="maximum UUIDs to print")
    plan.add_argument("--uuid", default=None, help="only consider this official UUID")
    for command_parser in (inventory_cmd, plan):
        command_parser.add_argument("--archive", type=Path, default=argparse.SUPPRESS)
        command_parser.add_argument("--cache-dir", type=Path, default=argparse.SUPPRESS)
        command_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        inv = inventory(args.archive, args.cache_dir)
        if args.command == "inventory":
            if args.json:
                print(json.dumps(inv.to_dict(), ensure_ascii=False, indent=2))
            else:
                _print_inventory(inv)
            return 0
        if args.command == "plan":
            if inv.invalid_cached_count:
                print(
                    f"warning: {inv.invalid_cached_count} official cache files are invalid; "
                    "they are excluded from this plan",
                    file=sys.stderr,
                )
            selected = plan_missing(
                inv,
                limit=args.limit,
                uuid=args.uuid,
                archive_path=args.archive,
            )
            if args.json:
                print(
                    json.dumps(
                        {
                            "uuids": selected,
                            "count": len(selected),
                            "invalid_cached": inv.invalid_cached_count,
                            "valid_cached": inv.valid_cached_count,
                            "missing": inv.missing_count,
                        },
                        ensure_ascii=False,
                    )
                )
            else:
                print(f"plan: {len(selected)} missing official games")
                for uuid in selected:
                    print(uuid)
            return 0
    except (ArchiveError, PlanError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    raise SystemExit(main())
