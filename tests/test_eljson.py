import json
from pathlib import Path

import numpy as np
import pytest

from app import align, eljson

FIX = Path(__file__).parent / "fixtures"


def test_tokenize_keeps_punctuation_and_hyphen():
    naskah = '"Kembalilah\n\n ke  sholat." laki-laki punya 1 juta'
    assert eljson.tokenize(naskah) == ['"Kembalilah', "ke", 'sholat."', "laki-laki", "punya", "1", "juta"]


def test_build_structure_and_spaces():
    d = eljson.build("Ada  orang\nbaik.", [(0.4, 0.62), (0.74, 1.2), (1.3, 1.6)])
    assert eljson.validate(d, "Ada orang baik.") == []
    w = d["segments"][0]["words"]
    assert [x["text"] for x in w] == ["Ada", " ", "orang", " ", "baik."]
    assert w[1] == {"text": " ", "start_time": 0.62, "end_time": 0.74}
    assert d["segments"][0]["start_time"] == 0.4 and d["segments"][0]["end_time"] == 1.6
    assert d["language_code"] is None


def test_build_fixes_overlap_rounding_and_zero_duration():
    d = eljson.build("a b c", [(0.123, 0.5), (0.4, 0.4), (0.41, 0.9)])
    assert eljson.validate(d) == []
    tok = eljson.word_tokens(d)
    assert tok[0]["start_time"] == 0.12
    assert tok[1]["start_time"] >= tok[0]["end_time"] and tok[1]["end_time"] > tok[1]["start_time"]


def test_build_rejects_count_mismatch():
    with pytest.raises(ValueError):
        eljson.build("a b", [(0, 1)])


def test_validator_catches_errors():
    d = eljson.build("a b", [(0, 1), (1.2, 2)])
    d["segments"][0]["words"][2]["start_time"] = 0.5
    assert eljson.validate(d)


@pytest.mark.skipif(not (FIX / "sampel1.wav.json").exists(), reason="fixture lokal tidak tersedia")
def test_fixture_schema_matches():
    """Kunci & struktur keluaran sama dengan fixture asli (tanpa membaca isi utuh)."""
    ref = json.loads((FIX / "sampel1.wav.json").read_text(encoding="utf-8"))
    out = eljson.build(ref["segments"][0]["text"], [(w["start_time"], w["end_time"])
                                                     for w in eljson.word_tokens(ref)])
    assert list(out) == list(ref)
    assert list(out["segments"][0]) == list(ref["segments"][0])
    assert out["segments"][0]["speaker"] == ref["segments"][0]["speaker"]
    assert [w["text"] for w in out["segments"][0]["words"]] == [w["text"] for w in ref["segments"][0]["words"]]


def test_map_to_tokens_uses_original_text():
    toks = ['"Halo,', "dunia."]
    words = [(' "Halo', 0.0, 0.3), (",", 0.3, 0.3), (" dunia", 0.4, 0.8), (".", 0.8, 0.8)]
    assert align._map_to_tokens(toks, words) == [(0.0, 0.3), (0.4, 0.8)]


def test_map_to_tokens_interpolates_unmatched():
    t = align._map_to_tokens(["a", "xyz", "b"], [(" a", 0.0, 1.0), (" b", 2.0, 3.0)])
    assert t[1] == (1.0, 2.0)


def test_snap_onsets_moves_start_back_to_sound():
    sr = align.SR
    audio = np.zeros(sr * 2, dtype=np.float32)
    audio[int(0.5 * sr):int(1.5 * sr)] = 0.5  # suara mulai 0.5 dtk
    out = align._snap_onsets(audio, [(0.8, 1.4)], rel_db=50, max_shift=0.6)
    assert abs(out[0][0] - 0.5) < 0.011


def test_snap_onsets_first_word_from_zero_moves_forward():
    sr = align.SR
    audio = np.zeros(sr * 2, dtype=np.float32)
    audio[int(0.3 * sr):int(1.5 * sr)] = 0.5
    out = align._snap_onsets(audio, [(0.0, 0.8), (0.9, 1.4)], rel_db=50, max_shift=0.6)
    assert abs(out[0][0] - 0.3) < 0.011 and out[1][0] == 0.8  # suara bersambung -> mundur ke akhir kata 1
