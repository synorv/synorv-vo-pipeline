"""Uji akurasi alignment vs fixture ElevenLabs (SPEC §7). Mencetak angka saja.

Jalankan: .venv\\Scripts\\python -m tests.accuracy [--model small] [--backend faster-whisper]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import soundfile as sf

from app import align, eljson

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MEAN_MAX, P95_MAX, P95_FRAC = 0.08, 0.15, 0.95


def evaluate(wav: Path, cfg: dict | None = None) -> dict:
    ref = json.loads(Path(str(wav) + ".json").read_text(encoding="utf-8"))
    naskah = ref["segments"][0]["text"]
    t0 = time.perf_counter()
    out = align.align(wav, naskah, cfg)
    dt = time.perf_counter() - t0
    rw, ow = eljson.word_tokens(ref), eljson.word_tokens(out)
    same = [r["text"] for r in rw] == [o["text"] for o in ow]
    diffs = [abs(r["start_time"] - o["start_time"]) for r, o in zip(rw, ow)]
    diffs_end = [abs(r["end_time"] - o["end_time"]) for r, o in zip(rw, ow)]
    within = sum(d <= P95_MAX for d in diffs) / len(diffs)
    mean = sum(diffs) / len(diffs)
    errs = eljson.validate(out, naskah)
    return {
        "name": wav.stem, "dur": sf.info(str(wav)).duration, "proc": dt,
        "tokens_ok": same and len(rw) == len(ow), "n": len(ow), "valid": not errs,
        "mean": mean, "within": within, "max": max(diffs),
        "mean_end": sum(diffs_end) / len(diffs_end),
        "pass": same and not errs and mean <= MEAN_MAX and within >= P95_FRAC,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model")
    p.add_argument("--backend")
    a = p.parse_args()
    cfg = {k: v for k, v in (("model", a.model), ("backend", a.backend)) if v}
    print(f"{'fixture':10} {'dur':>6} {'proses':>7} {'tok':>4} {'valid':>5} "
          f"{'mean':>6} {'<=.15':>6} {'max':>6} {'mEnd':>6} hasil")
    ok = True
    for wav in sorted(FIXTURES.glob("*.wav")):
        r = evaluate(wav, cfg)
        ok &= r["pass"]
        print(f"{r['name']:10} {r['dur']:6.1f} {r['proc']:7.1f} {str(r['tokens_ok'])[0]:>4} "
              f"{str(r['valid'])[0]:>5} {r['mean']:6.3f} {r['within']:6.1%} {r['max']:6.2f} "
              f"{r['mean_end']:6.3f} {'LULUS' if r['pass'] else 'GAGAL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
