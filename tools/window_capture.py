"""Windows Graphics Capture support for explicitly selected top-level windows."""
from __future__ import annotations

import ctypes
import hashlib
import os
import threading
import time
import weakref
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class WindowCaptureError(RuntimeError):
    """A selected window cannot currently provide a trustworthy frame."""


class WindowCaptureUnavailable(WindowCaptureError):
    """The WGC dependency or Windows capture API is unavailable."""


class TargetWindowError(WindowCaptureError):
    """The selected HWND no longer identifies the selected window."""


class WindowMinimizedError(WindowCaptureError):
    """Minimized-window capture is intentionally unsupported."""


class NoFrameError(WindowCaptureError):
    """The capture session has not delivered a frame."""


class StaleFrameError(WindowCaptureError):
    """The last WGC frame is too old to use."""


class BlackFrameError(WindowCaptureError):
    """The latest WGC frame is completely black."""


class WindowSizeChangedError(WindowCaptureError):
    """The current frame does not match the saved window calibration."""


class CalibrationRequiredError(WindowCaptureError):
    """Window OCR cannot run without an explicit calibration size."""


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    pid: int
    process_name: str
    process_path: str
    window_class: str
    process_created: int | None
    minimized: bool


@dataclass(frozen=True)
class CapturedFrame:
    image: object
    width: int
    height: int
    sequence: int
    received_at: float
    digest: str
    is_black: bool


class _FileTime(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]


class Win32WindowApi:
    """Small Win32 adapter, kept injectable so tests never enumerate real windows."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise WindowCaptureUnavailable("指定窗口采集仅支持 Windows")

        from ctypes import wintypes

        self._wintypes = wintypes
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_signatures()

    def _configure_signatures(self) -> None:
        wt = self._wintypes
        self._user32.IsWindow.argtypes = [wt.HWND]
        self._user32.IsWindow.restype = wt.BOOL
        self._user32.IsWindowVisible.argtypes = [wt.HWND]
        self._user32.IsWindowVisible.restype = wt.BOOL
        self._user32.IsIconic.argtypes = [wt.HWND]
        self._user32.IsIconic.restype = wt.BOOL
        self._user32.GetWindowTextLengthW.argtypes = [wt.HWND]
        self._user32.GetWindowTextLengthW.restype = ctypes.c_int
        self._user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        self._user32.GetWindowTextW.restype = ctypes.c_int
        self._user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        self._user32.GetClassNameW.restype = ctypes.c_int
        self._user32.GetWindowThreadProcessId.argtypes = [
            wt.HWND, ctypes.POINTER(wt.DWORD)
        ]
        self._user32.GetWindowThreadProcessId.restype = wt.DWORD

        self._kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self._kernel32.OpenProcess.restype = wt.HANDLE
        self._kernel32.QueryFullProcessImageNameW.argtypes = [
            wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
        ]
        self._kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
        self._kernel32.GetProcessTimes.argtypes = [
            wt.HANDLE,
            ctypes.POINTER(_FileTime),
            ctypes.POINTER(_FileTime),
            ctypes.POINTER(_FileTime),
            ctypes.POINTER(_FileTime),
        ]
        self._kernel32.GetProcessTimes.restype = wt.BOOL
        self._kernel32.CloseHandle.argtypes = [wt.HANDLE]
        self._kernel32.CloseHandle.restype = wt.BOOL

    def _window_text(self, hwnd: int) -> str:
        length = self._user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        if not self._user32.GetWindowTextW(hwnd, buffer, len(buffer)):
            return ""
        return buffer.value.strip()

    def _window_class(self, hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(512)
        if not self._user32.GetClassNameW(hwnd, buffer, len(buffer)):
            return ""
        return buffer.value

    def _process_details(self, pid: int) -> tuple[str, str, int | None]:
        wt = self._wintypes
        handle = self._kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return "<access denied>", "", None
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wt.DWORD(len(buffer))
            if not self._kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.byref(size)
            ):
                return "<unavailable>", "", None
            process_path = buffer.value

            creation = _FileTime()
            exit_time = _FileTime()
            kernel_time = _FileTime()
            user_time = _FileTime()
            process_created = None
            if self._kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel_time),
                ctypes.byref(user_time),
            ):
                process_created = (
                    creation.dwHighDateTime << 32
                ) | creation.dwLowDateTime
            return Path(process_path).name, process_path, process_created
        finally:
            self._kernel32.CloseHandle(handle)

    def get_window_info(self, hwnd: int) -> WindowInfo | None:
        if not self._user32.IsWindow(hwnd) or not self._user32.IsWindowVisible(hwnd):
            return None
        title = self._window_text(hwnd)
        pid = self._wintypes.DWORD()
        if not self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            return None
        process_name, process_path, process_created = self._process_details(int(pid.value))
        return WindowInfo(
            hwnd=int(hwnd),
            title=title,
            pid=int(pid.value),
            process_name=process_name,
            process_path=process_path,
            window_class=self._window_class(hwnd),
            process_created=process_created,
            minimized=bool(self._user32.IsIconic(hwnd)),
        )

    def enumerate_windows(self) -> list[WindowInfo]:
        wt = self._wintypes
        callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        windows: list[WindowInfo] = []

        def callback(hwnd, _lparam):
            info = self.get_window_info(int(hwnd))
            if info is not None and info.title:
                windows.append(info)
            return True

        callback_ref = callback_type(callback)
        if not self._user32.EnumWindows(callback_ref, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return sorted(windows, key=lambda row: (row.title.casefold(), row.hwnd))


def enumerate_windows(api: object | None = None) -> list[WindowInfo]:
    """List visible, titled top-level windows; callers may inject an API in tests."""
    window_api = api if api is not None else Win32WindowApi()
    try:
        rows = window_api.enumerate_windows()
        return sorted(rows, key=lambda row: (row.title.casefold(), row.hwnd))
    except WindowCaptureError:
        raise
    except Exception as exc:
        raise WindowCaptureError(f"窗口枚举失败: {exc}") from exc


def _windows_capture_factory(**kwargs):
    try:
        from windows_capture import WindowsCapture
    except ImportError as exc:
        raise WindowCaptureUnavailable(
            "窗口采集依赖未安装；请安装 requirements-window-capture.txt"
        ) from exc
    return WindowsCapture(**kwargs)


def _pil_frame_converter(frame) -> tuple[object, int, int, str, bool]:
    try:
        import numpy as np
        from PIL import Image
    except ImportError as exc:
        raise WindowCaptureUnavailable(
            "窗口采集需要 NumPy 和 Pillow 才能转换捕获帧"
        ) from exc

    pixels = np.asarray(frame.frame_buffer)
    if pixels.ndim != 3 or pixels.shape[2] < 3:
        raise ValueError(f"WGC 帧像素格式无效: {pixels.shape}")
    bgr = np.ascontiguousarray(pixels[:, :, :3])
    rgb = np.ascontiguousarray(bgr[:, :, ::-1])
    image = Image.fromarray(rgb)
    height, width = rgb.shape[:2]
    if int(frame.width) != width or int(frame.height) != height:
        raise ValueError("WGC 帧尺寸与像素缓冲区不一致")
    digest = hashlib.sha256(rgb.tobytes()).hexdigest()
    return image, width, height, digest, not bool(np.any(rgb))


def _same_window(expected: WindowInfo, current: WindowInfo) -> bool:
    """Compare all available Win32 identity fields.

    Win32 exposes process creation time, not window creation time. A window
    recreated in the same process with the same HWND/title/class/path therefore
    cannot be distinguished reliably by these fields alone; PID/title/class are
    not sufficient and callers must still treat that residual race as unknown.
    """
    if (
        not expected.process_path
        or expected.process_created is None
        or expected.process_created <= 0
        or current.process_created is None
        or current.process_created <= 0
        or expected.pid <= 0
        or current.pid <= 0
    ):
        return False
    if (
        expected.hwnd != current.hwnd
        or expected.pid != current.pid
        or expected.title != current.title
        or expected.title == ""
        or expected.window_class == ""
        or expected.process_name == ""
        or expected.process_path == ""
        or expected.window_class != current.window_class
        or expected.process_name.casefold() != current.process_name.casefold()
        or expected.process_path.casefold() != current.process_path.casefold()
        or expected.process_created != current.process_created
    ):
        return False
    return True


class _MonitorState:
    """One monitor thread has its own stop signal and thread identity."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.started = False


