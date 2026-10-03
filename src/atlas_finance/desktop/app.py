from __future__ import annotations

import sys
import threading
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path

from atlas_finance.local_api import LocalApiError, build_server
from atlas_finance.runtime import (
    default_runtime_root,
    frontend_dist,
    is_frozen,
    repository_root,
    source_root,
)

WINDOW_TITLE = "Atlas · Terminal local"
APP_USER_MODEL_ID = "Atlas.Terminal"
INSTANCE_MUTEX = "Local\\AtlasDesktopSingleInstance"
ERROR_ALREADY_EXISTS = 183


class DesktopError(RuntimeError):
    """Raised when the desktop shell cannot start safely."""


@dataclass
class DesktopServer:
    server: ThreadingHTTPServer
    thread: threading.Thread
    url: str

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def start_desktop_server(
    runtime_root: Path, static_root: Path, *, jobs_source: Path | None = None
) -> DesktopServer:
    """Serve the terminal and its API on a free loopback port.

    jobs_source is the checkout whose .venv runs the job catalogue; without it the
    terminal can only read.
    """
    try:
        server = build_server(
            runtime_root,
            host="127.0.0.1",
            port=0,
            allowed_origins=(),
            static_root=static_root,
            source_root=jobs_source,
        )
    except (LocalApiError, OSError) as exc:
        raise DesktopError(f"Atlas no pudo iniciar su servidor local: {exc}") from exc
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True
    )
    thread.start()
    return DesktopServer(server, thread, f"http://127.0.0.1:{server.server_port}/")


def acquire_single_instance() -> object | None:
    """Return a handle that keeps this the only window, or None when one already runs.

    A named mutex disappears with the process, so a crash never leaves a stale lock.
    """
    if sys.platform != "win32":
        return object()
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
    if not handle:
        raise DesktopError("Atlas no pudo comprobar si ya está abierto")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def focus_existing_window() -> None:
    """Bring the already-open Atlas window forward instead of opening a second one."""
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
    user32.ShowWindow.argtypes = (ctypes.c_void_p, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
    window = user32.FindWindowW(None, WINDOW_TITLE)
    if window:
        user32.ShowWindow(window, 9)  # SW_RESTORE
        user32.SetForegroundWindow(window)


def _notify(message: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, WINDOW_TITLE, 0x40)
    else:
        print(message, file=sys.stderr)


def claim_taskbar_identity() -> None:
    """Group the window under Atlas in the taskbar instead of under the Python launcher."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def apply_window_icon(icon: Path) -> None:
    """Running from source has no executable icon of its own, so set the window's."""
    if sys.platform != "win32" or not icon.is_file():
        return
    import ctypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadImageW.argtypes = (
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    )
    user32.SendMessageW.argtypes = (
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_void_p,
    )
    window = user32.FindWindowW(None, WINDOW_TITLE)
    if not window:
        return
    for slot, size in ((0, 16), (1, 32)):  # ICON_SMALL, ICON_BIG
        handle = user32.LoadImageW(None, str(icon), 1, size, size, 0x10)  # IMAGE_ICON, LOADFROMFILE
        if handle:
            user32.SendMessageW(window, 0x80, slot, handle)  # WM_SETICON


def main() -> int:
    try:
        claim_taskbar_identity()
        instance = acquire_single_instance()
        if instance is None:
            focus_existing_window()
            return 0
        runtime_root = default_runtime_root()
        desktop = start_desktop_server(runtime_root, frontend_dist(), jobs_source=source_root())
    except (DesktopError, RuntimeError) as exc:
        _notify(str(exc))
        return 2
    try:
        import webview

        window = webview.create_window(
            WINDOW_TITLE, desktop.url, width=1440, height=900, min_size=(1100, 700)
        )
        if not is_frozen():
            icon = repository_root() / "packaging" / "atlas.ico"
            window.events.shown += lambda: apply_window_icon(icon)
        webview.start()
    finally:
        desktop.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
