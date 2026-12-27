"""Safe cache validation, atomic writes, and batch handling for archive fetches.

This module intentionally contains no network calls.  It reuses the read-only
archive/cache validation rules from ``fetch_archive_paipu_missing`` where
possible so the planner and the fetchers do not drift apart.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import stat as stat_module
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

try:
    from . import fetch_archive_paipu_missing as inventory
except ImportError:  # running tools/*.py directly
    import fetch_archive_paipu_missing as inventory


EXIT_OK = 0
EXIT_ERROR = 1
EXIT_STORAGE_LOW = 2
MAX_BATCH_SLEEP_SECONDS = 60.0


class PaipuFetchError(RuntimeError):
    """Base class for expected fetch failures (safe to show to the operator)."""


class UpstreamStorageLowError(PaipuFetchError):
    """The ninklang service has no storage; the whole batch must stop."""


class RateLimitError(PaipuFetchError):
    """The upstream service returned HTTP 429."""


class UpstreamProtectionError(PaipuFetchError):
    """The upstream service returned HTTP 409 or another access restriction."""


class CaptchaRequiredError(PaipuFetchError):
    """The public endpoint needs a human-provided captcha; no auto-solving."""


class UpstreamServiceError(PaipuFetchError):
    """The upstream service returned a 5xx response."""


class ProtocolError(PaipuFetchError):
    """The upstream response or request protocol was not understood."""


class RequestTimeoutError(PaipuFetchError):
    """A bounded result poll timed out."""


class NetworkError(PaipuFetchError):
    """A transport-level failure occurred."""


class NetworkTimeoutError(NetworkError):
    """DNS/connect/read timeout."""


class NetworkDNSError(NetworkError):
    """DNS resolution failed."""


class NetworkTLSError(NetworkError):
    """TLS handshake/verification failed."""


class CacheValidationError(PaipuFetchError):
    """A cache file or downloaded record did not match the expected format."""


class CacheExistsError(PaipuFetchError):
    """The target cache already exists; this fetcher never overwrites it."""


class CacheWriteError(PaipuFetchError):
    """The cache could not be completed atomically without risking overwrite."""


class SelectionError(PaipuFetchError):
    """A requested official UUID or cache path was invalid."""


def _error_parts(data: Any) -> tuple[str, str]:
    """Return only short error code/message values from an upstream body."""
    if not isinstance(data, dict):
        return "", ""
    error = data.get("error")
    code = ""
    message = ""
    if isinstance(error, dict):
        code = str(error.get("code") or error.get("type") or "")
        message = str(error.get("message") or "")
    elif isinstance(error, str):
        code = error
    if not code:
        code = str(data.get("code") or "")
    if not message:
        message = str(data.get("message") or "")
    return code[:80], message[:240]


def is_storage_low(data: Any) -> bool:
    """Detect only an upstream error field containing the STORAGE_LOW sentinel.

    Do not scan arbitrary result/log values: player names or replay text can
    legitimately contain the same characters and must not trigger a batch-wide
    circuit breaker.
    """
    if not isinstance(data, dict):
        return False

    def exact(value: Any) -> bool:
        return isinstance(value, str) and value.strip().upper() == "STORAGE_LOW"

    if exact(data.get("code")) or exact(data.get("type")):
        return True
    error = data.get("error")
    if isinstance(error, str):
        return exact(error)
    if isinstance(error, dict):
        return exact(error.get("code")) or exact(error.get("type")) or exact(error.get("message"))
    return False


def storage_low_message() -> str:
    return (
        "上游 ninklang 返回 STORAGE_LOW（服务端存储空间不足），"
        "已停止整个批次；这不是本地磁盘错误。"
    )


def raise_if_storage_low(data: Any) -> None:
    if is_storage_low(data):
        raise UpstreamStorageLowError(storage_low_message())


def error_summary(data: Any) -> str:
    code, message = _error_parts(data)
    parts = [part for part in (code, message) if part]
    return " ".join(parts) or "上游返回了未说明的错误"


def raise_upstream_error(
    status: int,
    headers: dict | None = None,
    data: Any = None,
) -> None:
    """Classify an upstream HTTP/business error without retrying it."""
    raise_if_storage_low(data)
    code, _message = _error_parts(data)
    summary = error_summary(data)
    if status == 429:
        retry_after = ""
        if headers:
            retry_after = str(
                headers.get("Retry-After") or headers.get("retry-after") or ""
            )
        suffix = f" Retry-After={retry_after}" if retry_after else ""
        raise RateLimitError(f"上游请求被限流（HTTP 429）。{summary}{suffix}")
    if status == 409:
        raise UpstreamProtectionError(f"上游访问保护生效（HTTP 409）。{summary}")
    if status == 403 and code.upper() == "CAPTCHA_REJECTED":
        raise CaptchaRequiredError("上游拒绝了验证码（CAPTCHA_REJECTED）。")
    if status >= 500:
        raise UpstreamServiceError(f"上游服务错误（HTTP {status}）。{summary}")
    raise ProtocolError(f"上游请求失败（HTTP {status}）。{summary}")


def classify_network_error(reason: BaseException | None) -> NetworkError:
    """Turn a transport exception into a safe, typed error."""
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return NetworkTimeoutError("网络请求超时；未继续重试。")
    if isinstance(reason, socket.gaierror):
        return NetworkDNSError("DNS 解析失败；未继续重试。")
    if isinstance(reason, ssl.SSLError):
        return NetworkTLSError("TLS/SSL 连接失败；未继续重试。")
    name = type(reason).__name__ if reason is not None else "unknown"
    return NetworkError(f"网络连接失败（{name}）；未继续重试。")


def load_official_games(archive_path: Path) -> list[dict[str, Any]]:
    """Load and strictly validate official archive games."""
    _data, games = inventory.load_archive(Path(archive_path))
    return [game for game in games if game.get("official")]


def select_games(games: list[dict[str, Any]], uuid: str | None) -> list[dict[str, Any]]:
    """Select one official UUID, rejecting extras and unknown IDs."""
    if uuid is None:
        return list(games)
    selected = [game for game in games if game.get("id") == uuid]
    if not selected:
        raise SelectionError(f"UUID 不是档案中的正式比赛：{uuid}")
    return selected


def validate_record(record: Any, game: dict[str, Any]) -> None:
    """Validate a downloaded/existing cache record before it is trusted."""
    if not isinstance(record, dict):
        raise CacheValidationError("缓存记录顶层必须是 JSON 对象。")

    uuid = game.get("id")
    if not isinstance(uuid, str) or not uuid:
        raise CacheValidationError("档案比赛缺少有效 UUID。")

    # This is the exact ref/name/log validation already used by the read-only
    # inventory tool.  It checks the four-account set without seat order.
    issues, _ref = inventory._check_record(record, game, uuid)
    if issues:
        detail = "; ".join(issue.get("message", issue.get("code", "")) for issue in issues)
        raise CacheValidationError(detail or "缓存记录未通过基础校验。")

    log = record.get("log")
    if not isinstance(log, list) or not log:
        raise CacheValidationError("log 必须是非空列表。")

    usable_rounds = 0
    for index, round_data in enumerate(log):
        # aggregate_paipu.py skips any entry shorter than 17 without touching
        # its fields.  Keep that historical compatibility instead of treating a
        # safely skipped entry as a corrupt cache file.
        if not isinstance(round_data, (list, dict)):
            raise CacheValidationError(f"log[{index}] 必须是数组或对象。")
        if len(round_data) < 17:
            continue
        if not isinstance(round_data, list):
            raise CacheValidationError(
                f"log[{index}] 长度达到 17 但不是数组，现有解析器无法安全处理。"
            )
        if not isinstance(round_data[0], list) or not round_data[0]:
            raise CacheValidationError(f"log[{index}][0] 必须是规则/种子数组。")
        for base in (8, 12):
            for offset in range(4):
                if not isinstance(round_data[base + offset], list):
                    raise CacheValidationError(
                        f"log[{index}][{base + offset}] 必须是数组。"
                    )
        result = round_data[16]
        if not isinstance(result, list) or len(result) < 3:
            raise CacheValidationError(f"log[{index}][16] 结果结构不完整。")
        if not isinstance(result[0], str):
            raise CacheValidationError(f"log[{index}][16][0] 必须是结果类型字符串。")
        if not isinstance(result[2], list):
            raise CacheValidationError(f"log[{index}][16][2] 必须是分数/席位数组。")
        usable_rounds += 1

    if usable_rounds == 0:
        raise CacheValidationError(
            "log 中没有长度达到 17 的可解析局记录；不能仅由解析器跳过的短条目组成。"
        )


def validate_cache_file(path: Path, game: dict[str, Any]) -> None:
    """Read and validate an existing cache file without following symlinks."""
    path = Path(path)
    issues, can_read = inventory._cache_entry_issues(path, "official")
    if issues:
        detail = "; ".join(issue.get("message", issue.get("code", "")) for issue in issues)
        raise CacheValidationError(detail or "缓存文件不安全。")
    if not can_read:
        raise CacheValidationError("缓存文件无法读取。")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise CacheValidationError(f"读取缓存文件失败：{exc}") from exc
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CacheValidationError(f"缓存文件不是有效 JSON：{exc}") from exc
    validate_record(record, game)


def inspect_cache_file(path: Path, game: dict[str, Any]) -> tuple[str, str | None]:
    """Return (missing|valid|invalid, error) without modifying the file."""
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return "missing", None
    try:
        validate_cache_file(path, game)
        return "valid", None
    except CacheValidationError as exc:
        return "invalid", str(exc)


def _is_reparse_point(info: os.stat_result) -> bool:
    """Return True for symlinks and Windows reparse points/junctions."""
    if stat_module.S_ISLNK(info.st_mode):
        return True
    attributes = getattr(info, "st_file_attributes", 0) or 0
    reparse_flag = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attributes & reparse_flag)


def _absolute_cache_path(cache_dir: Path) -> Path:
    """Return an absolute normalized path without resolving symlinks."""
    supplied = Path(cache_dir)
    if any(part == ".." for part in supplied.parts):
        raise SelectionError(f"缓存路径不能包含 '..'：{cache_dir}")
    if not supplied.is_absolute():
        supplied = Path.cwd() / supplied
    return Path(os.path.normpath(str(supplied)))


def ensure_cache_dir(cache_dir: Path) -> Path:
    """Create a cache directory one level at a time, rejecting unsafe links.

    Each existing component is checked before creation and again after a
    missing component is created.  ``Path.resolve()`` is deliberately not used
    here because it can already follow a symlink to its target.
    """
    path = _absolute_cache_path(cache_dir)
    current = Path(path.anchor) if path.anchor else Path()
    try:
        for part in path.parts:
            if part == path.anchor:
                continue
            current = current / part
            try:
                info = current.lstat()
            except FileNotFoundError:
                try:
                    current.mkdir()
                except FileExistsError:
                    pass  # another creator won the race; inspect it below
                except OSError as exc:
                    raise CacheValidationError(
                        f"无法创建缓存目录组件 {current}：{exc}"
                    ) from exc
                try:
                    info = current.lstat()
                except OSError as exc:
                    raise CacheValidationError(
                        f"无法检查缓存目录组件 {current}：{exc}"
                    ) from exc
            except OSError as exc:
                raise CacheValidationError(
                    f"无法检查缓存目录组件 {current}：{exc}"
                ) from exc
            if _is_reparse_point(info):
                raise CacheValidationError(
                    f"缓存路径组件是符号链接或重解析点，拒绝使用：{current}"
                )
            if not stat_module.S_ISDIR(info.st_mode):
                raise CacheValidationError(
                    f"缓存路径组件不是目录：{current}"
                )
        return path
    except CacheValidationError:
        raise
    except Exception as exc:
        raise CacheValidationError(f"缓存目录不安全：{cache_dir}: {exc}") from exc


def reject_formal_cache_dir(cache_dir: Path, formal_cache: Path) -> None:
    """Reject an explicit cache directory resolving to the formal cache.

    This function never creates or reads a cache file.  ``Path.resolve`` is
    used only for comparison, so relative paths, ``..`` forms and symlinks are
    all normalized without touching the filesystem.
    """
    try:
        candidate = Path(cache_dir).resolve(strict=False)
        formal = Path(formal_cache).resolve(strict=False)
    except OSError as exc:
        raise SelectionError(f"无法解析缓存路径：{cache_dir}: {exc}") from exc
    if candidate == formal or formal in candidate.parents:
        raise SelectionError(
            f"显式 --cache-dir 不允许指向正式缓存目录：{formal_cache}"
        )


def atomic_write_cache(path: Path, record: dict[str, Any], game: dict[str, Any]) -> None:
    """Write a validated record without ever overwriting an existing target.

    A temporary file in the same directory is written, fsynced, read back and
    validated.  It is then hard-linked to the target; os.link fails atomically
    when the target already exists, so os.replace is deliberately not used.
    """
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise CacheExistsError(f"目标缓存已存在，拒绝覆盖：{path}")

    tmp_path: Path | None = None
    fd = -1
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=str(path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                fd = -1
                json.dump(record, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if fd != -1:
                try:
                    os.close(fd)
                except OSError:
                    pass

        try:
            with tmp_path.open("r", encoding="utf-8") as handle:
                written = json.load(handle)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise CacheValidationError(f"回读临时缓存失败：{exc}") from exc
        validate_record(written, game)

        if path.exists() or path.is_symlink():
            raise CacheExistsError(f"目标缓存已存在，拒绝覆盖：{path}")
        try:
            os.link(tmp_path, path)
        except FileExistsError as exc:
            raise CacheExistsError(f"目标缓存已存在，拒绝覆盖：{path}") from exc
        except OSError as exc:
            raise CacheWriteError(
                f"无法在不覆盖已有文件的情况下完成写入：{exc}"
            ) from exc
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                # Cleanup failure must not mask the real result or corrupt the
                # target; a same-directory .tmp file may remain for inspection.
                pass


def run_fetch_batch(
    games: list[dict[str, Any]],
    cache_dir: Path,
    create_request: Callable[[str], dict[str, Any]],
    wait_result: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    sleep_seconds: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
    emit: Callable[[str], None] = print,
) -> int:
    """Process a small batch with fail-fast and STORAGE_LOW circuit breaking.

    Existing valid caches are skipped.  Existing invalid caches are reported
    and stop the batch before any request is made.  The first failure stops the
    batch; no endpoint is switched and no UUID is retried.
    """
    if sleep_seconds < 0 or sleep_seconds > MAX_BATCH_SLEEP_SECONDS:
        raise SelectionError(
            f"--sleep 必须在 0 到 {int(MAX_BATCH_SLEEP_SECONDS)} 秒之间。"
        )
    cache_path = ensure_cache_dir(cache_dir)
    statuses: list[tuple[dict[str, Any], Path, str, str | None]] = []
    invalid: list[tuple[dict[str, Any], str]] = []
    for game in games:
        uuid = game.get("id")
        if not isinstance(uuid, str) or not uuid:
            raise SelectionError("待处理比赛缺少有效 UUID。")
        target = cache_path / f"{uuid}.json"
        status, error = inspect_cache_file(target, game)
        statuses.append((game, target, status, error))
        if status == "invalid":
            invalid.append((game, error or "invalid_cached"))

    if invalid:
        for game, error in invalid:
            emit(f"INVALID_CACHED {game.get('id')}: {error}")
        emit("批次停止：存在 invalid_cached 缓存；未发起任何请求，未覆盖任何缓存。")
        return EXIT_ERROR

    pending = [item for item in statuses if item[2] == "missing"]
    if not pending:
        emit("没有待处理比赛；已有有效缓存均保留。")
        return EXIT_OK

    for index, (game, target, _status, _error) in enumerate(pending, 1):
        uuid = game["id"]
        emit(f"[{index}/{len(pending)}] {uuid}")
        try:
            request = create_request(game["link"])
            result = wait_result(request)
            validate_record(result, game)
            atomic_write_cache(target, result, game)
            emit(f"    cached {target}")
        except UpstreamStorageLowError as exc:
            emit(f"UPSTREAM_STORAGE_LOW: {exc}")
            emit("批次已熔断停止；未请求后续 UUID。")
            return EXIT_STORAGE_LOW
        except PaipuFetchError as exc:
            emit(f"FAILED {uuid}: {type(exc).__name__}: {exc}")
            emit("批次已停止；未请求后续 UUID。")
            return EXIT_ERROR
        except Exception as exc:  # unexpected failure must not be swallowed
            emit(f"FAILED {uuid}: {type(exc).__name__}: {exc}")
            emit("批次已停止；未请求后续 UUID。")
            return EXIT_ERROR
        if sleep_seconds and index < len(pending):
            sleep(sleep_seconds)
    return EXIT_OK
