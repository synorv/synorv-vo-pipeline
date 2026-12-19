# SYNORV VO Pipeline

Aplikasi desktop lokal (Windows, CPU saja) untuk mengubah **naskah** menjadi **`audio.wav` + `audio.wav.json`**.
JSON-nya berisi timestamp per kata dengan format yang sama persis dengan Speech-to-Text ElevenLabs, jadi bisa
langsung dipakai di alur kerja yang sudah ada.

Audio bisa dibuat dengan dua cara:
- **Otomatis (Gemini TTS)**: memakai API key Google AI Studio milik Anda sendiri (gratis, ada batas harian).
- **Manual (Google AI Studio)**: buat suara di browser, klik unduh; aplikasi mengambil file dari folder
  Downloads dan membuat JSON-nya. Mode ini tidak butuh API key.

## Pasang (pengguna)

1. Jalankan `SYNORV-VO-Pipeline-Setup-x.y.z.exe`. Tidak butuh hak admin dan **tidak butuh Python**.
   Jika muncul *Windows protected your PC*, klik **More info → Run anyway** (installer belum ditandatangani).
2. Buka **SYNORV VO Pipeline** dari menu Start atau desktop. Muncul jendela hitam (server lokal) dan
   browser terbuka otomatis di `http://127.0.0.1:7860`. **Tutup jendela hitam untuk keluar.**
3. Tab **Pengaturan**:
   - Tempel API key dari <https://aistudio.google.com/apikey>, klik **Simpan key** lalu **Tes key**.
     Key disimpan di Windows Credential Manager, tidak pernah ditulis ke file.
   - **Unduh model sekarang** (sekali saja, ±1,5 GB untuk model `medium`, ada progress bar). Jika dilewati,
     model diunduh otomatis saat timestamp pertama dibuat. Setelah itu aplikasi bisa dipakai offline
     (kecuali pembuatan audio Gemini).

Kebutuhan: Windows 10/11 64-bit, RAM ≥ 8 GB disarankan, ruang disk ±4 GB (aplikasi + model).

## Pakai

1. Tab **Proyek**: isi judul, tempel naskah.
2. Klik **🎙 Buat audio (Gemini)** — audio lalu timestamp dibuat otomatis.
   Atau **⏬ Tunggu dari AI Studio**, buat suara di AI Studio, unduh; JSON muncul otomatis.
3. Hasil ada di `Documents\SYNORV VO Pipeline\<tanggal>_<judul>\`: `naskah.txt`, `<judul>.wav`,
   `<judul>.wav.json`, `meta.json` (opsional `.srt` lewat **📝 Ekspor .srt**).
4. Tab **Preset suara**: atur voice/arahan dan **🔈 Dengar contoh** (memakai 1 kuota, ada konfirmasi).

Jika muncul **⚠ Periksa audio** (durasi tidak wajar), dengarkan dulu; bila benar klik
**⏱ Buat timestamp**, bila salah buat audio lagi.

## Buka dari HP (WiFi yang sama)

1. Jalankan shortcut **SYNORV VO Pipeline (bisa dibuka dari HP)**, atau centang *Bisa dibuka dari HP*
   di Pengaturan lalu buka ulang aplikasi.
2. Saat pertama, Windows Firewall bertanya: izinkan untuk jaringan **Private**. Pastikan profil WiFi rumah
   di Windows diset *Private*, bukan *Public*.
3. Alamat untuk HP tertulis di jendela hitam dan di tab Pengaturan, mis. `http://192.168.1.10:7860`.
   Laptop harus tetap menyala dan aplikasi terbuka. Jangan aktifkan di WiFi umum: tidak ada login.

## Letak data

| Apa | Di mana |
|---|---|
| Hasil proyek | `Documents\SYNORV VO Pipeline\` (bisa diubah di Pengaturan) |
| Pengaturan, preset, model, kuota | `%LOCALAPPDATA%\SYNORV VO Pipeline\` |
| API key | Windows Credential Manager (`synorv-vo-pipeline`) |
| Program | `%LOCALAPPDATA%\Programs\SYNORV VO Pipeline\` |

Uninstall tidak menghapus hasil, pengaturan, model, maupun key.

## Masalah umum

- **Unduh model gagal**: periksa internet lalu klik *Unduh model sekarang* lagi (dilanjutkan dari yang ada).
- **Browser tidak terbuka**: buka manual `http://127.0.0.1:7860`.
- **Port terpakai**: jalankan dengan `--port 7861` (tambahkan di Target shortcut).
- **Kuota habis**: pakai mode AI Studio, atau tunggu reset (tengah malam waktu Pacific).

## Pengembang

```
py -3.11 -m venv .venv
.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -q          # -m "not slow" untuk melewati uji model Whisper
run.bat                                    # UI (pertama kali otomatis membuat .venv)
.venv\Scripts\python -m app.models         # unduh model alignment di depan
```

**Membuat installer**: `.venv\Scripts\pip install -r requirements-build.txt`, pasang
[Inno Setup 6](https://jrsoftware.org/isdl.php), lalu `build.bat` →
`dist\SYNORV-VO-Pipeline-Setup-1.0.0.exe`. Tanpa Inno Setup, folder `dist\SYNORV VO Pipeline\` tetap
bisa di-zip dan dijalankan langsung. Spesifikasi: `docs/SPEC.md`, status: `docs/PROGRESS.md`.

Lisensi pihak ketiga: stable-ts & Whisper (MIT), faster-whisper (MIT), Gradio (Apache-2.0),
PyTorch (BSD), google-genai (Apache-2.0).
