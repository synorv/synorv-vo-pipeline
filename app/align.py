"""Forced alignment naskah <-> audio WAV memakai stable-ts (SPEC §4.2).

CLI: python -m app.align audio.wav naskah.txt [--model small] [--backend faster-whisper]
"""
from __future__ import annotations

import argparse
import difflib
import sys
import time
import tomllib
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from app import eljson

from app.paths import ROOT  # noqa: E402  (repo saat pengembangan, %LOCALAPPDATA% saat terpasang)
SR = 16000
DEFAULTS = {
    "model": "medium", "backend": "faster-whisper", "language": "id", "models_dir": "models",
    "snap_onset": True, "onset_rel_db": 50.0, "onset_max_shift": 0.6,
    "align_options": {"suppress_silence": False},
}


def load_config(path: Path | None = None) -> dict:
    path = path or ROOT / "config.toml"
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(tomllib.loads(path.read_text(encoding="utf-8")).get("align", {}))
    return cfg


def load_audio(path: str | Path) -> np.ndarray:
    """WAV -> float32 mono 16 kHz, tanpa ffmpeg."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if sr != SR:
        mono = soxr.resample(mono, sr, SR)
    return np.ascontiguousarray(mono, dtype=np.float32)


@lru_cache(maxsize=2)
def load_model(size: str, backend: str, models_dir: str):
    import stable_whisper

    root = Path(models_dir)
    if not root.is_absolute():
        root = ROOT / root
    root.mkdir(parents=True, exist_ok=True)
    if backend == "faster-whisper":
        return stable_whisper.load_faster_whisper(
            size, device="cpu", compute_type="int8", download_root=str(root))
    return stable_whisper.load_model(size, device="cpu", download_root=str(root))


def _map_to_tokens(tokens: list[str], words: list[tuple[str, float, float]]) -> list[tuple[float, float]]:
    """Petakan kata hasil model ke token naskah asli lewat posisi karakter non-spasi.

    Teks hasil model tidak pernah dipakai sebagai keluaran; hanya waktunya.
    """
    # karakter naskah -> indeks token
    tok_chars: list[str] = []
    tok_of: list[int] = []
    for ti, t in enumerate(tokens):
        for c in t:
            tok_chars.append(c.lower())
            tok_of.append(ti)
    # karakter hasil model -> indeks kata model
    w_chars: list[str] = []
    w_of: list[int] = []
    for wi, (txt, _, _) in enumerate(words):
        for c in txt:
            if not c.isspace():
                w_chars.append(c.lower())
                w_of.append(wi)

    spans: list[list[float] | None] = [None] * len(tokens)

    def add(ti: int, wi: int) -> None:
        _, s, e = words[wi]
        if spans[ti] is None:
            spans[ti] = [s, e]
        else:
            spans[ti][0] = min(spans[ti][0], s)
            spans[ti][1] = max(spans[ti][1], e)

    if tok_chars == w_chars:
        for ti, wi in zip(tok_of, w_of):
            add(ti, wi)
    else:
        sm = difflib.SequenceMatcher(None, tok_chars, w_chars, autojunk=False)
        for a, b, n in sm.get_matching_blocks():
            for k in range(n):
                add(tok_of[a + k], w_of[b + k])

    # Isi token yang tak terpetakan dengan interpolasi antar tetangga.
    n = len(tokens)
    i = 0
    while i < n:
        if spans[i] is not None:
            i += 1
            continue
        j = i
        while j < n and spans[j] is None:
            j += 1  # token i..j-1 tak terpetakan
        lo = spans[i - 1][1] if i > 0 else 0.0
        hi = spans[j][0] if j < n else lo + 0.3 * (j - i)
        step = max(hi - lo, 0.0) / (j - i)
        for k in range(i, j):
            spans[k] = [lo + step * (k - i), lo + step * (k - i + 1)]
        i = j
    return [(s[0], s[1]) for s in spans]


FRAME = 0.01  # detik per frame energi


def _frame_db(audio: np.ndarray) -> np.ndarray:
    hop = int(SR * FRAME)
    n = len(audio) // hop
    fr = audio[: n * hop].reshape(n, hop)
    rms = np.sqrt((fr.astype(np.float64) ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(rms)


def _snap_onsets(audio: np.ndarray, timings: list[tuple[float, float]],
                 rel_db: float, max_shift: float) -> list[tuple[float, float]]:
    """Pindahkan awal kata ke onset suara.

    Whisper cenderung memulai kata terlambat setelah jeda (atau di 0,0 untuk kata pertama);
    ElevenLabs memulai di onset suara. Jika awal kata jatuh di frame bersuara, mundurkan selama
    frame sebelumnya masih bersuara. Khusus kata pertama yang jatuh di senyap, majukan ke frame
    bersuara pertama (untuk kata lain arah yang benar ambigu, jadi dibiarkan).
    Batas: tidak melewati akhir kata sebelumnya / akhir kata itu, maks ``max_shift`` detik.
    """
    db = _frame_db(audio)
    if len(db) == 0:
        return timings
    thr = np.percentile(db, 95) - rel_db
    voiced = lambda i: 0 <= i < len(db) and db[i] > thr  # noqa: E731
    out: list[tuple[float, float]] = []
    prev_end = 0.0
    for idx, (s, e) in enumerate(timings):
        f = int(round(s / FRAME))
        if voiced(f):
            lo_f = int(np.ceil(max(prev_end, s - max_shift) / FRAME))
            while f - 1 >= lo_f and voiced(f - 1):
                f -= 1
        elif idx == 0:
            hi_f = int(min(e - 0.02, s + max_shift) / FRAME)
            g = f
            while g < hi_f and not voiced(g):
                g += 1
            if voiced(g):
                f = g
        ns = min(max(f * FRAME, prev_end), e)
        out.append((ns, e))
        prev_end = e
    return out


def align(audio_path: str | Path, naskah: str, cfg: dict | None = None) -> dict:
    """Jalankan alignment dan kembalikan dict format ElevenLabs."""
    cfg = {**load_config(), **(cfg or {})}
    naskah = eljson.strip_audio_tags(naskah)
    tokens = eljson.tokenize(naskah)
    if not tokens:
        raise ValueError("Naskah kosong.")
    audio = load_audio(audio_path)
    model = load_model(cfg["model"], cfg["backend"], cfg["models_dir"])
    result = model.align(audio, " ".join(tokens), language=cfg["language"], verbose=None,
                         **cfg.get("align_options", {}))
    if result is None:
        raise RuntimeError("Alignment gagal (stable-ts mengembalikan None).")
    words = [(w.word, float(w.start), float(w.end)) for w in result.all_words()]
    timings = _map_to_tokens(tokens, words)
    if cfg["snap_onset"]:
        timings = _snap_onsets(audio, timings, float(cfg["onset_rel_db"]),
                               float(cfg["onset_max_shift"]))
    return eljson.build(naskah, timings)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Naskah + WAV -> <audio>.wav.json (format ElevenLabs)")
    p.add_argument("audio")
    p.add_argument("naskah")
    p.add_argument("--model")
    p.add_argument("--backend", choices=["faster-whisper", "whisper"])
    p.add_argument("--out", help="default: <audio>.json di sebelah audio")
    a = p.parse_args(argv)
    if not a.audio.lower().endswith(".wav"):
        p.error("Hanya file WAV yang didukung.")
    cfg = {k: v for k, v in (("model", a.model), ("backend", a.backend)) if v}
    naskah = eljson.strip_audio_tags(Path(a.naskah).read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    data = align(a.audio, naskah, cfg)
    errs = eljson.validate(data, naskah)
    out = eljson.write(data, a.out or a.audio + ".json")
    seg = data["segments"][0]
    print(f"{out} | {len(eljson.word_tokens(data))} kata | {seg['start_time']}-{seg['end_time']} dtk "
          f"| {time.perf_counter() - t0:.1f} dtk proses | validator: {'OK' if not errs else errs}")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
