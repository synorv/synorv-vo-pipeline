"""Naskah -> WAV lewat Gemini TTS (SPEC §4.3).

CLI:
  python -m app.tts_gemini --set-key                      # simpan API key ke Windows Credential Manager
  python -m app.tts_gemini --test-key
  python -m app.tts_gemini naskah.txt --judul "Judul" --preset narator-netral [--align]
  python -m app.tts_gemini --usage
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import re
import sys
import time
import tomllib
import wave
from pathlib import Path

from app import project
from app.eljson import strip_audio_tags

from app.paths import ROOT  # noqa: E402  (repo saat pengembangan, %LOCALAPPDATA% saat terpasang)
PRESETS_DIR = ROOT / "presets"
KEYRING_SERVICE = "vo-pipeline"
OLD_KEYRING_SERVICE = "synorv-vo-pipeline"  # nama lama; dipindah otomatis
KEYRING_USER = "gemini_api_key"
SAMPLE_RATE = 24000
DEFAULTS = {
    "model": "gemini-3.1-flash-tts-preview",
    "words_per_sec": 2.4,       # kecepatan bicara perkiraan (bahasa Indonesia)
    "max_duration_ratio": 1.6,  # durasi > perkiraan × ini (+ toleransi) => "Periksa audio"
    "min_duration_ratio": 0.4,  # durasi < perkiraan × ini => audio terpotong?
    "duration_slack_sec": 3.0,
}
PRESET_FIELDS = ("voice", "audio_profile", "scene", "directors_notes", "sample_context", "style")
# Gemini 3.8 (API Interactions): naskah dibaca verbatim; arahan lewat speech_metadata.style.
MODELS_38 = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")


def is_38(model: str) -> bool:
    return str(model).startswith("gemini-3.8")


class TTSError(RuntimeError):
    pass


class QuotaError(TTSError):
    pass


class NoKeyError(TTSError):
    pass


# ---------- konfigurasi & preset ----------

def load_config(path: Path | None = None) -> dict:
    path = path or ROOT / "config.toml"
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(tomllib.loads(path.read_text(encoding="utf-8")).get("tts", {}))
    return cfg


def list_presets(folder: Path = PRESETS_DIR) -> list[str]:
    return sorted(p.stem for p in folder.glob("*.toml"))


def load_preset(name: str, folder: Path = PRESETS_DIR) -> dict:
    p = folder / f"{name}.toml"
    if not p.exists():
        raise TTSError(f"Preset '{name}' tidak ada. Tersedia: {', '.join(list_presets(folder)) or '-'}")
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    preset = {k: str(data.get(k, "")).strip() for k in PRESET_FIELDS}
    if not preset["voice"]:
        raise TTSError(f"Preset '{name}' belum mengisi 'voice'.")
    return preset


def save_preset(name: str, preset: dict, folder: Path = PRESETS_DIR) -> Path:
    import tomli_w

    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{project.slugify(name)}.toml"
    p.write_text(tomli_w.dumps({k: str(preset.get(k, "")) for k in PRESET_FIELDS}), encoding="utf-8")
    return p


# ---------- teks ----------

def build_prompt(naskah: str, preset: dict) -> str:
    parts = [
        "Synthesize speech for the performance defined below. The profile, scene,\n"
        "director's notes, and context are direction only. Do NOT speak them.\n"
        "Speak ONLY the lines under #### TRANSCRIPT."
    ]
    if preset.get("audio_profile"):
        parts.append(f"# AUDIO PROFILE: {preset['audio_profile']}")
    if preset.get("scene"):
        parts.append(f"## THE SCENE: {preset['scene']}")
    if preset.get("directors_notes"):
        parts.append(f"### DIRECTOR'S NOTES\n{preset['directors_notes']}")
    if preset.get("sample_context"):
        parts.append(f"### SAMPLE CONTEXT\n{preset['sample_context']}")
    parts.append(f"#### TRANSCRIPT\n{naskah.strip()}")
    return "\n\n".join(parts)


def build_style(preset: dict) -> str:
    """Arahan gaya untuk Gemini 3.8 (speech_metadata.style). Kolom 'style' bila diisi; bila kosong,
    gabungan audio profile + scene + director's notes."""
    if preset.get("style"):
        return " ".join(preset["style"].split())
    parts = [preset.get(k, "") for k in ("audio_profile", "scene", "directors_notes")]
    return " ".join(" ".join(p for p in parts if p).split())


