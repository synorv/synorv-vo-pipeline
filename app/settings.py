"""Baca/tulis config.toml dari halaman Pengaturan (SPEC §4.6) tanpa menghapus komentar.

Hanya nilai skalar (str/int/float/bool) di tabel tingkat atas seperti [tts], [align], [watch].
API key TIDAK PERNAH ditulis ke sini (lihat tts_gemini.set_key / keyring).
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from app.paths import ROOT  # noqa: E402  (repo saat pengembangan, %LOCALAPPDATA% saat terpasang)
CONFIG = ROOT / "config.toml"


def load(path: Path | None = None) -> dict:
    p = path or CONFIG
    return tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v), ensure_ascii=False)  # string TOML dasar (escape \ dan ")


def set_values(updates: dict[str, dict], path: Path | None = None) -> None:
    """updates = {"tts": {"model": "..."}, ...}. Baris yang ada diganti (komentar ekor dipertahankan),
    kunci/tabel yang belum ada ditambahkan."""
    p = path or CONFIG
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    for section, values in updates.items():
        start = next((i for i, l in enumerate(lines) if l.strip().split("#")[0].strip() == f"[{section}]"),
                     None)
        if start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(f"[{section}]")
            start = len(lines) - 1
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")),
                   len(lines))
        for key, val in values.items():
            pat = re.compile(rf"^(\s*{re.escape(key)}\s*=\s*)(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^#\s]+)(.*)$")
            for i in range(start + 1, end):
                m = pat.match(lines[i])
                if m:
                    lines[i] = f"{m.group(1)}{_fmt(val)}{m.group(3)}"
                    break
            else:
                ins = end
                while ins > start + 1 and not lines[ins - 1].strip():
                    ins -= 1
                lines.insert(ins, f"{key} = {_fmt(val)}")
                end += 1
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)  # pastikan tetap valid sebelum menimpa
    p.write_text(text, encoding="utf-8")
