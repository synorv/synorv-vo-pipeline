import datetime as dt
import wave

import pytest

from app import align, eljson, project, tts_gemini as tts

PRESET = {"voice": "Kore", "audio_profile": "Narator", "scene": "", "directors_notes": "Tenang.",
          "sample_context": "", "style": ""}


def test_strip_audio_tags():
    assert eljson.strip_audio_tags("[whispers] Ada  orang\n[pause] baik.") == "Ada orang baik."
    assert eljson.tokenize(eljson.strip_audio_tags("a [laughs]b")) == ["a", "b"]
    assert eljson.strip_audio_tags("Halo <short pause> semua<laugh>.") == "Halo semua ."


def test_build_prompt_skips_empty_fields_and_keeps_tags():
    p = tts.build_prompt("[whispers] Halo semua.\n", PRESET)
    assert "# AUDIO PROFILE: Narator" in p and "### DIRECTOR'S NOTES\nTenang." in p
    assert "THE SCENE" not in p and "SAMPLE CONTEXT" not in p
    assert p.endswith("#### TRANSCRIPT\n[whispers] Halo semua.")
    assert "Kore" not in p  # voice lewat speech config


def test_presets_shipped_are_valid():
    names = tts.list_presets()
    assert len(names) >= 2
    for n in names:
        assert tts.load_preset(n)["voice"]


def test_save_and_load_preset(tmp_path):
    tts.save_preset("Gaya Baru!", PRESET, tmp_path)
    assert tts.load_preset("gaya-baru", tmp_path) == PRESET


def test_check_duration():
    naskah = " ".join(["kata"] * 24)  # perkiraan 10 dtk
    assert tts.check_duration(10.0, naskah) is None
    assert "melebihi" in tts.check_duration(25.0, naskah)
    assert "terpotong" in tts.check_duration(2.0, naskah)


def test_usage_counting(tmp_path):
    p = tmp_path / "usage.json"
    d = dt.date(2026, 12, 19)
    tts.record_usage("abc", True, p, d)
    tts.record_usage("abc", False, p, d)
    tts.record_usage("xyz", True, p, d)
    assert tts.load_usage(p)["2026-12-19"]["abc"] == {"requests": 2, "ok": 1}
    assert tts.used_today("abc", p, d) == 2
    assert tts.used_today("abc", p, dt.date(2026, 12, 20)) == 0
    assert tts.usage_text("abc", p, d) == "00:00/19/12/2026 - 00:00/20/12/2026 jumlah penggunaan 2"


def test_key_fingerprint_is_not_key():
    fp = tts.key_fingerprint("AIzaSECRET")
    assert len(fp) == 8 and "SECRET" not in fp


def test_write_wav_format(tmp_path):
    pcm = b"\x00\x00" * 24000
    dur = tts.write_wav(pcm, tmp_path / "a.wav")
    assert dur == pytest.approx(1.0)
    with wave.open(str(tmp_path / "a.wav")) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)
    assert align.load_audio(tmp_path / "a.wav").shape == (16000,)


def test_project_folder(tmp_path):
    d = dt.date(2026, 12, 19)
    f1 = project.new_project("Kenapa Harga Naik?", "naskah", tmp_path, d)
    f2 = project.new_project("Kenapa Harga Naik?", "naskah", tmp_path, d)
    assert f1.name == "2026-12-19_kenapa-harga-naik" and f2.name.endswith("-2")
    assert project.audio_path(f1).name == "kenapa-harga-naik.wav"
    project.write_meta(f1, voice="Kore")
    project.write_meta(f1, duration_sec=3.2)
    assert (f1 / "naskah.txt").read_text(encoding="utf-8") == "naskah"
    assert "Kore" in (f1 / "meta.json").read_text() and "3.2" in (f1 / "meta.json").read_text()


def test_synthesize_without_key(monkeypatch, tmp_path):
    monkeypatch.setattr(tts, "get_key", lambda: None)
    with pytest.raises(tts.NoKeyError):
        tts.synthesize("Halo.", PRESET, tmp_path / "a.wav")


class _FakeModels:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.kwargs = resp, exc, None

    def generate_content(self, **kw):
        self.kwargs = kw
        if self.exc:
            raise self.exc
        return self.resp