def check_duration(duration: float, naskah: str, cfg: dict | None = None) -> str | None:
    """Kembalikan alasan "Periksa audio" bila durasi tak wajar untuk jumlah kata, selain itu None."""
    cfg = {**DEFAULTS, **(cfg or {})}
    n = len(strip_audio_tags(naskah).split())
    est = n / float(cfg["words_per_sec"])
    if duration > est * float(cfg["max_duration_ratio"]) + float(cfg["duration_slack_sec"]):
        return (f"Durasi {duration:.1f} dtk jauh melebihi perkiraan {est:.1f} dtk untuk {n} kata "
                "(arahan mungkin ikut terbaca).")
    if duration < est * float(cfg["min_duration_ratio"]):
        return f"Durasi {duration:.1f} dtk jauh di bawah perkiraan {est:.1f} dtk (audio terpotong?)."
    return None


# ---------- API key (keyring) ----------

def get_key() -> str | None:
    import keyring

    key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    if not key:  # pindahkan key dari nama layanan lama
        key = keyring.get_password(OLD_KEYRING_SERVICE, KEYRING_USER)
        if key:
            keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
            try:
                keyring.delete_password(OLD_KEYRING_SERVICE, KEYRING_USER)
            except keyring.errors.PasswordDeleteError:
                pass
    return key


def set_key(key: str) -> None:
    import keyring

    key = key.strip()
    if not key:
        raise ValueError("API key kosong.")
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)


def delete_key() -> None:
    import keyring
    from keyring.errors import PasswordDeleteError

    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except PasswordDeleteError:
        pass


def key_fingerprint(key: str) -> str:
    """Sidik pendek (bukan key) untuk menghitung kuota per key."""
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def _client(key: str | None):
    from google import genai

    key = key or get_key()
    if not key:
        raise NoKeyError("API key Gemini belum diisi. Isi di Pengaturan (atau --set-key), "
                         "atau pakai mode 'Tunggu dari AI Studio'.")
    # model TTS hanya tersedia di v1beta (SDK 3.x memakai v1 secara bawaan)
    return genai.Client(api_key=key, http_options={"api_version": "v1beta"}), key


def test_key(key: str | None = None) -> str:
    """Cek key tanpa memakai kuota TTS (hanya mengambil info model)."""
    from google.genai import errors

    client, _ = _client(key)
    cfg = load_config()
    try:
        m = client.models.get(model=cfg["model"])
    except errors.APIError as e:
        raise TTSError(f"Key ditolak / model tidak tersedia ({e.code}): {_short(e)}") from None
    return f"Key valid. Model: {m.name}"


# ---------- pemakaian harian ----------

def _usage_path() -> Path:
    return project.output_dir() / "usage.json"


def load_usage(path: Path | None = None) -> dict:
    p = path or _usage_path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def record_usage(fp: str, ok: bool, path: Path | None = None, today: dt.date | None = None) -> dict:
    """Catat satu request ke usage.json: {tanggal: {fp: {requests, ok}}}. Simpan 30 hari terakhir."""
    p = path or _usage_path()
    usage = load_usage(p)
    day = (today or dt.date.today()).isoformat()
    entry = usage.setdefault(day, {}).setdefault(fp, {"requests": 0, "ok": 0})
    entry["requests"] += 1
    entry["ok"] += int(ok)
    usage = dict(sorted(usage.items())[-30:])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(usage, indent=2), encoding="utf-8")
    return entry


def used_today(fp: str, path: Path | None = None, today: dt.date | None = None) -> int:
    """Jumlah permintaan TTS dari aplikasi ini hari ini (tanggal lokal). Bukan angka dari Google."""
    day = (today or dt.date.today()).isoformat()
    return load_usage(path).get(day, {}).get(fp, {}).get("requests", 0)


def usage_text(fp: str, path: Path | None = None, today: dt.date | None = None) -> str:
    """Mis. '00:00/19/12/2026 - 00:00/20/12/2026 jumlah penggunaan 3'."""
    d = today or dt.date.today()
    f = lambda x: f"00:00/{x:%d/%m/%Y}"  # noqa: E731
    return f"{f(d)} - {f(d + dt.timedelta(days=1))} jumlah penggunaan {used_today(fp, path, d)}"


# ---------- kuota habis (429): baca alasan dari Google ----------

