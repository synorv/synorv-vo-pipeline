"""Unduh model alignment sekali saat pertama dipakai, dengan progres (SPEC §4.6, Fase 5).

Model Whisper tidak dibundel di installer. Progres dihitung dari ukuran folder cache yang
bertambah dibanding total ukuran file di Hugging Face (tidak bergantung pada tqdm internal).

CLI: python -m app.models [--size medium]   (unduh di depan, mis. sebelum offline)
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable

from app.paths import ROOT

FW_PATTERNS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
APPROX_MB = {"tiny": 75, "base": 145, "small": 485, "medium": 1530, "large-v3": 3100}
Progress = Callable[[float | None, str], None]


def models_root(models_dir: str = "models") -> Path:
    p = Path(models_dir)
    return p if p.is_absolute() else ROOT / p


def _repo_id(size: str) -> str:
    from faster_whisper.utils import _MODELS
    return _MODELS.get(size, size)


def is_cached(size: str, backend: str = "faster-whisper", models_dir: str = "models") -> bool:
    root = models_root(models_dir)
    if backend != "faster-whisper":
        return (root / f"{size}.pt").exists()
    from faster_whisper.utils import download_model
    try:
        path = Path(download_model(size, local_files_only=True, cache_dir=str(root)))
    except Exception:  # noqa: BLE001 - huggingface_hub melempar beberapa jenis error bila tidak ada
        return False
    return (path / "model.bin").exists()


def _dir_size(p: Path) -> int:
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def _total_bytes(repo: str) -> int | None:
    try:
        from huggingface_hub import HfApi
        info = HfApi().model_info(repo, files_metadata=True)
        return sum(s.size or 0 for s in info.siblings
                   if any(fnmatch(s.rfilename, pat) for pat in FW_PATTERNS)) or None
    except Exception:  # noqa: BLE001 - total tidak wajib; progres jatuh ke "MB terunduh"
        return None


def _fmt_mb(n: float) -> str:
    return f"{n / 1e6:,.0f} MB".replace(",", ".")


def ensure(size: str, backend: str = "faster-whisper", models_dir: str = "models",
           progress: Progress | None = None, poll: float = 0.5) -> Path:
    """Pastikan model ada di cache; unduh bila belum. progress(fraksi|None, pesan) dipanggil berkala."""
    root = models_root(models_dir)
    root.mkdir(parents=True, exist_ok=True)
    cb = progress or (lambda f, m: None)
    if is_cached(size, backend, models_dir):
        return root
    if backend != "faster-whisper":  # backend whisper: unduhan bawaan openai-whisper (tanpa progres)
        cb(None, f"Mengunduh model whisper '{size}' …")
        import whisper
        whisper._download(whisper._MODELS[size], str(root), False)
        return root

    from faster_whisper.utils import download_model
    from huggingface_hub import constants as hf_const
    # Unduhan Xet menulis ke cache chunk terpisah -> ukuran folder tidak bertambah sampai akhir.
    # HTTP biasa menulis .incomplete di folder model, jadi progres bisa diukur (dan bisa dilanjutkan).
    hf_const.HF_HUB_DISABLE_XET = True
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    repo = _repo_id(size)
    repo_dir = root / ("models--" + repo.replace("/", "--"))
    cb(0.0, f"Menyiapkan unduhan model '{size}' (sekali saja) …")
    total = _total_bytes(repo)
    start = _dir_size(repo_dir) if repo_dir.exists() else 0
    box: dict = {}

    def work() -> None:
        try:
            box["path"] = download_model(size, cache_dir=str(root))
        except BaseException as e:  # noqa: BLE001 - diteruskan ke pemanggil
            box["err"] = e

    th = threading.Thread(target=work, daemon=True)
    th.start()
    t0 = time.monotonic()
    while th.is_alive():
        th.join(poll)
        done = max(0, (_dir_size(repo_dir) if repo_dir.exists() else 0) - start)
        el = time.monotonic() - t0
        speed = f" · {done / 1e6 / el:.1f} MB/dtk" if el > 1 else ""
        if total:
            cb(min(done / total, 0.99), f"Mengunduh model '{size}': {_fmt_mb(done)} / {_fmt_mb(total)}{speed}")
        else:
            cb(None, f"Mengunduh model '{size}': {_fmt_mb(done)} (±{APPROX_MB.get(size, '?')} MB){speed}")
    if "err" in box:
        raise RuntimeError(f"Gagal mengunduh model '{size}': {box['err']}. Periksa koneksi internet "
                           "lalu coba lagi (unduhan dilanjutkan dari yang sudah ada).") from box["err"]
    cb(1.0, f"Model '{size}' siap.")
    return root


def _bar(frac: float | None, msg: str) -> None:
    if frac is None:
        line = msg
    else:
        n = int(frac * 30)
        line = f"[{'#' * n}{'.' * (30 - n)}] {frac * 100:5.1f}%  {msg}"
    sys.stdout.write("\r" + line[:110].ljust(110))
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    from app.align import load_config
    cfg = load_config()
    p = argparse.ArgumentParser(description="Unduh model alignment (sekali saja).")
    p.add_argument("--size", default=cfg["model"])
    p.add_argument("--backend", default=cfg["backend"])
    a = p.parse_args(argv)
    try:
        root = ensure(a.size, a.backend, cfg["models_dir"], progress=_bar)
    except RuntimeError as e:
        print(f"\n{e}")
        return 1
    print(f"\nModel '{a.size}' ada di {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