def _fake(monkeypatch, tmp_path, models):
    class C:
        pass
    c = C()
    c.models = models
    monkeypatch.setattr(tts, "_client", lambda key: (c, "AIzaFAKE"))
    monkeypatch.setattr(tts, "_usage_path", lambda: tmp_path / "usage.json")


def test_synthesize_writes_wav_and_counts(monkeypatch, tmp_path):
    from google.genai import types

    pcm = b"\x01\x00" * 24000 * 2
    resp = types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        parts=[types.Part(inline_data=types.Blob(data=pcm, mime_type="audio/L16;codec=pcm;rate=24000"))]))])
    models = _FakeModels(resp)
    _fake(monkeypatch, tmp_path, models)
    naskah = "[whispers] Halo semua, apa kabar hari ini?"
    info = tts.synthesize(naskah, PRESET, tmp_path / "a.wav", cfg={})
    assert info["duration_sec"] == 2.0 and info["warning"] is None and info["usage"].endswith("jumlah penggunaan 1")
    cfg = models.kwargs["config"]
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Kore"
    assert "[whispers] Halo" in models.kwargs["contents"]


def test_synthesize_quota_error(monkeypatch, tmp_path):
    from google.genai import errors

    exc = errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    _fake(monkeypatch, tmp_path, _FakeModels(exc=exc))
    with pytest.raises(tts.QuotaError, match="AI Studio"):
        tts.synthesize("Halo.", PRESET, tmp_path / "a.wav")
    assert tts.load_usage(tmp_path / "usage.json")


def _quota_exc(quota_id, retry=None):
    from google.genai import errors
    det = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaMetric": "generativelanguage.googleapis.com/generate_requests",
                            "quotaId": quota_id}]}]
    if retry:
        det.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry})
    return errors.ClientError(429, {"error": {"code": 429, "message": "quota",
                                              "status": "RESOURCE_EXHAUSTED", "details": det}})


def test_quota_message_per_minute():
    msg = tts.quota_message(_quota_exc("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "37.2s"))
    assert "per menit" in msg and "38 detik" in msg


def test_quota_message_per_day_reset_time():
    now = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)  # PST
    msg = tts.quota_message(_quota_exc("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "5s"), now)
    r = dt.datetime(2026, 12, 20, 8, 0, tzinfo=dt.timezone.utc).astimezone()
    assert "harian" in msg and f"{r:%H:%M}, {r:%d/%m/%Y}" in msg and "AI Studio" in msg


def test_next_quota_reset_summer_time():
    now = dt.datetime(2026, 7, 1, 12, 0, tzinfo=dt.timezone.utc)  # PDT
    assert tts.next_quota_reset(now) == dt.datetime(2026, 7, 2, 7, 0, tzinfo=dt.timezone.utc)


def test_build_style_38():
    assert tts.build_style(PRESET) == "Narator Tenang."
    assert tts.build_style({**PRESET, "style": " hangat,\n tenang "}) == "hangat, tenang"
    assert tts.is_38("gemini-3.8-flash-lite-tts") and not tts.is_38("gemini-3.1-flash-tts-preview")


def test_synthesize_38_uses_interactions(monkeypatch, tmp_path):
    import base64, io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\x01\x00" * 48000)

    class Audio:
        data, mime_type, sample_rate = base64.b64encode(buf.getvalue()).decode(), "audio/wav", None

    class Interactions:
        kwargs = None

        def create(self, **kw):
            Interactions.kwargs = kw
            return type("I", (), {"output_audio": Audio, "status": "completed"})()

    class C:
        interactions = Interactions()
    monkeypatch.setattr(tts, "_client", lambda key: (C(), "AIzaFAKE"))
    monkeypatch.setattr(tts, "_usage_path", lambda: tmp_path / "usage.json")
    info = tts.synthesize("Halo <short pause> semua, apa kabar?", {**PRESET, "style": "ceria"},
                          tmp_path / "a.wav", cfg={"model": "gemini-3.8-flash-tts"})
    assert info["duration_sec"] == 2.0 and info["tts_model"] == "gemini-3.8-flash-tts"
    kw = Interactions.kwargs
    text = kw["input"][0]["content"][0]
    assert text["text"] == "Halo <short pause> semua, apa kabar?"  # naskah saja, tanpa arahan
    assert text["annotations"] == [{"type": "speech_metadata", "style": "ceria"}]
    assert kw["generation_config"] == {"speech_config": [{"voice": "Kore"}]}