def _pacific_offset(t: dt.datetime) -> dt.timedelta:
    """Offset waktu Pacific (aturan DST AS) untuk waktu UTC t, tanpa database zona waktu."""
    def nth_sunday(year, month, n):
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    y = t.year
    start = dt.datetime.combine(nth_sunday(y, 3, 2), dt.time(10), dt.timezone.utc)  # 02:00 PST
    end = dt.datetime.combine(nth_sunday(y, 11, 1), dt.time(9), dt.timezone.utc)   # 02:00 PDT
    return dt.timedelta(hours=-7 if start <= t < end else -8)


def next_quota_reset(now: dt.datetime | None = None) -> dt.datetime:
    """Kuota harian Gemini direset tengah malam waktu Pacific -> waktu lokal laptop."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
    pac = now + _pacific_offset(now)
    midnight = dt.datetime.combine(pac.date() + dt.timedelta(days=1), dt.time(), dt.timezone.utc)
    reset = midnight - _pacific_offset(midnight - dt.timedelta(hours=8))
    return reset.astimezone()


def quota_message(e: Exception, now: dt.datetime | None = None) -> str:
    """Pesan jelas dari detail error 429 Google (QuotaFailure + RetryInfo)."""
    details = getattr(e, "details", None) or {}
    err = details.get("error", details) if isinstance(details, dict) else {}
    ids, retry = [], None
    for d in err.get("details", []) or []:
        for v in d.get("violations", []) or []:
            ids.append(str(v.get("quotaId", "")) + " " + str(v.get("quotaMetric", "")))
        if d.get("retryDelay"):
            try:
                retry = float(str(d["retryDelay"]).rstrip("s"))
            except ValueError:
                pass
    text = " ".join(ids).lower()
    if "perday" in text or "per_day" in text:
        r = next_quota_reset(now)
        return (f"Kuota harian Gemini habis. Bisa dipakai lagi mulai pukul {r:%H:%M}, {r:%d/%m/%Y} "
                "(tengah malam waktu Pacific). Sementara itu pakai mode 'Tunggu dari AI Studio'.")
    if "perminute" in text or "per_minute" in text:
        wait = f"{int(retry + 0.999)} detik" if retry else "1 menit"
        return f"Batas per menit Gemini tercapai. Coba lagi dalam {wait}."
    wait = f" Coba lagi dalam {int(retry + 0.999)} detik." if retry else ""
    return f"Kuota Gemini habis/terbatas (429).{wait} Atau pakai mode 'Tunggu dari AI Studio'."


# ---------- sintesis ----------

def _short(e: Exception) -> str:
    return str(getattr(e, "message", None) or e).splitlines()[0][:200]


def write_wav(pcm: bytes, path: Path, rate: int = SAMPLE_RATE) -> float:
    """PCM 16-bit mono -> WAV. Kembalikan durasi (detik)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return len(pcm) / 2 / rate


def _rate_from_mime(mime: str | None) -> int:
    m = re.search(r"rate=(\d+)", mime or "")
    return int(m.group(1)) if m else SAMPLE_RATE


def synthesize(naskah: str, preset: dict, out_wav: Path, key: str | None = None,
               cfg: dict | None = None) -> dict:
    """Seluruh naskah dalam SATU request -> WAV. Kembalikan info (durasi, model, voice, ...)."""
    from google.genai import errors, types

    cfg = {**load_config(), **(cfg or {})}
    if is_38(cfg["model"]):
        return _synthesize_38(naskah, preset, out_wav, key, cfg)
    client, key = _client(key)
    fp = key_fingerprint(key)
    prompt = build_prompt(naskah, preset)
    t0 = time.perf_counter()
    try:
        resp = client.models.generate_content(
            model=cfg["model"],
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=preset["voice"]))),
            ),
        )
    except errors.APIError as e:
        record_usage(fp, ok=False)
        if e.code == 429 or "RESOURCE_EXHAUSTED" in str(e):
            raise QuotaError(quota_message(e)) from None
        raise TTSError(f"Gemini TTS gagal ({e.code}): {_short(e)}") from None
    except Exception as e:  # jaringan, dll.
        record_usage(fp, ok=False)
        raise TTSError(f"Gemini TTS gagal: {_short(e)}") from None

    inline = None
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else None) or []:
            if part.inline_data and part.inline_data.data:
                inline = part.inline_data
                break
        if inline:
            break
    if inline is None:
        record_usage(fp, ok=False)
        reason = resp.candidates[0].finish_reason if resp.candidates else "tanpa kandidat"
        raise TTSError(f"Respons Gemini tidak berisi audio ({reason}).")
    record_usage(fp, ok=True)
    duration = write_wav(inline.data, out_wav, _rate_from_mime(inline.mime_type))
    return {
        "tts_model": cfg["model"], "voice": preset["voice"], "duration_sec": round(duration, 2),
        "tts_sec": round(time.perf_counter() - t0, 1), "warning": check_duration(duration, naskah, cfg),
        "usage": usage_text(fp),
    }


