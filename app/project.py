"""Folder proyek output (SPEC §5): output/<tanggal>_<slug>/{naskah.txt, <slug>.wav, meta.json}."""
from __future__ import annotations

import datetime as dt
import json
import re
import tomllib
import unicodedata
from pathlib import Path

from app.paths import ROOT  # noqa: E402  (repo saat pengembangan, %LOCALAPPDATA% saat terpasang)
DEFAULT_OUTPUT = "output"


def output_dir(cfg_path: Path | None = None) -> Path:
    path = cfg_path or ROOT / "config.toml"
    out = DEFAULT_OUTPUT
    if path.exists():
        out = tomllib.loads(path.read_text(encoding="utf-8")).get("paths", {}).get("output_dir", out)
    p = Path(out)
    return p if p.is_absolute() else ROOT / p


def slugify(title: str, max_len: int = 50) -> str:
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:max_len].strip("-") or "proyek"


def new_project(title: str, naskah: str, base: Path | None = None,
                today: dt.date | None = None) -> Path:
    """Buat folder proyek unik dan tulis naskah.txt."""
    base = base or output_dir()
    stem = f"{(today or dt.date.today()).isoformat()}_{slugify(title)}"
    folder = base / stem
    n = 2
    while folder.exists():
        folder = base / f"{stem}-{n}"
        n += 1
    folder.mkdir(parents=True)
    (folder / "naskah.txt").write_text(naskah, encoding="utf-8")
    return folder


def audio_path(folder: Path) -> Path:
    """<slug>.wav, slug diambil dari nama folder tanpa tanggal."""
    return folder / (folder.name.split("_", 1)[-1] + ".wav")


def write_meta(folder: Path, **fields) -> Path:
    p = folder / "meta.json"
    meta = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    meta.update(fields)
    p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
