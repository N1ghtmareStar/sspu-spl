"""Windows Graphics Capture support for explicitly selected top-level windows."""
from __future__ import annotations

import ctypes
import hashlib
import os
import threading
import time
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
    if (
        expected.hwnd != current.hwnd
        or expected.pid != current.pid
        or expected.title != current.title
        or expected.window_class != current.window_class
        or expected.process_name.casefold() != current.process_name.casefold()
    ):
        return False
    if expected.process_path and (
        expected.process_path.casefold() != current.process_path.casefold()
    ):
        return False
    if expected.process_created is not None and (
        expected.process_created != current.process_created
    ):
        return False
    return True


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
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if stale_after <= 0:
            raise ValueError("stale_after 必须大于零")
        if monitor_interval is not None and monitor_interval <= 0:
            raise ValueError("monitor_interval 必须大于零或为 None")
        self._window_api = window_api if window_api is not None else Win32WindowApi()
        self._capture_factory = capture_factory or _windows_capture_factory
        self._frame_converter = frame_converter or _pil_frame_converter
        self._stale_after = stale_after
        self._monitor_interval = monitor_interval
        self._clock = clock
        self._lock = threading.Lock()
        self._capture = None
        self._control = None
        self._selected: WindowInfo | None = None
        self._snapshot: CapturedFrame | None = None
        self._sequence = 0
        self._generation = 0
        self._failure: WindowCaptureError | None = None
        self._minimized = False
        self._resume_after_sequence = 0
        self._monitor_stop = threading.Event()
        self._monitor_thread: threading.Thread | None = None

    @property
    def selected_window(self) -> WindowInfo | None:
        with self._lock:
            return self._selected

    def select_window(self, selected: WindowInfo) -> None:
        if not isinstance(selected, WindowInfo):
            raise TypeError("selected 必须是 WindowInfo")
        self.stop()
        current = self._window_api.get_window_info(selected.hwnd)
        if current is None or not _same_window(selected, current):
            raise TargetWindowError("所选窗口身份已变化或 HWND 已失效；请刷新后重新选择")
        if current.minimized:
            raise WindowMinimizedError("第一版不支持采集最小化窗口")

        capture = None
        try:
            with self._lock:
                self._selected = current
                self._snapshot = None
                self._sequence = 0
                self._generation += 1
                generation = self._generation
                self._failure = None
                self._minimized = False
                self._resume_after_sequence = 0
                self._monitor_stop.clear()
            capture = self._capture_factory(
                cursor_capture=False,
                draw_border=False,
                window_hwnd=current.hwnd,
                minimum_update_interval=250,
            )

            @capture.event
            def on_frame_arrived(frame, _capture_control):
                self._accept_frame(frame, _capture_control, generation)

            @capture.event
            def on_closed():
                self._on_closed(generation)

            control = capture.start_free_threaded()
        except Exception as exc:
            if capture is not None:
                try:
                    capture_control = getattr(capture, "control", None)
                    if capture_control is not None:
                        capture_control.stop()
                except Exception as cleanup_error:
                    exc = WindowCaptureError(
                        f"WGC 启动失败: {exc}; 清理失败: {cleanup_error}"
                    )
            with self._lock:
                self._capture = None
                self._control = None
                self._selected = None
                self._snapshot = None
                self._failure = None
            if isinstance(exc, WindowCaptureError):
                raise exc
            raise WindowCaptureError(f"WGC 启动失败: {exc}") from exc

        with self._lock:
            self._capture = capture
            self._control = control
            self._failure = None
        if self._monitor_interval is not None:
            self._monitor_thread = threading.Thread(
                target=self._monitor_target,
                args=(generation,),
                name="wgc-window-monitor",
                daemon=True,
            )
            self._monitor_thread.start()

    def _accept_frame(self, frame, capture_control, generation: int) -> None:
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
            with self._lock:
                if generation != self._generation:
                    return
                self._failure = failure
                self._snapshot = None
                self._monitor_stop.set()
            if capture_control is not None:
                try:
                    capture_control.stop()
                except Exception as stop_error:
                    with self._lock:
                        if generation != self._generation:
                            return
                        self._failure = WindowCaptureError(
                            f"{failure}; 停止 WGC 失败: {stop_error}"
                        )

    def _on_closed(self, generation: int) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._failure = TargetWindowError("WGC 目标窗口已关闭")
            self._snapshot = None
            self._monitor_stop.set()

    def _fail_capture(self, failure: WindowCaptureError, generation: int) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._failure = failure
            self._snapshot = None
            control = self._control
            self._control = None
            self._capture = None
            self._monitor_stop.set()
        if control is not None:
            try:
                control.stop()
            except Exception as stop_error:
                with self._lock:
                    self._failure = WindowCaptureError(
                        f"{failure}; 停止 WGC 失败: {stop_error}"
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
        if current.minimized:
            raise WindowMinimizedError("目标窗口已最小化；OCR 已暂停")
        return current

    def _monitor_target(self, generation: int) -> None:
        while not self._monitor_stop.wait(self._monitor_interval):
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
        self._monitor_stop.set()
        monitor_thread = self._monitor_thread
        self._monitor_thread = None
        if monitor_thread is not None and monitor_thread is not threading.current_thread():
            monitor_thread.join(timeout=1.0)

        with self._lock:
            control = self._control
            self._capture = None
            self._control = None
            self._selected = None
            self._snapshot = None
            self._sequence = 0
            self._generation += 1
            self._failure = None
            self._minimized = False
            self._resume_after_sequence = 0
        if control is not None:
            try:
                control.stop()
            except Exception as exc:
                raise WindowCaptureError(f"WGC 停止失败: {exc}") from exc
