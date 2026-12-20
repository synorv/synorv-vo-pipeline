"""UI Gradio (SPEC §4.5, §4.6): naskah -> audio (Gemini / AI Studio) -> timestamp -> folder.

Jalankan: python -m app.ui [--lan] [--port 7860] [--no-browser]
Fungsi tanpa Gradio (list_history, save_naskah, run_align, ...) dipisah agar bisa diuji.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import gradio as gr

from app import eljson, models, paths, project, settings, tts_gemini as tts, watcher

from app.paths import APP_NAME
KEY_URL = "https://aistudio.google.com/apikey"
AI_STUDIO_URL = "https://aistudio.google.com/generate-speech"
TTS_MODELS = ["gemini-3.1-flash-tts-preview", "gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts",
              "gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]
ALIGN_MODELS = ["base", "small", "medium"]
BRAND, BRAND_URL = "SYNORV", "https://synorv.com"
UI_DEFAULTS = {"lan": False, "port": 7860, "history": 20}
_PROJ_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_")


def _choices(options: list[str], current: str | None) -> list[str]:
    """Pilihan dropdown terkunci; nilai lama di config yang tak ada di daftar tetap ikut agar tidak error."""
    return options + [current] if current and current not in options else list(options)


def ui_config() -> dict:
    return {**UI_DEFAULTS, **settings.load().get("ui", {})}


# ---------- logika proyek (tanpa Gradio) ----------

def project_info(folder: Path) -> dict:
    folder = Path(folder)
    wav = project.audio_path(folder)
    js = Path(str(wav) + ".json")
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        meta = {}
    return {"folder": folder, "wav": wav if wav.exists() else None, "json": js if js.exists() else None,
            "srt": (folder / (wav.stem + ".srt")) if (folder / (wav.stem + ".srt")).exists() else None,
            "meta": meta}


def list_history(n: int = 20, base: Path | None = None) -> list[list]:
    """Baris riwayat: [folder, status, durasi, sumber/preset], terbaru dulu."""
    base = base or project.output_dir()
    if not base.exists():
        return []
    dirs = [d for d in base.iterdir() if d.is_dir() and _PROJ_RE.match(d.name)]
    dirs.sort(key=lambda d: (d.stat().st_mtime, d.name), reverse=True)
    rows = []
    for d in dirs[:n]:
        info = project_info(d)
        m = info["meta"]
        status = "✅ JSON" if info["json"] else ("🔊 audio" if info["wav"] else "📝 naskah")
        if m.get("warning"):
            status += " ⚠"
        dur = f"{m['duration_sec']:.1f} dtk" if isinstance(m.get("duration_sec"), (int, float)) else ""
        rows.append([d.name, status, dur, m.get("preset") or m.get("source") or ""])
    return rows


def auto_title(naskah: str, words: int = 6) -> str:
    return " ".join(eljson.strip_audio_tags(naskah).split()[:words]) or "proyek"


def save_naskah(folder: Path | str | None, title: str, naskah: str, base: Path | None = None) -> Path:
    """Proyek baru bila belum ada folder; kalau sudah ada, naskah.txt diperbarui (naskah boleh diedit)."""
    if not eljson.strip_audio_tags(naskah or ""):
        raise ValueError("Naskah kosong.")
    if folder and Path(folder).is_dir():
        Path(folder, "naskah.txt").write_text(naskah, encoding="utf-8")
        return Path(folder)
    return project.new_project((title or "").strip() or auto_title(naskah), naskah, base=base)


def panduan_md() -> str:
    try:
        return (paths.BUNDLE / "app" / "panduan.md").read_text(encoding="utf-8")
    except OSError:
        return "Panduan tidak ditemukan."


def model_status() -> str:
    from app.align import load_config
    c = load_config()
    ok = models.is_cached(c["model"], c["backend"], c["models_dir"])
    size = models.APPROX_MB.get(c["model"], "?")
    return (f"Model alignment **{c['model']}**: " +
            ("✅ sudah terunduh." if ok else f"⬇ belum diunduh (±{size} MB, sekali saja; otomatis saat "
             "timestamp pertama dibuat, atau klik tombol di bawah)."))


def ensure_model(progress: models.Progress | None = None) -> None:
    from app.align import load_config
    c = load_config()
    models.ensure(c["model"], c["backend"], c["models_dir"], progress=progress)


def _gr_progress(progress) -> models.Progress:
    return lambda frac, msg: progress(frac, desc=msg)


def lan_urls(port: int) -> list[str]:
    """Alamat yang bisa dibuka dari HP di WiFi yang sama (IP IPv4 lokal)."""
    import socket
    ips: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # tidak mengirim apa pun; hanya memilih antarmuka
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    ips = {i for i in ips if not i.startswith(("127.", "169.254."))}
    return [f"http://{ip}:{port}" for ip in sorted(ips)]


def run_align(folder: Path, align_fn: Callable | None = None,
              progress: models.Progress | None = None) -> dict:
    """Alignment WAV di folder proyek -> <slug>.wav.json (+ meta). Model diunduh dulu bila belum ada."""
    folder = Path(folder)
    wav = project.audio_path(folder)
    if not wav.exists():
        raise ValueError("Belum ada audio di proyek ini.")
    naskah = eljson.strip_audio_tags((folder / "naskah.txt").read_text(encoding="utf-8"))
    if align_fn is None:
        ensure_model(progress)
        from app.align import align as align_fn
    t0 = time.perf_counter()
    data = align_fn(wav, naskah)
    errs = eljson.validate(data, naskah)
    out = eljson.write(data, str(wav) + ".json")
    sec = round(time.perf_counter() - t0, 1)
    project.write_meta(folder, align_sec=sec)
    return {"json": out, "align_sec": sec, "errors": errs}


def export_srt(folder: Path) -> Path:
    info = project_info(folder)
    if not info["json"]:
        raise ValueError("Belum ada JSON timestamp.")
    data = json.loads(info["json"].read_text(encoding="utf-8"))
    out = Path(folder) / (project.audio_path(Path(folder)).stem + ".srt")
    out.write_text(eljson.to_srt(data), encoding="utf-8")
    return out


def key_status() -> str:
    try:
        key = tts.get_key()
    except Exception as e:  # noqa: BLE001 (keyring tidak tersedia)
        return f"Keyring tidak tersedia: {e}"
    if not key:
        return "Belum ada API key. Tanpa key, pakai mode **Tunggu dari AI Studio**."
    fp = tts.key_fingerprint(key)
    return f"Key tersimpan (sidik `{fp}`) · pemakaian dari aplikasi ini: **{tts.usage_text(fp)}**"


# ---------- pemantau AI Studio (registri per folder) ----------

_WATCH: dict[str, dict] = {}
_WATCH_LOCK = threading.Lock()


def start_watch(folder: Path, align_fn: Callable | None = None) -> dict:
    key = str(folder)
    stop_watch(folder)
    rec = {"log": [], "done": False, "result": None, "error": None}

    def on_status(s: str) -> None:
        rec["log"].append(s)

    def on_done(res, err) -> None:
        rec["result"], rec["error"], rec["done"] = res, err, True

    if align_fn is None:
        def align_fn(wav, naskah):  # unduh model dulu (sekali), progres per 10% ke log
            last = [-1]

            def prog(frac, msg):
                step = -2 if frac is None else int(frac * 10)
                if step != last[0] and (frac is not None or last[0] < 0):
                    last[0] = step
                    on_status(msg)
            ensure_model(prog)
            from app.align import align
            return align(wav, naskah)

    rec["watcher"] = watcher.AudioWatcher(folder, align_fn=align_fn, on_status=on_status,
                                          on_done=on_done).start()
    with _WATCH_LOCK:
        _WATCH[key] = rec
    return rec


def stop_watch(folder: Path | str | None) -> bool:
    with _WATCH_LOCK:
        rec = _WATCH.pop(str(folder), None) if folder else None
    if rec and not rec["done"]:
        rec["watcher"].stop()
        return True
    return False


def watch_record(folder: Path | str | None) -> dict | None:
    with _WATCH_LOCK:
        return _WATCH.get(str(folder)) if folder else None


# ---------- Gradio ----------

def _steps_md(folder: Path | str | None, extra: str = "") -> str:
    if not folder:
        return "**1 Naskah** ⏳ · **2 Audio** ⏳ · **3 Timestamp** ⏳" + (f"\n\n{extra}" if extra else "")
    info = project_info(Path(folder))
    w = info["meta"].get("warning")
    s = (f"**1 Naskah** ✅ · **2 Audio** {'✅' if info['wav'] else '⏳'} · "
         f"**3 Timestamp** {'✅' if info['json'] else '⏳'}\n\nFolder: `{info['folder']}`")
    if w and not info["json"]:
        s += (f"\n\n⚠ **Periksa audio:** {w} Dengarkan dulu; bila benar klik **Buat timestamp**, "
              "bila salah klik **Buat audio** lagi.")
    elif w:
        s += f"\n\n⚠ Catatan audio: {w}"
    return s + (f"\n\n{extra}" if extra else "")


def _files(folder) -> list[str] | None:
    if not folder:
        return None
    info = project_info(Path(folder))
    fs = [str(p) for p in (info["wav"], info["json"], info["srt"]) if p]
    return fs or None


def build(cfg_ui: dict | None = None):


    cfg_ui = {**ui_config(), **(cfg_ui or {})}
    n_hist = int(cfg_ui["history"])
    preset_names = tts.list_presets()

    def view(folder, log: list[str], extra: str = ""):
        info = project_info(Path(folder)) if folder else None
        return (str(folder) if folder else None, _steps_md(folder, extra), "\n".join(log[-200:]),
                str(info["wav"]) if info and info["wav"] else None, _files(folder),
                list_history(n_hist))

    with gr.Blocks(title=APP_NAME) as demo:
        folder_s = gr.State(None)
        gr.Markdown(f"# {APP_NAME}\nNaskah → audio → timestamp JSON (format ElevenLabs).")

        with gr.Tab("Proyek"):
            with gr.Row():
                with gr.Column(scale=3):
                    gr.Markdown("### 1 · Naskah\n*Baru pertama kali? Buka tab **Panduan**.*")
                    with gr.Row():
                        title = gr.Textbox(label="Judul singkat (nama folder)", scale=3,
                                           placeholder="kosong = 6 kata pertama naskah")
                        preset = gr.Dropdown(preset_names, value=preset_names[0] if preset_names else None,
                                             label="Channel / preset suara", scale=2, filterable=False)
                    naskah = gr.Textbox(label="Naskah", lines=12,
                                        placeholder="Tempel naskah di sini …")
                    with gr.Row():
                        paste_btn = gr.Button("📋 Tempel dari clipboard")
                        new_btn = gr.Button("➕ Proyek baru")
                    gr.Markdown("### 2 · Audio")
                    with gr.Row():
                        tts_btn = gr.Button("🎙 Buat audio (Gemini)", variant="primary")
                        watch_btn = gr.Button("⏬ Tunggu dari AI Studio")
                        unwatch_btn = gr.Button("✖ Batal tunggu")
                    gr.Markdown(f"Mode AI Studio: buka [AI Studio]({AI_STUDIO_URL}), buat audio, lalu "
                                "unduh. File `Generated Audio*.wav` di folder Downloads diambil otomatis.")
                    gr.Markdown("### 3 · Timestamp")
                    with gr.Row():
                        align_btn = gr.Button("⏱ Buat timestamp (ulang)")
                        srt_btn = gr.Button("📝 Ekspor .srt")
                        open_btn = gr.Button("📂 Buka folder")
                with gr.Column(scale=2):
                    steps = gr.Markdown(_steps_md(None))
                    audio = gr.Audio(label="Preview audio", type="filepath", interactive=False)
                    files = gr.File(label="Hasil (unduh)", file_count="multiple", interactive=False)
                    log = gr.Textbox(label="Status", lines=8, max_lines=8, interactive=False,
                                     autoscroll=True)
            gr.Markdown("### Riwayat")
            hist = gr.Dataframe(list_history(n_hist), headers=["Proyek", "Status", "Durasi", "Sumber"],
                                interactive=False, wrap=True)

        outs = [folder_s, steps, log, audio, files, hist]

        # --- Pengaturan ---
        with gr.Tab("Pengaturan"):
            s = settings.load()
            tcfg, acfg, wcfg = s.get("tts", {}), s.get("align", {}), s.get("watch", {})
            gr.Markdown(f"### API key Gemini\nAmbil key gratis di [Google AI Studio]({KEY_URL}). Key disimpan "
                        "di Windows Credential Manager, tidak pernah di file/log.")
            kstat = gr.Markdown(key_status())
            key_in = gr.Textbox(label="Tempel API key", type="password")
            with gr.Row():
                key_save = gr.Button("Simpan key", variant="primary")
                key_test = gr.Button("Tes key")
                key_del = gr.Button("Hapus key")
            kmsg = gr.Markdown()
            gr.Markdown("### Umum")
            cur_tts = tcfg.get("model", TTS_MODELS[0])
            m_tts = gr.Dropdown(_choices(TTS_MODELS, cur_tts), value=cur_tts, filterable=False,
                                label="Model TTS",
                                info="gemini-3.8-*: arahan preset dari kolom 'Gaya bicara' (tidak ikut dibaca)")
            cur_al = acfg.get("model", "medium")
            m_al = gr.Dropdown(_choices(ALIGN_MODELS, cur_al), value=cur_al, filterable=False,
                               label="Model alignment (medium = akurat; small/base lebih cepat tapi kurang tepat)")
            dl_dir = gr.Textbox(value=wcfg.get("downloads_dir", ""), label="Folder Downloads",
                                placeholder=str(watcher.downloads_dir({"downloads_dir": ""})))
            out_dir = gr.Textbox(value=s.get("paths", {}).get("output_dir", "output"), label="Folder output")
            lan = gr.Checkbox(value=bool(cfg_ui["lan"]),
                              label="Bisa dibuka dari HP di WiFi yang sama (berlaku setelah restart)")
            set_save = gr.Button("Simpan pengaturan", variant="primary")
            set_msg = gr.Markdown()
            gr.Markdown("### Model alignment")
            mstat = gr.Markdown(model_status())
            m_dl = gr.Button("⬇ Unduh model sekarang")
            gr.Markdown("### Buka dari HP\n" + (
                "Aktif. Di HP (WiFi yang sama) buka: " + ", ".join(f"<{u}>" for u in lan_urls(cfg_ui["port"]))
                if cfg_ui.get("lan_active") else
                "Mati. Centang *Bisa dibuka dari HP* di atas, simpan, lalu buka ulang aplikasi. "
                "Saat pertama, izinkan akses di jendela Windows Firewall (jaringan Private)."))

        # --- Preset suara ---
        with gr.Tab("Preset suara"):
            is38 = tts.is_38(cur_tts)
            with gr.Row():
                p_pick = gr.Dropdown(preset_names, value=preset_names[0] if preset_names else None,
                                     label="Preset", filterable=False, scale=4)
                p_new_btn = gr.Button("➕ Preset baru", scale=1)
            p_new = gr.Textbox(label="Nama preset baru", visible=False,
                               placeholder="mis. Narator Santai — lalu isi kolom di bawah dan klik Simpan preset")
            p_voice = gr.Dropdown(list(tts.VOICES), label="Voice", filterable=False)
            p_style = gr.Textbox(label="Gaya bicara (Gemini 3.8)", lines=2, visible=is38,
                                 placeholder="mis. hangat, tenang, tempo sedang, artikulasi jelas",
                                 info="Arahan singkat cara bicara. Kosong = gabungan Audio profile, Scene, "
                                      "Director's notes. Jeda/ekspresi di naskah pakai tag <short pause>, <laugh>.")
            p_prof = gr.Textbox(label="Audio profile", lines=2)
            p_scene = gr.Textbox(label="Scene", lines=2)
            p_notes = gr.Textbox(label="Director's notes", lines=3)
            p_ctx = gr.Textbox(label="Sample context (opsional)", lines=2, visible=not is38)
            with gr.Row():
                p_save = gr.Button("Simpan preset", variant="primary")
                p_listen = gr.Button("🔈 Dengar contoh")
                p_confirm = gr.Button("Ya, buat contoh (pakai 1 kuota)", visible=False, variant="stop")
            p_msg = gr.Markdown()
            p_audio = gr.Audio(label="Contoh suara", type="filepath", interactive=False)
        p_fields = [p_voice, p_prof, p_scene, p_notes, p_ctx, p_style]

        with gr.Tab("Panduan"):
            gr.Markdown(panduan_md())

        with gr.Tab("Tentang"):
            gr.Markdown(f"## {APP_NAME}\nAlat lokal: naskah → WAV (Gemini TTS atau Google AI Studio) → "
                        "`.wav.json` timestamp per kata, format sama dengan ElevenLabs Speech-to-Text. "
                        "Berjalan di CPU; tiap pengguna memakai API key Google miliknya sendiri.\n\n"
                        f"Folder data: `{paths.ROOT}`  \nFolder output: `{project.output_dir()}`\n\n"
                        "---\n"
                        f"### Dibuat oleh {BRAND}\n"
                        f"© {dt.date.today().year} {BRAND}. Hak cipta dilindungi.  \n"
                        f"Situs: [synorv.com]({BRAND_URL})\n\n"
                        "**Lisensi:** perangkat lunak ini milik SYNORV dan dipakai sesuai izin dari SYNORV. "
                        "Dilarang menjual ulang atau mendistribusikan ulang tanpa izin tertulis.  \n"
                        "Komponen pihak ketiga (Gradio, stable-ts/Whisper, google-genai, pywebview, dll.) "
                        "tunduk pada lisensinya masing-masing. Layanan suara memakai Google Gemini dengan "
                        "API key milik pengguna sendiri.")

        # ===== handler Proyek =====
        paste_btn.click(None, inputs=naskah, outputs=naskah, js=(
            "async (cur) => { try { const t = await navigator.clipboard.readText(); return t || cur; }"
            " catch (e) { alert('Clipboard tidak bisa dibaca di sini. Tempel manual (Ctrl+V).'); return cur; } }"))

        def on_new(folder):
            stop_watch(folder)
            return (None, _steps_md(None), "", None, None, list_history(n_hist), "", "")

        new_btn.click(on_new, folder_s, outs + [title, naskah])

        def on_tts(folder, title_v, naskah_v, preset_v, progress=gr.Progress()):
            lg: list[str] = []
            try:
                stop_watch(folder)
                folder = save_naskah(folder, title_v, naskah_v)
                p = tts.load_preset(preset_v)
                lg.append(f"Membuat audio (preset {preset_v}, voice {p['voice']}) …")
                yield view(folder, lg)
                wav = project.audio_path(folder)
                for f in (Path(str(wav) + ".json"), folder / (wav.stem + ".srt")):
                    f.unlink(missing_ok=True)  # audio baru -> timestamp lama tidak berlaku
                info = tts.synthesize(naskah_v, p, wav)
                project.write_meta(folder, source="gemini", preset=preset_v,
                                   **{k: v for k, v in info.items() if k != "usage"})
                lg.append(f"Audio {info['duration_sec']} dtk ({info['tts_sec']} dtk proses) · "
                          f"{info['usage']}")
                if info["warning"]:
                    lg.append(f"PERIKSA AUDIO: {info['warning']} JSON belum dibuat.")
                    yield view(folder, lg)
                    return
                lg.append("Alignment berjalan … (pertama kali bisa lama: memuat model)")
                yield view(folder, lg)
                r = run_align(folder, progress=_gr_progress(progress))
                lg.append(f"JSON selesai ({r['align_sec']} dtk) · validator: "
                          f"{'OK' if not r['errors'] else r['errors']}")
            except (tts.TTSError, ValueError, OSError) as e:
                lg.append(f"GAGAL: {e}")
            yield view(folder, lg)

        tts_btn.click(on_tts, [folder_s, title, naskah, preset], outs)

        def on_watch(folder, title_v, naskah_v):
            try:
                folder = save_naskah(folder, title_v, naskah_v)
            except ValueError as e:
                return view(folder, [f"GAGAL: {e}"])
            rec = start_watch(folder)
            rec["log"].insert(0, f"Menunggu Generated Audio*.wav di {watcher.downloads_dir()} …")
            return view(folder, rec["log"])

        watch_btn.click(on_watch, [folder_s, title, naskah], outs)

        def on_unwatch(folder):
            return view(folder, ["Pemantauan dihentikan." if stop_watch(folder) else "Tidak sedang menunggu."])

        unwatch_btn.click(on_unwatch, folder_s, outs)

        def on_tick(folder):
            rec = watch_record(folder)
            if not rec or rec.get("shown"):
                return tuple(gr.skip() for _ in outs)
            if rec["done"]:
                rec["shown"] = True
            n = len(rec["log"])
            if n == rec.get("n_seen") and not rec["done"]:
                return tuple(gr.skip() for _ in outs)
            rec["n_seen"] = n
            return view(folder, rec["log"])

        gr.Timer(1.0).tick(on_tick, folder_s, outs, show_progress="hidden")

        def on_align(folder, progress=gr.Progress()):
            lg = ["Alignment berjalan …"]
            yield view(folder, lg)
            try:
                if not folder:
                    raise ValueError("Belum ada proyek.")
                r = run_align(Path(folder), progress=_gr_progress(progress))
                lg.append(f"JSON selesai ({r['align_sec']} dtk) · validator: "
                          f"{'OK' if not r['errors'] else r['errors']}")
            except (ValueError, OSError, RuntimeError) as e:
                lg.append(f"GAGAL: {e}")
            yield view(folder, lg)

        align_btn.click(on_align, folder_s, outs)

        def on_srt(folder):
            try:
                if not folder:
                    raise ValueError("Belum ada proyek.")
                return view(folder, [f"SRT ditulis: {export_srt(Path(folder)).name}"])
            except ValueError as e:
                return view(folder, [f"GAGAL: {e}"])

        srt_btn.click(on_srt, folder_s, outs)

        def on_open(folder):
            target = Path(folder) if folder else project.output_dir()
            target.mkdir(parents=True, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(target)  # noqa: S606 (membuka di PC tempat aplikasi berjalan)
            return f"Dibuka di komputer: {target}"

        open_btn.click(on_open, folder_s, log)

        def on_pick(evt: gr.SelectData):
            name = (evt.row_value or [None])[0]
            folder = project.output_dir() / name if name else None
            if not folder or not folder.is_dir():
                return tuple(gr.skip() for _ in outs) + (gr.skip(), gr.skip())
            nk = (folder / "naskah.txt").read_text(encoding="utf-8") if (folder / "naskah.txt").exists() else ""
            return view(folder, [f"Proyek dibuka: {folder.name}"]) + (folder.name.split("_", 1)[-1], nk)

        hist.select(on_pick, None, outs + [title, naskah])

        # ===== handler Pengaturan =====
        def on_key_save(k):
            try:
                tts.set_key(k)
                return "", "Key tersimpan.", key_status()
            except Exception as e:  # noqa: BLE001
                return "", f"GAGAL: {e}", key_status()

        key_save.click(on_key_save, key_in, [key_in, kmsg, kstat])

        def on_key_test(k):
            try:
                return tts.test_key(k.strip() or None), key_status()
            except tts.TTSError as e:
                return f"GAGAL: {e}", key_status()

        key_test.click(on_key_test, key_in, [kmsg, kstat])

        def on_key_del():
            tts.delete_key()
            return "Key dihapus.", key_status()

        key_del.click(on_key_del, None, [kmsg, kstat])

        def on_set_save(mt, ma, dl, od, lan_v):
            try:
                settings.set_values({"tts": {"model": mt.strip()}, "align": {"model": ma},
                                     "watch": {"downloads_dir": dl.strip()},
                                     "paths": {"output_dir": od.strip() or "output"},
                                     "ui": {"lan": bool(lan_v)}})
                return "Tersimpan. (Akses HP berlaku setelah aplikasi dibuka ulang.)", key_status()
            except Exception as e:  # noqa: BLE001
                return f"GAGAL: {e}", key_status()

        set_save.click(on_set_save, [m_tts, m_al, dl_dir, out_dir, lan], [set_msg, kstat])
        # kolom preset menyesuaikan model TTS (3.8: Gaya bicara; lainnya: Sample context)
        m_tts.change(lambda m: (gr.update(visible=tts.is_38(m)), gr.update(visible=not tts.is_38(m))),
                     m_tts, [p_style, p_ctx])
        set_save.click(model_status, None, mstat)

        def on_m_dl(progress=gr.Progress()):
            try:
                ensure_model(_gr_progress(progress))
            except RuntimeError as e:
                return f"GAGAL: {e}"
            return model_status()

        m_dl.click(on_m_dl, None, mstat)
        demo.load(model_status, None, mstat)  # status terkini tiap halaman dibuka

        # ===== handler Preset =====
        def on_p_pick(name):
            try:
                p = tts.load_preset(name)
            except tts.TTSError:
                return (gr.skip(),) * len(tts.PRESET_FIELDS) + (None,)
            cached = tts.cached_sample(name, p)
            return tuple(p[k] for k in tts.PRESET_FIELDS) + (str(cached) if cached else None,)

        p_pick.change(on_p_pick, p_pick, p_fields + [p_audio])

        def _preset_from(*vals) -> dict:
            return dict(zip(tts.PRESET_FIELDS, (str(v or "").strip() for v in vals)))

        p_new_btn.click(lambda: gr.update(visible=True, value=""), None, p_new)

        def on_p_save(name, new_name, *vals):
            p = _preset_from(*vals)
            name = (new_name or "").strip() or (name or "").strip()
            if not name or not p["voice"]:
                return "Isi nama preset dan voice.", gr.skip(), gr.skip(), gr.skip(), gr.skip()
            path = tts.save_preset(name, p)
            names = tts.list_presets()
            return (f"Tersimpan: `{path.name}`", gr.update(choices=names, value=path.stem),
                    gr.update(choices=names), gr.skip(), gr.update(visible=False, value=""))

        p_save.click(on_p_save, [p_pick, p_new] + p_fields, [p_msg, p_pick, preset, p_audio, p_new])

        def on_p_listen(name, *vals):
            p = _preset_from(*vals)
            if not p["voice"]:
                return "Pilih voice dulu.", None, gr.update(visible=False)
            cached = tts.cached_sample(name or "contoh", p)
            if cached:
                return "Contoh tersimpan (tanpa kuota).", str(cached), gr.update(visible=False)
            return (f"Belum ada contoh untuk setelan ini. Membuatnya memakai **1 permintaan** kuota TTS. "
                    f"{key_status()}", None, gr.update(visible=True))

        p_listen.click(on_p_listen, [p_pick] + p_fields, [p_msg, p_audio, p_confirm])

        def on_p_confirm(name, *vals):
            p = _preset_from(*vals)
            try:
                info = tts.make_sample(name or "contoh", p)
                return (f"Contoh dibuat ({info['duration_sec']} dtk) · {info['usage']}", str(info["wav"]), gr.update(visible=False))
            except tts.TTSError as e:
                return f"GAGAL: {e}", None, gr.update(visible=False)

        p_confirm.click(on_p_confirm, [p_pick] + p_fields, [p_msg, p_audio, p_confirm])

        demo.load(on_p_pick, p_pick, p_fields + [p_audio])
        demo.load(lambda: list_history(n_hist), None, hist)

    return demo


def serve(cfg: dict, port: int, lan: bool, inbrowser: bool = False, block: bool = True):
    """Jalankan server Gradio. block=False dipakai jendela aplikasi (app/desktop.py)."""
    cfg["lan_active"] = lan
    demo = build(cfg)
    print(f"{APP_NAME} — http://127.0.0.1:{port}")
    if lan:
        for u in lan_urls(port):
            print(f"  dari HP (WiFi sama): {u}")
    demo.queue().launch(
        server_name="0.0.0.0" if lan else "127.0.0.1", server_port=port, inbrowser=inbrowser,
        prevent_thread_lock=not block, quiet=not block,
        allowed_paths=[str(project.output_dir()), str(tts.PRESETS_DIR)], footer_links=[])
    return demo


def main(argv: list[str] | None = None) -> int:
    """Mode pengembangan di browser. Aplikasi untuk pengguna: python -m app.desktop."""
    paths.ensure_data_dir()
    cfg = ui_config()
    p = argparse.ArgumentParser(description=APP_NAME)
    p.add_argument("--lan", action="store_true", help="bisa dibuka dari perangkat lain di jaringan yang sama")
    p.add_argument("--port", type=int, default=int(cfg["port"]))
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args(argv)
    serve(cfg, a.port, a.lan or bool(cfg["lan"]), inbrowser=not a.no_browser)
    return 0


if __name__ == "__main__":
    sys.exit(main())
