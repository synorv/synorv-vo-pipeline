"""Penulis + validator JSON format ElevenLabs Speech-to-Text (SPEC §3)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Sequence

SPEAKER = {"id": "speaker_0", "name": "Speaker 0"}
MIN_WORD_DUR = 0.02  # detik; kata tidak boleh berdurasi 0
_TAG_RE = re.compile(r"\[[^\[\]\n]*\]|<[^<>\n]*>")  # [tag] Gemini 3.1/2.5, <tag> Gemini 3.8


def strip_audio_tags(naskah: str) -> str:
    """Hapus audio tag TTS ([whispers], <short pause>, ...) dari teks alignment & JSON (SPEC §4.3)."""
    return " ".join(_TAG_RE.sub(" ", naskah).split())


def normalize_text(naskah: str) -> str:
    """Ringkas semua whitespace/baris baru menjadi satu spasi."""
    return " ".join(naskah.split())


def tokenize(naskah: str) -> list[str]:
    """Token kata = split per spasi; tanda baca tetap menempel."""
    return normalize_text(naskah).split()


def _r(x: float) -> float:
    return round(float(x) + 0.0, 2)


def build(naskah: str, timings: Sequence[tuple[float, float]]) -> dict:
    """Bangun dict ElevenLabs dari naskah + (start, end) per token kata (urutan sama)."""
    tokens = tokenize(naskah)
    if not tokens:
        raise ValueError("Naskah kosong.")
    if len(tokens) != len(timings):
        raise ValueError(f"Jumlah timing ({len(timings)}) != jumlah token ({len(tokens)}).")

    # Bulatkan lalu paksa monoton & tidak tumpang.
    fixed: list[tuple[float, float]] = []
    prev_end = 0.0
    for s, e in timings:
        s = max(_r(s), prev_end)
        e = max(_r(e), _r(s + MIN_WORD_DUR))
        fixed.append((s, e))
        prev_end = e

    words: list[dict] = []
    for i, (tok, (s, e)) in enumerate(zip(tokens, fixed)):
        if i > 0:
            words.append({"text": " ", "start_time": fixed[i - 1][1], "end_time": s})
        words.append({"text": tok, "start_time": s, "end_time": e})

    return {
        "language_code": None,
        "segments": [{
            "text": " ".join(tokens),
            "start_time": fixed[0][0],
            "end_time": fixed[-1][1],
            "speaker": dict(SPEAKER),
            "words": words,
        }],
    }


def validate(data: dict, naskah: str | None = None) -> list[str]:
    """Cek semua aturan §3. Kembalikan daftar pesan galat (kosong = lulus)."""
    err: list[str] = []
    if list(data.keys()) != ["language_code", "segments"]:
        err.append(f"kunci atas salah: {list(data.keys())}")
    if data.get("language_code") is not None:
        err.append("language_code harus null")
    segs = data.get("segments") or []
    if len(segs) != 1:
        return err + [f"harus tepat 1 segment, ada {len(segs)}"]
    seg = segs[0]
    if list(seg.keys()) != ["text", "start_time", "end_time", "speaker", "words"]:
        err.append(f"kunci segment salah: {list(seg.keys())}")
    if seg.get("speaker") != SPEAKER:
        err.append("speaker salah")
    text = seg.get("text", "")
    if text != normalize_text(text):
        err.append("text segment belum dinormalisasi")
    if naskah is not None and text != normalize_text(naskah):
        err.append("text segment != naskah")
    words = seg.get("words") or []
    if not words:
        return err + ["words kosong"]

    prev_end = None
    for i, w in enumerate(words):
        if list(w.keys()) != ["text", "start_time", "end_time"]:
            err.append(f"word[{i}] kunci salah")
            continue
        s, e = w["start_time"], w["end_time"]
        for v in (s, e):
            if not isinstance(v, (int, float)) or round(v, 2) != v:
                err.append(f"word[{i}] waktu bukan 2 desimal: {v}")
        if e < s:
            err.append(f"word[{i}] end < start")
        if prev_end is not None and s < prev_end:
            err.append(f"word[{i}] tumpang/tidak monoton")
        prev_end = e
        is_space = i % 2 == 1
        if is_space:
            if w["text"] != " ":
                err.append(f"word[{i}] harus token spasi")
            elif not (s == words[i - 1]["end_time"] and i + 1 < len(words)
                      and e == words[i + 1]["start_time"]):
                err.append(f"word[{i}] spasi tidak menyambung kata")
        else:
            if not w["text"] or " " in w["text"]:
                err.append(f"word[{i}] token kata tidak valid: {w['text']!r}")
            elif e <= s:
                err.append(f"word[{i}] durasi kata 0")
    if words[-1]["text"] == " ":
        err.append("spasi di akhir")
    tok = [w["text"] for w in words[::2]]
    if tok != text.split(" "):
        err.append("token kata != split naskah")
    if seg.get("start_time") != words[0]["start_time"] or seg.get("end_time") != words[-1]["end_time"]:
        err.append("waktu segment != kata pertama/terakhir")
    return err


def write(data: dict, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def word_tokens(data: dict) -> Iterable[dict]:
    return [w for w in data["segments"][0]["words"] if w["text"] != " "]


def _srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(data: dict, max_words: int = 14) -> str:
    """Ekspor opsional (SPEC §4.6): satu cue per kalimat, kalimat panjang dipecah per `max_words`."""
    cues: list[list[dict]] = [[]]
    for w in word_tokens(data):
        cues[-1].append(w)
        if w["text"].rstrip("\"')]»”’").endswith((".", "!", "?", "…")) or len(cues[-1]) >= max_words:
            cues.append([])
    out = []
    for i, ws in enumerate(c for c in cues if c):
        text = " ".join(w["text"] for w in ws)
        out.append(f"{i + 1}\n{_srt_time(ws[0]['start_time'])} --> {_srt_time(ws[-1]['end_time'])}\n{text}\n")
    return "\n".join(out)