_CONTROL_STOP_TOKEN_ATTR = "_spl_wgc_stop_token"


def _detached_failure(failure: WindowCaptureError | None) -> WindowCaptureError | None:
    """Return a diagnostic copy without traceback/cause references."""
    if failure is None:
        return None
    try:
        return type(failure)(str(failure))
    except Exception:
        return WindowCaptureError(str(failure))


class _ControlStopState:
    """Per-control stop coordination with one non-callback stop owner."""

    RUNNING = "RUNNING"
    STOP_REQUESTED = "STOP_REQUESTED"
    STOPPING = "STOPPING"
    STOPPING_TIMEOUT = "STOPPING_TIMEOUT"
    STOPPED = "STOPPED"
    UNCONFIRMED = "UNCONFIRMED"
    TERMINAL = (STOPPED, UNCONFIRMED)

    def __init__(self, control: object, token: int) -> None:
        self.control = control
        self.token = token
        self.control_ref: weakref.ReferenceType | None = None
        self.control_token: int | None = None
        self.control_identity = "strong"
        self.release_unsupported = False
        self.condition = threading.Condition()
        self.status = self.RUNNING
        self.owner: int | None = None
        self.thread: threading.Thread | None = None
        self.requested = False
        self.capture: object | None = None
        self.failure: WindowCaptureError | None = None
        self.failure_text: str | None = None
        self.failure_type: str | None = None
        self.generation: int | None = None
        self.last_failure: WindowCaptureError | None = None
        self.last_failure_text: str | None = None
        self.last_failure_type: str | None = None
        self.release_resources = True
        try:
            self.control_ref = weakref.ref(control)
            self.control_identity = "weakref"
        except TypeError:
            try:
                setattr(control, _CONTROL_STOP_TOKEN_ATTR, token)
            except Exception:
                # Without weakref or an attribute slot no non-owning identity
                # exists. Keep an explicit strong registration and refuse to
                # claim it was released.
                self.control_identity = "strong"
                self.release_unsupported = True
            else:
                self.control_token = token
                self.control_identity = "token"

    @property
    def stopped(self) -> bool:
        return self.status == self.STOPPED


