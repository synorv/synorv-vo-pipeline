"""Fase 5: folder data aplikasi terpasang, unduh model dengan progres, alamat LAN."""
import tomllib
from pathlib import Path

from app import models, paths, ui


def test_ensure_data_dir_copies_defaults(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    (bundle / "presets").mkdir(parents=True)
    (bundle / "config.toml").write_text('[paths]\noutput_dir = "output"  # komentar\n', encoding="utf-8")
    (bundle / "presets" / "a.toml").write_text('voice = "Kore"\n', encoding="utf-8")
    monkeypatch.setattr(paths, "documents_dir", lambda: tmp_path / "Docs")
    data = tmp_path / "data"
    paths.ensure_data_dir(data, bundle)
    cfg = tomllib.loads((data / "config.toml").read_text(encoding="utf-8"))
    assert Path(cfg["paths"]["output_dir"]) == tmp_path / "Docs" / paths.APP_NAME
    assert "# komentar" in (data / "config.toml").read_text(encoding="utf-8")
    assert (data / "presets" / "a.toml").exists()
    # jalan kedua tidak menimpa pengaturan pengguna
    (data / "config.toml").write_text('[paths]\noutput_dir = "X:/milik-pengguna"\n', encoding="utf-8")
    paths.ensure_data_dir(data, bundle)
    assert "milik-pengguna" in (data / "config.toml").read_text(encoding="utf-8")


def test_ensure_data_dir_noop_in_repo():
    assert paths.ensure_data_dir(paths.BUNDLE, paths.BUNDLE) == paths.BUNDLE


def test_models_not_cached_in_empty_dir(tmp_path):
    assert not models.is_cached("medium", "faster-whisper", str(tmp_path))
    assert not models.is_cached("small", "whisper", str(tmp_path))


def test_models_ensure_reports_progress(tmp_path, monkeypatch):
    import faster_whisper.utils as fwu

    repo_dir = tmp_path / "models--Systran--faster-whisper-tiny"

    def fake_download(size, cache_dir=None, **kw):
        repo_dir.mkdir(parents=True, exist_ok=True)
        for i in range(4):
            (repo_dir / f"part{i}").write_bytes(b"x" * 250)
            import time
            time.sleep(0.05)
        return str(repo_dir)

    monkeypatch.setattr(models, "is_cached", lambda *a: False)
    monkeypatch.setattr(models, "_total_bytes", lambda repo: 1000)
    monkeypatch.setattr(fwu, "download_model", fake_download)
    seen = []
    models.ensure("tiny", "faster-whisper", str(tmp_path), progress=lambda f, m: seen.append((f, m)),
                  poll=0.02)
    fracs = [f for f, _ in seen if f is not None]
    assert fracs[0] == 0.0 and fracs[-1] == 1.0
    assert fracs == sorted(fracs)
    assert "Mengunduh model 'tiny'" in " ".join(m for _, m in seen)


def test_models_ensure_error_message(tmp_path, monkeypatch):
    import faster_whisper.utils as fwu
    import pytest

    def boom(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(models, "is_cached", lambda *a: False)
    monkeypatch.setattr(models, "_total_bytes", lambda repo: None)
    monkeypatch.setattr(fwu, "download_model", boom)
    with pytest.raises(RuntimeError, match="koneksi internet"):
        models.ensure("tiny", "faster-whisper", str(tmp_path), poll=0.01)


def test_lan_urls_format():
    for u in ui.lan_urls(7860):
        assert u.startswith("http://") and u.endswith(":7860") and "127.0.0.1" not in u
