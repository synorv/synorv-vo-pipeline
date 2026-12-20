## Panduan VO Pipeline

VO Pipeline mengubah **naskah** menjadi **audio voice-over (.wav)** dan **timestamp per kata (.wav.json)**,
dengan format yang sama seperti JSON Speech-to-Text ElevenLabs. Hasilnya bisa langsung dipakai untuk subtitle
atau animasi teks.

---

### Persiapan (sekali saja)

1. Buka tab **Pengaturan**.
2. Ambil API key gratis di Google AI Studio (tautan ada di halaman itu), tempel, lalu klik **Simpan key** → **Tes key**.
   *Tanpa key, aplikasi tetap bisa dipakai lewat cara B (AI Studio manual).*
3. Klik **⬇ Unduh model sekarang** (±1,5 GB, sekali saja). Model ini yang menghitung waktu tiap kata.
   Kalau dilewati, model diunduh otomatis saat timestamp pertama dibuat.

---

### Alur kerja

**Cara A — Otomatis dengan Gemini** (butuh API key, memakai kuota)

1. Tab **Proyek** → isi **Judul singkat** (boleh kosong) dan pilih **Channel / preset suara**.
2. Tempel naskah di kotak **Naskah**.
3. Klik **🎙 Buat audio (Gemini)**. Aplikasi membuat suara, lalu langsung membuat timestamp.
4. Tunggu sampai penanda di kanan atas menjadi ✅ · ✅ · ✅. Dengarkan di **Preview audio**.
5. Ambil hasil dari **Hasil (unduh)** atau klik **📂 Buka folder**.

**Cara B — Manual dari Google AI Studio** (tanpa API key)

1. Isi judul dan tempel naskah seperti cara A.
2. Klik **⏬ Tunggu dari AI Studio**. Aplikasi mulai memantau folder Downloads.
3. Buka Google AI Studio (tautan di bawah tombol), buat suara dari naskah yang sama, lalu klik unduh.
4. File `Generated Audio….wav` yang baru diunduh otomatis dipindah ke folder proyek, lalu timestamp dibuat.
   *File yang sudah ada di Downloads sebelum menekan tombol tidak diambil.*

**Kalau muncul "⚠ Periksa audio"**: durasi audio tidak wajar dibanding panjang naskah (mungkin terpotong,
atau arahan preset ikut terbaca). Dengarkan dulu. Kalau benar, klik **⏱ Buat timestamp (ulang)**.
Kalau salah, klik **🎙 Buat audio** lagi.

---

### Fungsi tombol — tab Proyek

| Tombol / bagian | Fungsi |
|---|---|
| Judul singkat | Nama folder proyek. Kosong = diambil dari 6 kata pertama naskah. |
| Channel / preset suara | Gaya suara yang dipakai Gemini (diatur di tab **Preset suara**). |
| Naskah | Teks yang dibacakan. Tag seperti `[whispers]` dikirim ke Gemini tapi tidak masuk timestamp. |
| 📋 Tempel dari clipboard | Menempel teks yang sedang disalin (atau tekan Ctrl+V di kotak naskah). |
| ➕ Proyek baru | Mengosongkan form untuk proyek berikutnya. Proyek lama tetap tersimpan. |
| 🎙 Buat audio (Gemini) | Membuat suara dari naskah, lalu timestamp. Memakai 1 kuota. Kalau diulang, audio dan timestamp lama diganti. |
| ⏬ Tunggu dari AI Studio | Memantau folder Downloads dan mengambil audio dari AI Studio secara otomatis. |
| ✖ Batal tunggu | Menghentikan pemantauan Downloads. |
| ⏱ Buat timestamp (ulang) | Membuat ulang `.wav.json` dari audio yang sudah ada. Tidak memakai kuota. |
| 📝 Ekspor .srt | Membuat file subtitle `.srt` per kalimat (untuk editor video biasa). |
| 📂 Buka folder | Membuka folder proyek di File Explorer. |
| ✅ / ⏳ di kanan atas | Status tiga langkah: Naskah · Audio · Timestamp. |
| Preview audio | Memutar audio proyek. |
| Hasil (unduh) | File hasil proyek. Klik untuk menyimpan salinannya. |
| Status | Catatan proses dan pesan error. |
| Riwayat | Proyek terakhir. **Klik baris** untuk membuka proyek itu lagi. |