class WindowCaptureManager:
    """Capture one explicitly selected HWND and keep only its latest frame in memory."""

    def __init__(
        self,
        *,
        window_api: object | None = None,
        capture_factory: Callable[..., object] | None = None,
        frame_converter: Callable[[object], tuple[object, int, int, str, bool]] | None = None,
        stale_after: float = 8.0,
        monitor_interval: float | None = 0.25,
        control_stop_timeout: float = 2.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if stale_after <= 0:
            raise ValueError("stale_after 必须大于零")
        if monitor_interval is not None and monitor_interval <= 0:
            raise ValueError("monitor_interval 必须大于零或为 None")
        if control_stop_timeout <= 0:
            raise ValueError("control_stop_timeout 必须大于零")
        self._window_api = window_api if window_api is not None else Win32WindowApi()
        self._capture_factory = capture_factory or _windows_capture_factory
        self._frame_converter = frame_converter or _pil_frame_converter
        self._stale_after = stale_after
        self._monitor_interval = monitor_interval
        self._control_stop_timeout = control_stop_timeout
        self._clock = clock
        self._callback_context = threading.local()
        self._lock = threading.Lock()
        self._capture = None
        self._control = None
        self._control_token: int | None = None
        self._selected: WindowInfo | None = None
        self._snapshot: CapturedFrame | None = None
        self._sequence = 0
        self._generation = 0
        self._failure: WindowCaptureError | None = None
        self._minimized = False
        self._expected_size: tuple[int, int] | None = None
        self._resume_after_sequence = 0
        self._monitors: dict[int, _MonitorState] = {}
        self._lifecycle_lock = threading.RLock()
        self._next_control_token = 0
        self._control_stop_states: dict[int, _ControlStopState] = {}
        self._orphan_controls: list[object] = []
        self._orphan_captures: dict[int, object] = {}
        self._orphan_failures: dict[int, tuple[str, str]] = {}
        self._orphan_generations: dict[int, int] = {}
        # WindowsCapture 2.0.1 only exposes the CaptureControl returned by
        # start_free_threaded(). If startup raises before that return there is
        # no supported capture-level close API. Keep the object so a caller
        # cannot mistake the unknown state for successful cleanup.
        self._unreleased_captures: dict[int, tuple[object, str, str, int]] = {}

    @property
    def selected_window(self) -> WindowInfo | None:
        with self._lock:
            return self._selected

    @contextmanager
    def _callback_scope(self):
        """Mark WGC event/monitor threads so stop-owner waits are never entered."""
        depth = getattr(self._callback_context, "depth", 0)
        self._callback_context.depth = depth + 1
        try:
            yield
        finally:
            self._callback_context.depth = depth

    def _in_callback_thread(self) -> bool:
        return bool(getattr(self._callback_context, "depth", 0))

    def set_expected_size(self, expected_size: tuple[int, int] | None) -> None:
        if expected_size is not None:
            if (
                not isinstance(expected_size, tuple)
                or len(expected_size) != 2
                or any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in expected_size)
            ):
                raise ValueError("expected_size 必须是正整数二元组或 None")
        with self._lock:
            self._expected_size = expected_size

    def select_window(self, selected: WindowInfo) -> None:
        with self._lifecycle_lock:
            self._select_window(selected)

    def _select_window(self, selected: WindowInfo) -> None:
        if not isinstance(selected, WindowInfo):
            raise TypeError("selected 必须是 WindowInfo")
        self.stop()
        current = self._window_api.get_window_info(selected.hwnd)
        if current is None or not _same_window(selected, current):
            raise TargetWindowError("所选窗口身份已变化或 HWND 已失效；请刷新后重新选择")
        if current.minimized:
            raise WindowMinimizedError("第一版不支持采集最小化窗口")

        capture = None
        control = None
        control_token = {"value": None}
        monitor_state = _MonitorState()
        try:
            with self._lock:
                self._selected = current
                self._snapshot = None
                self._sequence = 0
                self._generation += 1
                generation = self._generation
                self._monitors[generation] = monitor_state
                self._failure = None
                self._minimized = False
                self._resume_after_sequence = 0
            capture = self._capture_factory(
                cursor_capture=False,
                draw_border=False,
                window_hwnd=current.hwnd,
                minimum_update_interval=250,
            )

            @capture.event
            def on_frame_arrived(frame, _capture_control):
                self._accept_frame(
                    frame, _capture_control, generation, control_token["value"]
                )

            @capture.event
            def on_closed():
                self._on_closed(generation, control_token["value"])

            control = capture.start_free_threaded()
        except Exception as exc:
            cleanup_control = control
            failure = (
                exc
                if isinstance(exc, WindowCaptureError)
                else WindowCaptureError(f"WGC 启动失败: {exc}")
            )
            raise self._fail_start(capture, cleanup_control, failure, generation) from exc

        with self._lock:
            if generation != self._generation:
                startup_failure = NoFrameError("采集会话已切换")
            elif self._failure is not None:
                startup_failure = self._failure
            else:
                startup_failure = None
                self._capture = capture
                self._control = control
                state = self._register_control_stop_state_locked(control)
                self._control_token = state.token
                control_token["value"] = state.token
                self._failure = None
        if startup_failure is not None:
            if generation == self._generation:
                raise self._fail_start(capture, control, startup_failure, generation)
            if control is not None:
                stop_failure = self._stop_orphan_control(
                    control, startup_failure, capture=capture, generation=generation
                )
                if stop_failure is not None:
                    raise stop_failure
            raise startup_failure
        if self._monitor_interval is not None:
            monitor_thread = threading.Thread(
                target=self._monitor_target,
                args=(generation, monitor_state),
                name="wgc-window-monitor",
                daemon=True,
            )
            start_monitor = False
            with self._lock:
                if generation == self._generation and self._monitors.get(generation) is monitor_state:
                    monitor_state.thread = monitor_thread
                    start_monitor = True
                else:
                    monitor_state.stop.set()
            if start_monitor:
                try:
                    monitor_thread.start()
                except Exception as exc:
                    with self._lock:
                        monitor_state.started = False
                        if self._monitors.get(generation) is monitor_state:
                            self._monitors.pop(generation, None)
                    failure = WindowCaptureError(f"WGC 监控线程启动失败: {exc}")
                    self._fail_capture(failure, generation)
                    raise failure from exc
                with self._lock:
                    monitor_state.started = True

    def _accept_frame(
        self, frame, capture_control, generation: int, control_token: int | None = None
    ) -> None:
        with self._callback_scope():
            self._accept_frame_impl(frame, capture_control, generation, control_token)

    def _accept_frame_impl(
        self, frame, capture_control, generation: int, control_token: int | None = None
    ) -> None:
        with self._lock:
            if generation != self._generation:
                return
        try:
            image, width, height, digest, is_black = self._frame_converter(frame)
            if width <= 0 or height <= 0:
                raise ValueError("WGC 帧尺寸无效")
            with self._lock:
                if (
                    generation != self._generation
                    or self._selected is None
                    or self._failure is not None
                ):
                    return
                self._sequence += 1
                snapshot = CapturedFrame(
                    image=image,
                    width=width,
                    height=height,
                    sequence=self._sequence,
                    received_at=self._clock(),
                    digest=digest,
                    is_black=is_black,
                )
                self._snapshot = snapshot
                if self._minimized and snapshot.sequence > self._resume_after_sequence:
                    self._minimized = False
        except Exception as exc:
            failure = WindowCaptureError(f"WGC 帧转换失败: {exc}")
            self._fail_capture(failure, generation, control_token)

    def _state_control(self, state: _ControlStopState) -> object | None:
        """Return the weak-resolvable control identity, if one is available."""
        if state.control is not None:
            return state.control
        ref = state.control_ref
        return ref() if ref is not None else None

    def _state_matches(self, state: _ControlStopState, control) -> bool:
        """Compare a control with its stable stop-state identity."""
        if state.control is not None:
            return state.control is control
        ref = state.control_ref
        if ref is not None:
            return ref() is control
        if state.control_token is not None:
            try:
                return getattr(control, _CONTROL_STOP_TOKEN_ATTR, None) is state.control_token
            except Exception:
                return False
        return False

    def _find_control_stop_state_locked(self, control) -> _ControlStopState | None:
        for state in self._control_stop_states.values():
            if self._state_matches(state, control):
                return state
        return None

    def _register_control_stop_state_locked(self, control) -> _ControlStopState:
        self._next_control_token += 1
        token = self._next_control_token
        state = _ControlStopState(control, token)
        self._control_stop_states[token] = state
        return state

    def _control_stop_state(self, control) -> _ControlStopState:
        with self._lock:
            state = self._find_control_stop_state_locked(control)
            if state is None:
                state = self._register_control_stop_state_locked(control)
            return state

    def release_control(self, control) -> bool:
        """Explicitly release a STOPPED strong-only control registration.

        Controls without weakref or dynamic attributes cannot be identified
        after their strong reference is dropped. Callers must only use this
        after they know no late stop request can arrive for that control.
        """
        with self._lock:
            state = self._find_control_stop_state_locked(control)
            if (
                state is None
                or state.status != state.STOPPED
                or not state.release_unsupported
            ):
                return False
            state.control = None
            state.capture = None
            state.thread = None
            self._control_stop_states.pop(state.token, None)
            return True

    def _remove_control_stop_state(self, control) -> None:
        """Keep the per-control terminal state.

        The state is the stable identity used by every late caller. Removing it
        after STOPPED would allow a new state object and a second stop call.
        """
        return

    def _request_control_stop(
        self,
        control,
        failure: WindowCaptureError | None = None,
        capture=None,
        generation: int | None = None,
        release_resources: bool = True,
        token: int | None = None,
    ) -> _ControlStopState:
        """Publish the one non-blocking stop request for a control.

        The external ``control.stop()`` is always executed by a dedicated
        non-callback finalizer thread. No caller, especially a WGC callback,
        waits for that finalizer here.
        """
        should_start = False
        thread = None
        with self._lock:
            state = (
                self._control_stop_states.get(token)
                if token is not None
                else None
            )
            if state is not None and control is not None and not self._state_matches(state, control):
                state = None
            if state is None and control is not None:
                state = self._find_control_stop_state_locked(control)
            if state is None and control is not None:
                state = self._register_control_stop_state_locked(control)
            if state is None:
                raise WindowCaptureError("缺少可用于停止的 CaptureControl")
            if state.capture is None and capture is not None:
                state.capture = capture
            if state.generation is None and generation is not None:
                state.generation = generation
            if not release_resources:
                state.release_resources = False
            if failure is not None and state.failure is None:
                state.failure = failure
            if state.status not in state.TERMINAL and not state.requested:
                state.requested = True
                state.status = state.STOP_REQUESTED
                thread = threading.Thread(
                    target=self._run_control_stop,
                    args=(state,),
                    name="wgc-stop-finalizer",
                    daemon=True,
                )
                state.thread = thread
                should_start = True

        if should_start and thread is not None:
            try:
                thread.start()
            except Exception as exc:
                failure = WindowCaptureError(
                    f"无法启动 WGC 停止线程: {exc}; 停止状态未确认"
                )
                with state.condition:
                    state.status = state.UNCONFIRMED
                    state.last_failure = failure
                    state.condition.notify_all()
        return state

    def _run_control_stop(self, state: _ControlStopState) -> None:
        """Run the single public control.stop() outside manager/state locks."""
        with state.condition:
            if state.status not in (state.STOP_REQUESTED, state.STOPPING_TIMEOUT):
                return
            state.status = state.STOPPING
            state.owner = threading.get_ident()
        try:
            state.control.stop()
        except BaseException as exc:
            message = (
                f"{state.failure}; 停止 WGC 失败: {exc}"
                if state.failure is not None
                else f"WGC 停止失败: {exc}"
            )
            stop_failure = WindowCaptureError(message)
            with state.condition:
                state.status = state.UNCONFIRMED
                state.owner = None
                state.last_failure = stop_failure
                state.condition.notify_all()
            return
        try:
            if state.release_resources:
                self._cleanup_control_stop_success(state)
            self._sanitize_stopped_diagnostics(state)
        except BaseException as exc:
            stop_failure = WindowCaptureError(
                f"WGC 停止成功后清理失败: {exc}; 无法确认资源已释放"
            )
            with state.condition:
                state.status = state.UNCONFIRMED
                state.owner = None
                state.last_failure = stop_failure
                state.condition.notify_all()
            return
        with state.condition:
            state.status = state.STOPPED
            state.owner = None
            state.last_failure = None
            state.condition.notify_all()

    def _sanitize_stopped_diagnostics(self, state: _ControlStopState) -> None:
        """Keep only detached text diagnostics once the worker was joined."""
        with state.condition:
            if state.failure is not None:
                state.failure_type = type(state.failure).__name__
                state.failure_text = str(state.failure)
                state.failure = None
            if state.last_failure is not None:
                state.last_failure_type = type(state.last_failure).__name__
                state.last_failure_text = str(state.last_failure)
                state.last_failure = None
        with self._lock:
            if self._failure is not None:
                self._failure = _detached_failure(self._failure)

    def _cleanup_control_stop_success(self, state: _ControlStopState) -> None:
        with self._lock:
            control = state.control
            if control is None and state.control_ref is not None:
                control = state.control_ref()
        if control is None:
            with state.condition:
                state.control = None
                state.capture = None
                state.thread = None
            return
        control_key = state.token
        with self._lock:
            self._orphan_controls = [
                item for item in self._orphan_controls if item is not control
            ]
            self._orphan_captures.pop(control_key, None)
            self._orphan_failures.pop(control_key, None)
            self._orphan_generations.pop(control_key, None)
            if self._control is control and state.generation == self._generation:
                self._capture = None
                self._control = None
                self._control_token = None
                self._snapshot = None
                if state.failure is None and state.failure_text is None:
                    self._failure = None
            if state.control_identity == "weakref":
                try:
                    state.control_ref = weakref.ref(control)
                    state.control = None
                except TypeError:
                    state.control_identity = "strong"
                    state.release_unsupported = True
            elif state.control_identity == "token":
                state.control = None
            else:
                # No weakref and no attribute slot: there is no safe
                # non-owning identity. Keep the strong reference and make the
                # release limitation observable instead of silently leaking.
                state.release_unsupported = True
            if not state.release_unsupported:
                state.capture = None
                state.thread = None

    def _wait_control_stop(
        self,
        state: _ControlStopState,
        timeout: float | None = None,
    ) -> tuple[bool, WindowCaptureError | None]:
        """Wait for a stop owner without clearing it on timeout."""
        if timeout is None:
            timeout = self._control_stop_timeout
        if timeout <= 0:
            raise ValueError("timeout 必须大于零")
        deadline = time.monotonic() + timeout
        with state.condition:
            while state.status not in state.TERMINAL:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if state.status not in state.TERMINAL:
                        state.status = state.STOPPING_TIMEOUT
                        state.condition.notify_all()
                    return False, WindowCaptureError(
                        "等待 WGC 停止超时；原停止所有者仍可能运行，未确认停止完成"
                    )
                state.condition.wait(timeout=min(remaining, 0.05))
            if state.status == state.STOPPED:
                return True, None
            return False, state.last_failure or WindowCaptureError(
                "WGC 停止结果无法确认"
            )

    def _perform_control_stop(
        self, control, failure: WindowCaptureError | None
    ) -> tuple[bool, WindowCaptureError | None]:
        """Compatibility helper: submit then wait for the finalizer result."""
        if self._in_callback_thread():
            self._request_control_stop(control, failure)
            return False, WindowCaptureError(
                "WGC callback 线程只能提交停止请求，不能等待停止结果"
            )
        state = self._request_control_stop(control, failure)
        return self._wait_control_stop(state)

    def _stop_control(
        self,
        control,
        generation: int,
        failure: WindowCaptureError | None = None,
        release_resources: bool = True,
    ) -> WindowCaptureError | None:
        """Request and await the single stop owner for one control."""
        with self._lock:
            if generation != self._generation or self._control is not control:
                return None
            capture = self._capture
        state = self._request_control_stop(
            control,
            failure,
            capture=capture,
            generation=generation,
            release_resources=release_resources,
        )
        confirmed, stop_failure = self._wait_control_stop(state)
        if not confirmed:
            if stop_failure is None:
                stop_failure = WindowCaptureError(
                    "WGC 停止状态未确认；未释放 capture/control"
                )
            with self._lock:
                if generation == self._generation and self._control is control:
                    self._failure = stop_failure
            return stop_failure
        if release_resources:
            with state.condition:
                state.release_resources = True
            self._cleanup_control_stop_success(state)
            with self._lock:
                if generation == self._generation and self._control is control:
                    self._capture = None
                    self._control = None
                    self._control_token = None
                    self._snapshot = None
        return None

    def _stop_orphan_control(
        self,
        control,
        failure: WindowCaptureError,
        capture=None,
        generation: int | None = None,
    ) -> WindowCaptureError | None:
        """Stop a control that is no longer the manager's current generation."""
        with self._lock:
            if self._control is control:
                state = self._find_control_stop_state_locked(control)
                if state is not None and state.stopped:
                    return None
                return WindowCaptureError("控制句柄属于当前 generation，拒绝按旧会话停止")
            state = self._find_control_stop_state_locked(control)
            if state is None:
                state = self._register_control_stop_state_locked(control)
            control_key = state.token
            if not any(item is control for item in self._orphan_controls):
                self._orphan_controls.append(control)
            if capture is not None:
                self._orphan_captures[control_key] = capture
            if generation is not None:
                self._orphan_generations[control_key] = generation
            self._orphan_failures[control_key] = (type(failure).__name__, str(failure))
        state = self._request_control_stop(
            control,
            failure,
            capture=capture,
            generation=generation,
            token=control_key,
        )
        confirmed, stop_failure = self._wait_control_stop(state)
        if not confirmed:
            if stop_failure is None:
                stop_failure = WindowCaptureError(
                    "WGC 旧会话停止未确认；未释放 capture/control"
                )
            with self._lock:
                self._orphan_failures[control_key] = (
                    type(stop_failure).__name__, str(stop_failure)
                )
                if not any(item is control for item in self._orphan_controls):
                    self._orphan_controls.append(control)
            return stop_failure
        with self._lock:
            self._orphan_controls = [
                item for item in self._orphan_controls if item is not control
            ]
            self._orphan_captures.pop(control_key, None)
            self._orphan_failures.pop(control_key, None)
            self._orphan_generations.pop(control_key, None)
        return None

    def _signal_monitor(self, generation: int) -> None:
        with self._lock:
            monitor = self._monitors.get(generation)
        if monitor is not None:
            monitor.stop.set()

    def _discard_monitor(self, generation: int) -> None:
        with self._lock:
            monitor = self._monitors.get(generation)
            if monitor is None:
                return
            if monitor.thread is None or not monitor.thread.is_alive():
                self._monitors.pop(generation, None)

    def _fail_start(self, capture, control, failure: WindowCaptureError, generation: int) -> WindowCaptureError:
        if control is not None and generation != self._generation:
            stop_failure = self._stop_orphan_control(
                control, failure, capture=capture, generation=generation
            )
            self._signal_monitor(generation)
            if stop_failure is None:
                self._discard_monitor(generation)
                return failure
            return stop_failure
        if control is None:
            with self._lock:
                if generation == self._generation:
                    # There is no supported capture-level close API in
                    # WindowsCapture 2.0.1 when startup never returned a
                    # CaptureControl. Retain the capture and fail closed.
                    self._capture = capture
                    self._control = None
                    self._selected = None
                    self._snapshot = None
                    self._failure = failure
                if capture is not None:
                    self._unreleased_captures[id(capture)] = (
                        capture, type(failure).__name__, str(failure), generation
                    )
            self._signal_monitor(generation)
            self._discard_monitor(generation)
            if capture is None:
                return failure
            return WindowCaptureError(
                f"{failure}; 启动未返回 CaptureControl，无法确认 capture 已释放"
            )

        with self._lock:
            if generation == self._generation:
                # Retain the handle before attempting cleanup. If cleanup fails,
                # a later stop() must be able to retry the same WGC object.
                self._capture = capture
                self._control = control
                self._failure = failure
                self._snapshot = None
        self._signal_monitor(generation)
        stop_failure = self._stop_control(control, generation, failure)
        if stop_failure is not None:
            return stop_failure

        with self._lock:
            if generation == self._generation:
                self._capture = None
                self._control = None
                self._selected = None
                self._snapshot = None
                self._failure = failure
        self._discard_monitor(generation)
        return failure

    def _on_closed(self, generation: int, control_token: int | None = None) -> None:
        with self._callback_scope():
            self._on_closed_impl(generation, control_token)

    def _on_closed_impl(self, generation: int, control_token: int | None = None) -> None:
        failure = TargetWindowError("WGC 目标窗口已关闭")
        with self._lock:
            if generation != self._generation:
                return
            self._failure = failure
            self._snapshot = None
            control = self._control
            capture = self._capture
        self._signal_monitor(generation)
        if control is not None:
            self._request_control_stop(
                control,
                failure,
                capture=capture,
                generation=generation,
                token=control_token,
            )

    def _fail_capture(
        self,
        failure: WindowCaptureError,
        generation: int,
        control_token: int | None = None,
    ) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._failure = failure
            self._snapshot = None
            control = self._control
            capture = self._capture
        self._signal_monitor(generation)
        if control is not None:
            # Callback path: only publish a stop request. The dedicated
            # finalizer owns the external control.stop() call.
            self._request_control_stop(
                control,
                failure,
                capture=capture,
                generation=generation,
                token=control_token,
            )

    def _record_target_state(self, generation: int | None = None) -> WindowInfo:
        with self._lock:
            if generation is not None and generation != self._generation:
                raise NoFrameError("采集会话已切换")
            selected = self._selected
            failure = self._failure
        if selected is None:
            raise NoFrameError("尚未选择窗口")
        if failure is not None:
            raise failure

        try:
            current = self._window_api.get_window_info(selected.hwnd)
        except Exception as exc:
            failure = WindowCaptureError(f"窗口状态检查失败: {exc}")
            self._fail_capture(failure, generation or self._generation)
            raise failure from exc
        if current is None or not _same_window(selected, current):
            failure = TargetWindowError("HWND 已失效或窗口身份变化；请重新选择窗口")
            self._fail_capture(failure, generation or self._generation)
            raise failure

        size_failure = None
        with self._lock:
            if generation is not None and generation != self._generation:
                raise NoFrameError("采集会话已切换")
            if current.minimized:
                self._minimized = True
                self._resume_after_sequence = max(
                    self._resume_after_sequence, self._sequence
                )
            elif self._minimized and self._sequence <= self._resume_after_sequence:
                pass
            expected = self._expected_size
            snapshot = self._snapshot
            if expected is not None and snapshot is not None and (
                (snapshot.width, snapshot.height) != expected
            ):
                size_failure = WindowSizeChangedError(
                    f"窗口尺寸已变化为 {snapshot.width}×{snapshot.height}；请重新校准 ROI"
                )
        if size_failure is not None:
            self._fail_capture(size_failure, generation or self._generation)
            raise size_failure
        if current.minimized:
            raise WindowMinimizedError("目标窗口已最小化；OCR 已暂停")
        return current

    def _monitor_target(self, generation: int, monitor: _MonitorState) -> None:
        with self._callback_scope():
            self._monitor_target_impl(generation, monitor)

    def _monitor_target_impl(self, generation: int, monitor: _MonitorState) -> None:
        try:
            while not monitor.stop.wait(self._monitor_interval):
                try:
                    self._record_target_state(generation)
                except WindowMinimizedError:
                    continue
                except WindowCaptureError:
                    return
                except Exception as exc:
                    self._fail_capture(
                        WindowCaptureError(f"窗口状态检查失败: {exc}"),
                        generation,
                    )
                    return
        finally:
            with self._lock:
                if self._monitors.get(generation) is monitor:
                    self._monitors.pop(generation, None)

    def wait_for_first_frame(
        self, timeout: float = 3.0, interval: float = 0.05
    ) -> CapturedFrame:
        if timeout <= 0 or interval <= 0:
            raise ValueError("timeout 和 interval 必须大于零")
        deadline = self._clock() + timeout
        last_error: WindowCaptureError | None = None
        while True:
            try:
                return self.latest_snapshot()
            except NoFrameError as exc:
                last_error = exc
            if self._clock() >= deadline:
                raise NoFrameError("等待 WGC 首帧超时") from last_error
            time.sleep(min(interval, max(0.0, deadline - self._clock())))

    def latest_snapshot(self) -> CapturedFrame:
        with self._lock:
            generation = self._generation
        self._record_target_state(generation)
        with self._lock:
            if generation != self._generation:
                raise NoFrameError("采集会话已切换")
            if self._failure is not None:
                raise self._failure
            snapshot = self._snapshot
            minimized = self._minimized
            resume_after_sequence = self._resume_after_sequence
        if minimized and (snapshot is None or snapshot.sequence <= resume_after_sequence):
            raise NoFrameError("窗口恢复后尚未收到新的有效帧")
        if snapshot is None:
            raise NoFrameError("WGC 尚未收到首帧")
        if self._clock() - snapshot.received_at > self._stale_after:
            raise StaleFrameError("WGC 长时间未收到新帧；OCR 已暂停")
        return snapshot

    def ocr_snapshot(
        self, expected_size: tuple[int, int] | None
    ) -> CapturedFrame:
        if expected_size is None:
            raise CalibrationRequiredError("窗口 ROI 尚未校准")
        snapshot = self.latest_snapshot()
        if snapshot.is_black:
            raise BlackFrameError("WGC 捕获到全黑画面；OCR 已暂停")
        if (snapshot.width, snapshot.height) != expected_size:
            raise WindowSizeChangedError(
                f"窗口尺寸已变化为 {snapshot.width}×{snapshot.height}；请重新校准 ROI"
            )
        return snapshot

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._stop()

    def _stop_monitors(self) -> None:
        with self._lock:
            monitors = list(self._monitors.items())
        for _, monitor in monitors:
            monitor.stop.set()

        failures: list[tuple[int, str]] = []
        for generation, monitor in monitors:
            thread = monitor.thread
            started = getattr(monitor, "started", False)
            if not started:
                if thread is not None and getattr(thread, "ident", None) is not None:
                    failures.append((generation, "监控线程已启动但状态未确认，不能安全 join"))
                    continue
                with self._lock:
                    if self._monitors.get(generation) is monitor and (
                        thread is None or not thread.is_alive()
                    ):
                        self._monitors.pop(generation, None)
                continue
            if thread is None or getattr(thread, "ident", None) is None:
                failures.append((generation, "监控线程标记为已启动但缺少有效线程身份"))
                continue
            if thread is threading.current_thread():
                failures.append((generation, "监控线程不能由自身等待退出"))
                continue
            try:
                thread.join(timeout=1.0)
            except Exception as exc:
                failures.append((generation, f"监控线程 join 失败: {exc}"))
                continue
            if thread.is_alive():
                failures.append((generation, "WGC 监控线程停止超时"))
                continue
            with self._lock:
                if self._monitors.get(generation) is monitor and not thread.is_alive():
                    self._monitors.pop(generation, None)

        if failures:
            failure = WindowCaptureError(
                "；".join(
                    f"generation {generation}: {reason}"
                    for generation, reason in failures
                )
                + "；采集器未确认完全停止"
            )
            with self._lock:
                current_generation = self._generation
                if any(generation == current_generation for generation, _ in failures):
                    self._failure = failure
            raise failure

    def _stop(self) -> None:
        monitor_failure: WindowCaptureError | None = None
        try:
            self._stop_monitors()
        except WindowCaptureError as exc:
            # A monitor join failure must not prevent the independent control
            # stop path from running. The final monitor failure is raised below.
            monitor_failure = exc
        with self._lock:
            generation = self._generation
            control = self._control
            capture = self._capture
        if control is not None:
            failure = self._stop_control(
                control, generation, release_resources=monitor_failure is None
            )
            if failure is not None:
                raise failure
        elif capture is not None:
            failure = WindowCaptureError(
                "WGC capture 存在但没有 CaptureControl，无法确认停止或释放"
            )
            with self._lock:
                self._failure = failure
            raise failure

        with self._lock:
            orphans = list(self._orphan_controls)
        for orphan in orphans:
            failure = self._stop_orphan_control(
                orphan, WindowCaptureError("WGC 旧会话仍未停止")
            )
            if failure is not None:
                raise failure

        with self._lock:
            current_generation = self._generation
            unreleased = list(self._unreleased_captures.values())
            pending_states = [
                state
                for state in self._control_stop_states.values()
                if state.status not in state.TERMINAL
            ]
            by_generation: dict[int, int] = {}
            for _capture, _failure_type, _failure_text, record_generation in unreleased:
                by_generation[record_generation] = (
                    by_generation.get(record_generation, 0) + 1
                )
            current_unreleased = by_generation.get(current_generation, 0)
        if current_unreleased:
            failure = WindowCaptureError(
                f"WGC capture 启动失败且无 CaptureControl；"
                f"generation {current_generation} 仍有 {current_unreleased} 个未确认释放"
            )
            with self._lock:
                if current_generation == self._generation:
                    self._failure = failure
            raise failure

        unreleased_summary = ", ".join(
            f"generation {record_generation}: {count}"
            for record_generation, count in sorted(by_generation.items())
        )
        if unreleased:
            failure = WindowCaptureError(
                f"WGC 仍有未确认释放的旧 generation capture：{unreleased_summary}；"
                f"共 {len(unreleased)} 个"
            )
            with self._lock:
                if current_generation == self._generation:
                    self._failure = failure
            raise failure
        if pending_states:
            failure = WindowCaptureError(
                "WGC 仍有未确认停止的 control；阻止创建新 generation"
            )
            with self._lock:
                if current_generation == self._generation:
                    self._failure = failure
            raise failure

        if monitor_failure is not None:
            with self._lock:
                if current_generation == self._generation:
                    self._failure = monitor_failure
            raise monitor_failure

        with self._lock:
            if generation != self._generation:
                return
            self._capture = None
            self._control = None
            self._selected = None
            self._snapshot = None
            self._sequence = 0
            self._generation += 1
            self._failure = None
            self._minimized = False
            self._expected_size = None
            self._resume_after_sequence = 0
