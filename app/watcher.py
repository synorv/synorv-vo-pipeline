"""Mode AI Studio manual (SPEC §4.4): pantau folder Downloads untuk `Generated Audio*.wav` baru,
pindahkan ke folder proyek aktif, lalu jalankan alignment -> <slug>.wav.json.

CLI: python -m app.watcher naskah.txt [--judul X] [--downloads DIR] [--timeout 1800]
     python -m app.watcher --folder output/2026-12-19_judul   (proyek yang sudah ada)
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import queue
import shutil
import sys
import threading
import time
import tomllib
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from app import eljson, project

from app.paths import ROOT  # noqa: E402  (repo saat pengembangan, %LOCALAPPDATA% saat terpasang)
DEFAULTS = {
    "downloads_dir": "",            # kosong = %USERPROFILE%\Downloads
    "pattern": "Generated Audio*.wav",
    "stable_sec": 2.0,              # ukuran harus tetap selama ini sebelum diambil
    "poll_sec": 0.5,
}

Status = Callable[[str], None]


def load_config(path: Path | None = None) -> dict:
    path = path or ROOT / "config.toml"
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(tomllib.loads(path.read_text(encoding="utf-8")).get("watch", {}))
    return cfg


def downloads_dir(cfg: dict | None = None) -> Path:
    d = (cfg or load_config()).get("downloads_dir") or ""
    return Path(os.path.expandvars(os.path.expanduser(d))) if d else Path.home() / "Downloads"


def matches(path: Path, pattern: str) -> bool:
    return fnmatch.fnmatch(path.name.lower(), pattern.lower())


def _sig(p: Path) -> tuple[int, int] | None:
    try:
        st = p.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


class _Handler(FileSystemEventHandler):
    def __init__(self, q: queue.Queue):
        self.q = q

    def on_created(self, event):
        if not event.is_directory:
            self.q.put(Path(event.src_path))

    def on_modified(self, event):
        if not event.is_directory:
            self.q.put(Path(event.src_path))

    def on_moved(self, event):  # browser: .crdownload/.part -> nama akhir
        if not event.is_directory:
            self.q.put(Path(event.dest_path))


def wait_for_download(folder: Path, pattern: str = DEFAULTS["pattern"], stable_sec: float = 2.0,
                      poll_sec: float = 0.5, timeout: float | None = None,
                      stop: threading.Event | None = None, on_status: Status | None = None) -> Path | None:
    """Tunggu file baru yang cocok pola dan ukurannya stabil >= stable_sec. File yang sudah ada saat
    mulai diabaikan (kecuali ditimpa). Kembalikan path-nya, atau None bila timeout/dihentikan."""
    say = on_status or (lambda s: None)
    folder.mkdir(parents=True, exist_ok=True)
    baseline = {p: _sig(p) for p in folder.iterdir() if p.is_file() and matches(p, pattern)}
    q: queue.Queue = queue.Queue()
    obs = Observer()
    obs.schedule(_Handler(q), str(folder), recursive=False)
    obs.start()
    candidates: dict[Path, tuple[tuple[int, int], float]] = {}  # path -> (sig terakhir, sejak)
    deadline = None if timeout is None else time.monotonic() + timeout
    say(f"Menunggu '{pattern}' baru di {folder} ...")
    try:
        while not (stop and stop.is_set()):
            if deadline is not None and time.monotonic() > deadline:
                return None
            # event watchdog + pindai ulang sebagai jaring pengaman (event bisa terlewat)
            seen = set()
            while not q.empty():
                seen.add(q.get_nowait())
            seen.update(p for p in folder.iterdir() if matches(p, pattern))
            for p in seen:
                if p.parent != folder or not matches(p, pattern):
                    continue
                sig = _sig(p)
                if sig is None or sig == baseline.get(p):
                    candidates.pop(p, None)
                    continue
                now = time.monotonic()
                prev = candidates.get(p)
                if prev is None or prev[0] != sig:
                    if prev is None:
                        say(f"File baru: {p.name} (menunggu unduhan selesai)")
                    candidates[p] = (sig, now)
            now = time.monotonic()
            for p, (sig, since) in list(candidates.items()):
                if sig[1] > 0 and now - since >= stable_sec and _sig(p) == sig:
                    return p
            time.sleep(poll_sec)
        return None
    finally:
        obs.stop()
        obs.join(timeout=5)


def _move(src: Path, dst: Path, tries: int = 20, delay: float = 0.5) -> Path:
    """Pindahkan; ulangi bila file masih dikunci browser/antivirus (Windows)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    for i in range(tries):
        try:
            return Path(shutil.move(str(src), str(dst)))
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(delay)
    return dst