def _audio_bytes(data) -> bytes:
    import base64

    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    return base64.b64decode(str(data))


def _pcm_from_audio(raw: bytes, mime: str | None, rate: int | None) -> tuple[bytes, int]:
    """WAV (RIFF) atau PCM L16 mentah -> (pcm 16-bit mono, sample rate)."""
    if raw[:4] == b"RIFF":
        import io

        with wave.open(io.BytesIO(raw)) as w:
            return w.readframes(w.getnframes()), w.getframerate()
    return raw, int(rate or _rate_from_mime(mime))


def _synthesize_38(naskah: str, preset: dict, out_wav: Path, key: str | None, cfg: dict) -> dict:
    """Gemini 3.8 lewat API Interactions: teks = naskah saja (dibaca verbatim), arahan preset masuk
    speech_metadata.style sehingga TIDAK ikut terucap. Tag sesaat memakai <...> (mis. <short pause>)."""
    client, key = _client(key)
    fp = key_fingerprint(key)
    text = {"type": "text", "text": naskah.strip()}
    style = build_style(preset)
    if style:
        text["annotations"] = [{"type": "speech_metadata", "style": style}]
    t0 = time.perf_counter()
    try:
        it = client.interactions.create(
            model=cfg["model"],
            input=[{"type": "user_input", "content": [text]}],
            response_format={"type": "audio"},
            generation_config={"speech_config": [{"voice": preset["voice"]}]},
        )
    except Exception as e:  # noqa: BLE001  (errors API Interactions berbeda kelas dari generate_content)
        record_usage(fp, ok=False)
        code = getattr(e, "status_code", None) or getattr(e, "code", None)
        if code == 429 or "RESOURCE_EXHAUSTED" in str(e):
            body = getattr(e, "body", None)
            details = getattr(e, "details", None) or (body if isinstance(body, dict) else {})
            raise QuotaError(quota_message(type("E", (), {"details": details})())) from None
        raise TTSError(f"Gemini TTS gagal ({code or '-'}): {_short(e)}") from None

    audio = getattr(it, "output_audio", None)
    if audio is None or not audio.data:
        record_usage(fp, ok=False)
        raise TTSError(f"Respons Gemini 3.8 tidak berisi audio (status {getattr(it, 'status', '-')}).")
    record_usage(fp, ok=True)
    pcm, rate = _pcm_from_audio(_audio_bytes(audio.data), getattr(audio, "mime_type", None),
                                getattr(audio, "sample_rate", None))
    duration = write_wav(pcm, out_wav, rate)
    return {
        "tts_model": cfg["model"], "voice": preset["voice"], "duration_sec": round(duration, 2),
        "tts_sec": round(time.perf_counter() - t0, 1), "warning": check_duration(duration, naskah, cfg),
        "usage": usage_text(fp), "style": style,
    }


# ---------- contoh suara preset ("Dengar contoh", di-cache) ----------

SAMPLE_TEXT = ("Halo, ini contoh suara untuk preset ini. Kalau gaya bicaranya sudah pas, "
               "preset ini siap dipakai untuk voice-over berikutnya.")
VOICES = ("Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe",
          "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Algenib",
          "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux", "Pulcherrima",
          "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat")


def sample_path(name: str, folder: Path = PRESETS_DIR) -> Path:
    return folder / f"{project.slugify(name)}.wav"


