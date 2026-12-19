"""Uji watcher tanpa model: alignment ditiru, unduhan disimulasikan di folder sementara."""
import threading
import time
import wave
from pathlib import Path

from app import eljson, project, watcher

NASKAH = "Halo semua, ini uji watcher."


def _wav_bytes(tmp: Path, sec: float = 2.0) -> bytes:
    p = tmp / "_src.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"\x00\x00" * int(24000 * sec))
    data = p.read_bytes()
    p.unlink()
    return data


def _fake_align(wav, naskah):
    toks = eljson.tokenize(naskah)
    return eljson.build(naskah, [(i * 0.4, i * 0.4 + 0.3) for i in range(len(toks))])


def test_matches_and_downloads_dir():
    assert watcher.matches(Path("Generated Audio December 19, 2026.wav"), "Generated Audio*.wav")
    assert watcher.matches(Path("generated audio (1).WAV"), "Generated Audio*.wav")
    assert not watcher.matches(Path("Generated Audio.wav.crdownload"), "Generated Audio*.wav")
    assert not watcher.matches(Path("lagu.wav"), "Generated Audio*.wav")
    assert watcher.downloads_dir({"downloads_dir": ""}) == Path.home() / "Downloads"


def test_wait_ignores_existing_and_waits_until_stable(tmp_path):
    dl = tmp_path / "dl"
    dl.mkdir()
    (dl / "Generated Audio lama.wav").write_bytes(b"x" * 10)  # sudah ada -> diabaikan
    data = _wav_bytes(tmp_path)

    def browser():  # tulis bertahap sebagai .crdownload lalu ganti nama (seperti Chrome)
        time.sleep(0.3)
        (dl / "lain.txt").write_text("bukan audio")
        part = dl / "Generated Audio baru.wav.crdownload"
        with open(part, "wb") as f:
            for i in range(0, len(data), 20000):
                f.write(data[i:i + 20000])
                f.flush()
                time.sleep(0.05)
        part.rename(dl / "Generated Audio baru.wav")

    threading.Thread(target=browser).start()
    t0 = time.monotonic()
    got = watcher.wait_for_download(dl, stable_sec=0.5, poll_sec=0.1, timeout=10)
    assert got == dl / "Generated Audio baru.wav"
    assert time.monotonic() - t0 >= 0.5


def test_wait_timeout_and_stop(tmp_path):
    assert watcher.wait_for_download(tmp_path, stable_sec=0.2, poll_sec=0.05, timeout=0.3) is None
    ev = threading.Event()
    ev.set()
    assert watcher.wait_for_download(tmp_path, stop=ev, timeout=5) is None


def test_process_moves_and_writes_json(tmp_path):
    folder = project.new_project("Uji Watcher", NASKAH, base=tmp_path / "out")
    src = tmp_path / "Generated Audio x.wav"
    src.write_bytes(_wav_bytes(tmp_path))
    msgs = []
    info = watcher.process(src, folder, align_fn=_fake_align, on_status=msgs.append)
    wav = project.audio_path(folder)
    assert not src.exists() and wav.exists()
    assert info["json"] == Path(str(wav) + ".json") and info["json"].exists()
    assert info["errors"] == [] and info["duration_sec"] == 2.0
    meta = (folder / "meta.json").read_text(encoding="utf-8")
    assert '"source": "ai-studio"' in meta
    assert any("JSON selesai" in m for m in msgs)


def test_audio_watcher_end_to_end(tmp_path):
    dl, out = tmp_path / "dl", tmp_path / "out"
    dl.mkdir()
    folder = project.new_project("E2E", NASKAH, base=out)
    done = threading.Event()
    w = watcher.AudioWatcher(folder, cfg={"downloads_dir": str(dl), "stable_sec": 0.3, "poll_sec": 0.05},
                             align_fn=_fake_align, on_done=lambda r, e: done.set()).start()
    time.sleep(0.2)
    (dl / "Generated Audio (1).wav").write_bytes(_wav_bytes(tmp_path))
    assert done.wait(10)
    assert w.error is None and w.result["json"].exists()
    assert not w.running