def process(wav_src: Path, folder: Path, align_fn: Callable | None = None,
            on_status: Status | None = None) -> dict:
    """Pindahkan WAV unduhan ke folder proyek, jalankan alignment, tulis JSON + meta."""
    import soundfile as sf

    from app import tts_gemini

    say = on_status or (lambda s: None)
    naskah = eljson.strip_audio_tags((folder / "naskah.txt").read_text(encoding="utf-8"))
    if not naskah:
        raise ValueError("naskah.txt kosong.")
    wav = _move(wav_src, project.audio_path(folder))
    say(f"Dipindahkan ke {wav}")
    try:
        duration = float(sf.info(str(wav)).duration)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"{wav.name} bukan WAV yang valid: {e}") from e
    warning = tts_gemini.check_duration(duration, naskah, tts_gemini.load_config())
    if warning:
        say(f"PERIKSA AUDIO: {warning}")
    if align_fn is None:
        from app.align import align as align_fn
    say("Alignment berjalan ...")
    t0 = time.perf_counter()
    data = align_fn(wav, naskah)
    errs = eljson.validate(data, naskah)
    out = eljson.write(data, str(wav) + ".json")
    align_sec = round(time.perf_counter() - t0, 1)
    project.write_meta(folder, source="ai-studio", source_file=wav_src.name,
                       duration_sec=round(duration, 2), align_sec=align_sec, warning=warning)
    say(f"JSON selesai: {out.name} ({align_sec} dtk) | validator: {'OK' if not errs else errs}")
    return {"wav": wav, "json": out, "duration_sec": round(duration, 2), "align_sec": align_sec,
            "warning": warning, "errors": errs}


class AudioWatcher:
    """Pemantau latar belakang untuk UI: satu proyek aktif, satu unduhan, lalu berhenti."""

    def __init__(self, folder: Path, cfg: dict | None = None, align_fn: Callable | None = None,
                 on_status: Status | None = None, on_done: Callable[[dict | None, Exception | None], None] | None = None):
        self.folder, self.cfg = Path(folder), {**load_config(), **(cfg or {})}
        self.align_fn, self.on_status, self.on_done = align_fn, on_status, on_done
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.result: dict | None = None
        self.error: Exception | None = None

    def start(self) -> "AudioWatcher":
        self._thread = threading.Thread(target=self._run, name="audio-watcher", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _run(self) -> None:
        try:
            src = wait_for_download(downloads_dir(self.cfg), self.cfg["pattern"],
                                    float(self.cfg["stable_sec"]), float(self.cfg["poll_sec"]),
                                    stop=self._stop, on_status=self.on_status)
            if src is not None:
                self.result = process(src, self.folder, self.align_fn, self.on_status)
        except Exception as e:  # noqa: BLE001
            self.error = e
            if self.on_status:
                self.on_status(f"GAGAL: {e}")
        if self.on_done:
            self.on_done(self.result, self.error)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Tunggu WAV dari Google AI Studio -> folder proyek + JSON")
    p.add_argument("naskah", nargs="?", help="file naskah .txt (membuat proyek baru)")
    p.add_argument("--judul", help="judul singkat untuk nama folder (default: nama file naskah)")
    p.add_argument("--folder", help="pakai folder proyek yang sudah ada (berisi naskah.txt)")
    p.add_argument("--downloads", help="folder yang dipantau (default: config / Downloads)")
    p.add_argument("--timeout", type=float, default=1800, help="detik (default 1800)")
    a = p.parse_args(argv)
    if bool(a.naskah) == bool(a.folder):
        p.error("isi file naskah ATAU --folder")
    cfg = load_config()
    if a.downloads:
        cfg["downloads_dir"] = a.downloads
    if a.folder:
        folder = Path(a.folder)
        if not (folder / "naskah.txt").exists():
            p.error(f"{folder} tidak berisi naskah.txt")
    else:
        naskah = Path(a.naskah).read_text(encoding="utf-8")
        if not eljson.strip_audio_tags(naskah):
            p.error("Naskah kosong.")
        folder = project.new_project(a.judul or Path(a.naskah).stem, naskah)
    print(f"Proyek: {folder}")
    print("Buat audio di Google AI Studio lalu klik unduh. Ctrl+C untuk batal.")
    try:
        src = wait_for_download(downloads_dir(cfg), cfg["pattern"], float(cfg["stable_sec"]),
                                float(cfg["poll_sec"]), timeout=a.timeout, on_status=print)
    except KeyboardInterrupt:
        print("Dibatalkan.")
        return 130
    if src is None:
        print("Waktu habis, tidak ada unduhan baru.")
        return 1
    info = process(src, folder, on_status=print)
    return 0 if not info["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