def _sample_sig(preset: dict, model: str) -> str:
    raw = json.dumps([model, SAMPLE_TEXT, *(str(preset.get(k, "")) for k in PRESET_FIELDS)],
                     ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _sig_path(folder: Path) -> Path:
    return folder / "_samples.json"


def cached_sample(name: str, preset: dict, cfg: dict | None = None,
                  folder: Path = PRESETS_DIR) -> Path | None:
    """WAV contoh bila ada DAN dibuat dari preset + model yang sama persis; selain itu None."""
    cfg = {**load_config(), **(cfg or {})}
    wav = sample_path(name, folder)
    try:
        sigs = json.loads(_sig_path(folder).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        sigs = {}
    if wav.exists() and sigs.get(wav.stem) == _sample_sig(preset, cfg["model"]):
        return wav
    return None


def make_sample(name: str, preset: dict, key: str | None = None, cfg: dict | None = None,
                folder: Path = PRESETS_DIR) -> dict:
    """Buat contoh suara pendek (1 request kuota) dan simpan sebagai presets/<nama>.wav."""
    cfg = {**load_config(), **(cfg or {})}
    wav = sample_path(name, folder)
    info = synthesize(SAMPLE_TEXT, preset, wav, key=key, cfg=cfg)
    p = _sig_path(folder)
    try:
        sigs = json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        sigs = {}
    sigs[wav.stem] = _sample_sig(preset, cfg["model"])
    p.write_text(json.dumps(sigs, indent=2), encoding="utf-8")
    return {**info, "wav": wav}


# ---------- CLI ----------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Naskah -> WAV lewat Gemini TTS (SATU request per naskah)")
    p.add_argument("naskah", nargs="?", help="file naskah .txt (UTF-8)")
    p.add_argument("--judul", help="judul singkat untuk nama folder (default: nama file naskah)")
    p.add_argument("--preset", help="preset suara di presets/ (default: yang pertama)")
    p.add_argument("--model", help="override model TTS")
    p.add_argument("--align", action="store_true", help="lanjutkan alignment -> <slug>.wav.json")
    p.add_argument("--force", action="store_true", help="tetap tulis JSON walau 'Periksa audio'")
    p.add_argument("--set-key", action="store_true", help="simpan API key (input tersembunyi)")
    p.add_argument("--delete-key", action="store_true")
    p.add_argument("--test-key", action="store_true")
    p.add_argument("--usage", action="store_true", help="tampilkan pemakaian & sisa hari ini")
    a = p.parse_args(argv)

    try:
        if a.set_key:
            set_key(getpass.getpass("Tempel API key Gemini (tidak ditampilkan): "))
            print("Key tersimpan di Windows Credential Manager.")
            return 0
        if a.delete_key:
            delete_key()
            print("Key dihapus.")
            return 0
        if a.test_key:
            print(test_key())
            return 0
        if a.usage:
            key = get_key()
            if not key:
                print("Belum ada key.")
                return 1
            fp = key_fingerprint(key)
            print(usage_text(fp))
            return 0
        if not a.naskah:
            p.error("butuh file naskah (atau --set-key / --test-key / --usage)")

        naskah = Path(a.naskah).read_text(encoding="utf-8")
        if not strip_audio_tags(naskah):
            p.error("Naskah kosong.")
        presets = list_presets()
        name = a.preset or (presets[0] if presets else None)
        if not name:
            p.error("Belum ada preset di presets/.")
        preset = load_preset(name)
        cfg = {"model": a.model} if a.model else {}
        folder = project.new_project(a.judul or Path(a.naskah).stem, naskah)
        wav = project.audio_path(folder)
        print(f"Membuat audio ({name}, voice {preset['voice']}) -> {wav} ...")
        info = synthesize(naskah, preset, wav, cfg=cfg)
        project.write_meta(folder, preset=name, **{k: v for k, v in info.items()
                                                   if k not in ("usage",)})
        print(f"OK {info['duration_sec']} dtk audio | {info['tts_sec']} dtk proses | "
              f"{info['usage']}")
        if info["warning"]:
            print(f"PERIKSA AUDIO: {info['warning']}")
        if a.align:
            if info["warning"] and not a.force:
                print("JSON tidak ditulis. Dengarkan audionya, lalu jalankan:\n"
                      f'  python -m app.align "{wav}" "{folder / "naskah.txt"}"')
                return 2
            from app import align, eljson

            t0 = time.perf_counter()
            text = strip_audio_tags(naskah)
            data = align.align(wav, text)
            errs = eljson.validate(data, text)
            out = eljson.write(data, str(wav) + ".json")
            project.write_meta(folder, align_sec=round(time.perf_counter() - t0, 1))
            print(f"{out} | validator: {'OK' if not errs else errs}")
            return 0 if not errs else 1
        return 0
    except TTSError as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
