# VO Pipeline

Aplikasi Windows untuk membuat voice-over dari naskah, lengkap dengan timestamp per kata.

Tempel naskah, klik satu tombol, dan Anda mendapat dua file: audio `.wav` dan `.wav.json` berisi waktu
mulai dan selesai setiap kata. Format JSON-nya sama dengan hasil Speech-to-Text ElevenLabs, jadi bisa
langsung dipakai untuk subtitle, animasi teks, atau alur edit video yang sudah memakai format itu.

Dibuat oleh [SYNORV](https://synorv.com).

**[Unduh versi terbaru](https://github.com/synorv/synorv-vo-pipeline/releases/latest)**

## Kenapa dibuat

Membuat voice-over untuk video pendek biasanya butuh beberapa aplikasi: satu untuk membuat suara, satu
lagi untuk mendapatkan timestamp, lalu file-filenya dirapikan manual. VO Pipeline menggabungkan semuanya
di satu jendela, berjalan di laptop sendiri, dan tidak butuh langganan.

## Yang bisa dilakukan

- Membuat suara dari naskah dengan Gemini TTS, memakai API key Google AI Studio milik Anda (ada kuota gratis harian).
- Atau tanpa API key: buat suara di Google AI Studio lewat browser, unduh, dan aplikasi otomatis mengambil
  filenya dari folder Downloads.
- Menghitung timestamp per kata di laptop sendiri (CPU, tanpa GPU), tanpa mengirim audio ke mana pun.
- Ekspor subtitle `.srt` per kalimat.
- Preset suara untuk beberapa gaya bicara, bisa didengar contohnya dulu.
- Bisa dibuka dari HP lewat WiFi yang sama.

## Kebutuhan

- Windows 10 atau 11, 64-bit
- RAM 8 GB atau lebih (disarankan)
- Ruang disk sekitar 4 GB, untuk aplikasi dan model
- Internet saat pertama kali (unduh model) dan saat membuat suara dengan Gemini

Tidak perlu memasang Python.

## Cara pasang

1. Unduh `VO-Pipeline-Setup-x.y.z.exe` dari halaman [Releases](https://github.com/synorv/synorv-vo-pipeline/releases/latest),
   lalu jalankan. Tidak perlu hak admin.
2. Kalau muncul *Windows protected your PC*, klik **More info**, lalu **Run anyway**. Peringatan ini muncul
   karena installer belum punya tanda tangan digital.
3. Buka **VO Pipeline** dari menu Start.
4. Di tab **Pengaturan**:
   - Tempel API key dari <https://aistudio.google.com/apikey>, klik **Simpan key**, lalu **Tes key**.
     Key disimpan di Windows Credential Manager, tidak pernah ditulis ke file.
   - Klik **Unduh model sekarang** (sekitar 1,5 GB, cukup sekali). Setelah itu pembuatan timestamp
     bisa berjalan offline.

## Cara pakai

1. Buka tab **Proyek**, isi judul, lalu tempel naskah.
2. Klik **Buat audio (Gemini)**. Suara dibuat, lalu timestamp langsung menyusul.
   Kalau tidak memakai API key, klik **Tunggu dari AI Studio**, buat suara di AI Studio, lalu unduh.
3. Hasilnya ada di `Documents\VO Pipeline\<tanggal>_<judul>\`:
   `naskah.txt`, `<judul>.wav`, `<judul>.wav.json`, dan `meta.json`.
   File `.srt` bisa dibuat lewat tombol **Ekspor .srt**.

Kalau muncul peringatan **Periksa audio**, artinya durasi suara tidak wajar dibanding panjang naskah.
Dengarkan dulu. Kalau ternyata benar, klik **Buat timestamp**. Kalau salah, buat audionya lagi.

Panduan lengkap tiap tombol ada di tab **Panduan** di dalam aplikasi.

## Membuka dari HP

1. Jalankan shortcut **VO Pipeline (bisa dibuka dari HP)**, atau centang *Bisa dibuka dari HP* di
   Pengaturan lalu buka ulang aplikasinya.
2. Saat Windows Firewall bertanya, izinkan untuk jaringan **Private**.
3. Buka alamat yang tertulis di tab Pengaturan (misalnya `http://192.168.1.10:7860`) dari browser HP.

Laptop harus tetap menyala dengan aplikasi terbuka. Jangan aktifkan fitur ini di WiFi umum, karena
tidak ada login.

## Letak data

| Apa | Di mana |
|---|---|
| Hasil proyek | `Documents\VO Pipeline\` (bisa diubah di Pengaturan) |
| Pengaturan, preset, model, kuota | `%LOCALAPPDATA%\VO Pipeline\` |
| API key | Windows Credential Manager (`vo-pipeline`) |
| Program | `%LOCALAPPDATA%\Programs\VO Pipeline\` |

Uninstall tidak menghapus hasil proyek, pengaturan, model, maupun API key.

## Kalau ada masalah

- **Unduh model gagal**: cek koneksi internet, lalu klik *Unduh model sekarang* lagi. Unduhan dilanjutkan
  dari bagian yang sudah ada.
- **Aplikasi tidak terbuka atau tertutup sendiri**: lihat isi `%LOCALAPPDATA%\VO Pipeline\log.txt`.
- **Kuota Gemini habis**: pakai cara AI Studio manual, atau tunggu kuota direset (tengah malam waktu Pacific).

Masih bermasalah? Buka [Issues](https://github.com/synorv/synorv-vo-pipeline/issues) atau kirim email ke
hello@synorv.com.

## Menjalankan dari kode sumber

Butuh Python 3.11.

```
py -3.11 -m venv .venv
.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\pip install -r requirements.txt
run.bat
```

Tes: `.venv\Scripts\python -m pytest -q -m "not slow"`

Membuat installer: pasang `requirements-build.txt` dan [Inno Setup](https://jrsoftware.org/isdl.php),
lalu jalankan `build.bat`. Hasilnya ada di folder `dist\`.

## Pustaka yang dipakai

stable-ts dan Whisper (MIT), faster-whisper (MIT), Gradio (Apache-2.0), PyTorch (BSD), google-genai (Apache-2.0).

## Lisensi

MIT. Lihat [LICENSE](LICENSE).
