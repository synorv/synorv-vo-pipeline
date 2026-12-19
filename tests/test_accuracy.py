"""Uji akurasi SPEC §7 terhadap fixture ElevenLabs (lambat: memuat model Whisper)."""
from pathlib import Path

import pytest

from tests.accuracy import FIXTURES, MEAN_MAX, P95_FRAC, evaluate

WAVS = sorted(FIXTURES.glob("*.wav"))


@pytest.mark.slow
@pytest.mark.parametrize("wav", WAVS, ids=[w.stem for w in WAVS])
def test_fixture_accuracy(wav: Path):
    r = evaluate(wav)
    assert r["tokens_ok"], "jumlah/teks token berbeda"
    assert r["valid"], "validator §3 gagal"
    assert r["mean"] <= MEAN_MAX, f"mean {r['mean']:.3f}"
    assert r["within"] >= P95_FRAC, f"<=0.15 hanya {r['within']:.1%}"
    # target kecepatan §4.2: 60 dtk audio < 90 dtk (beri toleransi muat model di fixture pertama)
    assert r["proc"] < r["dur"] * 1.5 + 30
