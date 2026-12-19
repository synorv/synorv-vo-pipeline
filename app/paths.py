"""Lokasi file (Fase 5): mode pengembangan vs. aplikasi terpasang (PyInstaller).

- Pengembangan: semua relatif ke folder repo (config.toml, presets/, output/, models/).
- Terpasang (sys.frozen): folder program read-only, jadi data pengguna di
  %LOCALAPPDATA%\\SYNORV VO Pipeline (config.toml, presets/, models/) dan hasil di
  Documents\\SYNORV VO Pipeline. Saat pertama jalan, config.toml & preset bawaan disalin ke sana.
- Variabel lingkungan SYNORV_HOME menimpa folder data (untuk uji/portable).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "SYNORV VO Pipeline"
FROZEN = bool(getattr(sys, "frozen", False))
# file bawaan (config.toml default, presets/*.toml): repo, atau folder _internal PyInstaller
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _data_root() -> Path:
    if os.environ.get("SYNORV_HOME"):
        return Path(os.environ["SYNORV_HOME"])
    if FROZEN:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    return BUNDLE


def documents_dir() -> Path:
    try:  # folder Documents asli (bisa dipindah ke OneDrive)
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except (AttributeError, OSError):
        pass
    return Path.home() / "Documents"


def ensure_data_dir(root: Path | None = None, bundle: Path | None = None) -> Path:
    """Siapkan folder data saat pertama jalan (hanya bila berbeda dari folder bawaan)."""
    root, bundle = root or ROOT, bundle or BUNDLE
    if root.resolve() == bundle.resolve():
        return root
    root.mkdir(parents=True, exist_ok=True)
    cfg = root / "config.toml"
    if not cfg.exists() and (bundle / "config.toml").exists():
        shutil.copy2(bundle / "config.toml", cfg)
        from app import settings  # impor lambat: settings memakai ROOT dari modul ini
        out = documents_dir() / APP_NAME
        settings.set_values({"paths": {"output_dir": str(out)}}, cfg)
    presets = root / "presets"
    if not presets.exists() and (bundle / "presets").is_dir():
        presets.mkdir()
        for f in (bundle / "presets").glob("*.toml"):
            shutil.copy2(f, presets / f.name)
    return root


ROOT = _data_root()