### Fungsi tombol — tab Pengaturan

| Tombol / bagian | Fungsi |
|---|---|
| Tempel API key + Simpan key | Menyimpan key Gemini di Windows Credential Manager (bukan di file). |
| Tes key | Mengecek key tanpa memakai kuota. |
| Hapus key | Menghapus key dari laptop ini. |
| Pemakaian dari aplikasi ini | Jumlah permintaan suara dari aplikasi ini pada hari itu (bukan angka resmi Google). |
| Model TTS | Model suara Gemini (dipilih dari daftar, tidak bisa diketik). **gemini-3.1-flash-tts-preview** = bawaan. **gemini-3.8-flash-tts / 3.8-flash-lite-tts** = model baru; arahan gaya diambil dari kolom *Gaya bicara* di preset. |
| Model alignment | Model penghitung waktu kata. **medium** paling akurat. small/base lebih cepat tapi kurang tepat. |
| Folder Downloads | Folder yang dipantau saat cara B. Kosong = Downloads Windows. |
| Folder output | Tempat semua proyek disimpan. |
| Bisa dibuka dari HP | Membuka aplikasi dari browser HP di WiFi yang sama. Berlaku setelah aplikasi dibuka ulang. |
| Simpan pengaturan | Menyimpan semua isian di bagian Umum. |
| ⬇ Unduh model sekarang | Mengunduh model alignment di depan, dengan progress bar. |

### Fungsi tombol — tab Preset suara

| Tombol / bagian | Fungsi |
|---|---|
| Preset | Pilih preset untuk diubah (dipilih dari daftar, tidak bisa diketik). |
| ➕ Preset baru | Memunculkan kolom *Nama preset baru*. Isi nama + kolom lain, lalu **Simpan preset**. |
| Voice | Suara bawaan Gemini (mis. Kore, Puck). |
| Audio profile | Siapa yang berbicara (karakter, usia, warna suara). |
| Scene | Suasana rekaman. |
| Director's notes | Arahan cara bicara: tempo, intonasi, jeda, emosi. |
| Sample context | Opsional: contoh kalimat/konteks tambahan (model 3.1/2.5). |
| Gaya bicara (Gemini 3.8) | Muncul bila Model TTS = gemini-3.8-*. Arahan singkat cara bicara. Kosong = gabungan Audio profile, Scene, Director's notes. Jeda/ekspresi di naskah 3.8 memakai tag `<short pause>`, `<laugh>`, `<sigh>` (bukan `[...]`). |
| Simpan preset | Menyimpan perubahan preset. |
| 🔈 Dengar contoh | Memutar contoh suara preset. Kalau belum ada, minta konfirmasi dulu karena memakai 1 kuota. |

*Arahan preset hanya mengatur gaya bicara dan tidak ikut dibacakan.*

---

### File hasil (di folder proyek)

| File | Isi |
|---|---|
| `<judul>.wav` | Audio voice-over. |
| `<judul>.wav.json` | Timestamp per kata, format ElevenLabs Speech-to-Text. |
| `<judul>.srt` | Subtitle per kalimat (kalau diekspor). |
| `naskah.txt` | Naskah asli. |
| `meta.json` | Catatan proses: sumber audio, model, durasi. |

### Kuota habis?

Aplikasi menampilkan pesan dari Google, misalnya "coba lagi dalam 38 detik" (batas per menit) atau
"bisa dipakai lagi mulai pukul 15:00" (batas harian). Sementara menunggu, pakai **cara B (AI Studio)**.
