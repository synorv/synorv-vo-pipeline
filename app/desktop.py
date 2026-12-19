"""Aplikasi desktop: tampilan di jendela sendiri (Edge WebView2 via pywebview), tanpa browser & konsol.

Server Gradio tetap jalan di dalam proses ini pada 127.0.0.1 port acak (tidak terlihat pengguna).
Tutup jendela = aplikasi keluar. Hanya satu instance: membuka lagi akan memunculkan jendela yang ada.

Jalankan: python -m app.desktop [--lan]
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import traceback

from app import paths
from app.paths import APP_NAME

_MUTEX = "Local\\VOPipeline.SingleInstance"
_mutex_handle = None  # disimpan agar mutex hidup selama proses


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _already_running() -> bool:
    """True bila instance lain sudah jalan; jendelanya dimunculkan ke depan."""
    global _mutex_handle
    try:
        import ctypes
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    except (AttributeError, OSError):
        return False
    _mutex_handle = k32.CreateMutexW(None, False, _MUTEX)
    if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    hwnd = u32.FindWindowW(None, APP_NAME)
    if hwnd:
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
    return True


def _redirect_output() -> None:
    """Exe tanpa konsol: sys.stdout/err = None -> tulis ke log.txt di folder data."""
    if sys.stdout is None or sys.stderr is None:
        log = open(paths.ROOT / "log.txt", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def _error_box(msg: str) -> None:
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, APP_NAME, 0x10)
    except (AttributeError, OSError):
        print(msg, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=APP_NAME)
    p.add_argument("--lan", action="store_true", help="bisa dibuka dari HP di WiFi yang sama")
    a = p.parse_args(argv)
    if _already_running():
        return 0
    paths.ensure_data_dir()
    _redirect_output()
    try:
        import webview

        from app import ui

        cfg = ui.ui_config()
        lan = a.lan or bool(cfg["lan"])
        port = int(cfg["port"]) if lan else free_port()  # HP butuh port tetap
        demo = ui.serve(cfg, port, lan, block=False)
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window(APP_NAME, f"http://127.0.0.1:{port}/", width=1280, height=880,
                              min_size=(900, 600), text_select=True)
        webview.start(storage_path=str(paths.ROOT / "webview"), private_mode=False)
        demo.close()
    except Exception as e:  # noqa: BLE001 - tampilkan ke pengguna, jangan mati diam-diam
        traceback.print_exc()
        _error_box(f"{APP_NAME} gagal dibuka:\n\n{e}\n\nDetail: {paths.ROOT / 'log.txt'}")
        return 1
    finally:
        sys.stdout.flush() if sys.stdout else None
    os._exit(0)  # hentikan thread watcher/server yang tersisa


if __name__ == "__main__":
    sys.exit(main())
