"""Uji Fase 4 tanpa model/jaringan: logika proyek UI, pengaturan, SRT, cache contoh suara."""
import json
import time
import tomllib
import wave

from app import eljson, project, settings, tts_gemini as tts, ui

NASKAH = "Halo semua. Ini uji UI, apakah berjalan? Ya!"
PRESET = {"voice": "Kore", "audio_profile": "Narator", "scene": "", "directors_notes": "", "sample_context": ""}


def _fake_align(wav, naskah):
    toks = eljson.tokenize(naskah)
    return eljson.build(naskah, [(i * 0.5, i * 0.5 + 0.4) for i in range(len(toks))])


def _write_wav(p, sec=1.0):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"\x00\x00" * int(24000 * sec))


def test_save_naskah_creates_then_updates(tmp_path):
    f = ui.save_naskah(None, "", NASKAH, base=tmp_path)
    assert f.name.endswith("_halo-semua-ini-uji-ui-apakah")
    f2 = ui.save_naskah(str(f), "judul lain", "Naskah diedit.", base=tmp_path)
    assert f2 == f and (f / "naskah.txt").read_text(encoding="utf-8") == "Naskah diedit."
    try:
        ui.save_naskah(None, "x", "  [pause]  ", base=tmp_path)
        raise AssertionError("harus gagal")
    except ValueError:
        pass


def test_run_align_srt_and_history(tmp_path):
    f = ui.save_naskah(None, "Uji", NASKAH, base=tmp_path)
    assert ui.list_history(base=tmp_path)[0][1] == "📝 naskah"
    _write_wav(project.audio_path(f))
    project.write_meta(f, preset="narator-netral", duration_sec=1.0)
    r = ui.run_align(f, align_fn=_fake_align)
    assert not r["errors"] and r["json"].name == "uji.wav.json"
    row = ui.list_history(base=tmp_path)[0]
    assert row[:4] == [f.name, "✅ JSON", "1.0 dtk", "narator-netral"]
    srt = ui.export_srt(f).read_text(encoding="utf-8")
    assert srt.count("-->") == 3  # 3 kalimat
    assert "00:00:00,000 --> 00:00:00,900\nHalo semua." in srt
    assert ui.project_info(f)["srt"] is not None


def test_history_limit_and_ignores_other_dirs(tmp_path):
    for i in range(5):
        ui.save_naskah(None, f"p{i}", NASKAH, base=tmp_path)
    (tmp_path / "bukan-proyek").mkdir()
    assert len(ui.list_history(3, base=tmp_path)) == 3
    assert len(ui.list_history(99, base=tmp_path)) == 5


def test_srt_splits_long_sentence():
    naskah = " ".join(f"k{i}" for i in range(30)) + "."
    data = _fake_align(None, naskah)
    assert eljson.to_srt(data, max_words=14).count("-->") == 3


def test_settings_set_values_keeps_comments(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('# atas\n[tts]\nmodel = "a"   # komentar\n\n[align]\nmodel = "medium"\n\n'
                 '[align.align_options]\nsuppress_silence = false\n', encoding="utf-8")
    settings.set_values({"tts": {"model": "b"}, "align": {"model": "small", "baru": 3},
                         "watch": {"downloads_dir": "C:\\Users\\x\\Unduhan"}, "ui": {"lan": True}}, p)
    text = p.read_text(encoding="utf-8")
    cfg = tomllib.loads(text)
    assert '"b"   # komentar' in text and text.startswith("# atas")
    assert cfg["tts"]["model"] == "b" and cfg["align"]["model"] == "small" and cfg["align"]["baru"] == 3
    assert cfg["align"]["align_options"] == {"suppress_silence": False}
    assert cfg["watch"]["downloads_dir"] == "C:\\Users\\x\\Unduhan" and cfg["ui"]["lan"] is True


def test_sample_cache_invalidates_on_change(tmp_path, monkeypatch):
    calls = []

    def fake_synth(naskah, preset, out_wav, key=None, cfg=None):
        calls.append(naskah)
        _write_wav(out_wav)
        return {"duration_sec": 1.0, "usage": "x"}

    monkeypatch.setattr(tts, "synthesize", fake_synth)
    cfg = {"model": "m1"}
    assert tts.cached_sample("Narator", PRESET, cfg, tmp_path) is None
    info = tts.make_sample("Narator", PRESET, cfg=cfg, folder=tmp_path)
    assert info["wav"] == tmp_path / "narator.wav" and calls == [tts.SAMPLE_TEXT]
    assert tts.cached_sample("Narator", PRESET, cfg, tmp_path) == info["wav"]
    assert tts.cached_sample("Narator", {**PRESET, "voice": "Puck"}, cfg, tmp_path) is None
    assert tts.cached_sample("Narator", PRESET, {"model": "m2"}, tmp_path) is None


def test_watch_registry_uses_watcher(tmp_path, monkeypatch):
    dl = tmp_path / "dl"
    dl.mkdir()
    monkeypatch.setattr(ui.watcher, "load_config", lambda path=None: {
        **ui.watcher.DEFAULTS, "downloads_dir": str(dl), "stable_sec": 0.3, "poll_sec": 0.1})
    f = ui.save_naskah(None, "tunggu", NASKAH, base=tmp_path / "out")
    rec = ui.start_watch(f, align_fn=_fake_align)
    time.sleep(0.5)
    _write_wav(dl / "Generated Audio December 19, 2026.wav")
    for _ in range(100):
        if rec["done"]:
            break
        time.sleep(0.1)
    assert rec["done"] and rec["error"] is None
    assert ui.project_info(f)["json"] is not None
    assert json.loads((f / "meta.json").read_text(encoding="utf-8"))["source"] == "ai-studio"
    assert ui.watch_record(f) is rec
    assert ui.stop_watch(f) is False and ui.watch_record(f) is None


def test_build_ui_smoke():
    assert ui.build() is not None


def test_panduan_lists_every_button():
    import re
    md = ui.panduan_md()
    from pathlib import Path
    src = Path(ui.__file__).read_text(encoding="utf-8")
    for label in re.findall(r'gr\.Button\("([^"]+)"', src):
        if label.startswith("Ya, buat contoh"):
            continue  # konfirmasi Dengar contoh, dijelaskan di baris tombolnya
        assert label in md, f"tombol '{label}' belum dijelaskan di Panduan"
