# Upload Video ke YouTube Otomatis Pakai Agent AI

Upload video ke YouTube tanpa buka YouTube Studio. Taruh video di satu folder, agent yang urus sisanya: generate judul, deskripsi, dan tag pakai LLM, lalu upload via YouTube Data API v3. Cocok buat channel yang upload rutin, misal clip harian, Shorts, atau arsip konten.

> Repo ini berisi **kode yang beneran jalan**, bukan pseudocode. Dua file utama: `upload.py` (upload satu video) dan `agent.py` (awasi folder, upload otomatis tiap ada video baru).

## Cara kerja

```
video.mp4  -->  [agent.py: awasi folder]
                    |
                    +-- generate metadata (LLM, opsional)
                    |     judul + deskripsi + tag
                    |
                    +-- upload.py (YouTube Data API v3, resumable upload)
                    |
                    +-- video pindah ke done/ + log JSON
```

- **Upload manual satu video:** `upload.py` saja.
- **Otomatis penuh:** `agent.py` jalan terus (atau via cron), tiap ada file video baru di folder `videos/` langsung diupload.
- **AI-nya di mana:** metadata (judul, deskripsi, tag) dibuat LLM lewat API yang OpenAI-compatible (OpenAI, Mistral, Gemini, atau model lokal). Tanpa API key pun agent tetap jalan, judul diambil dari nama file.

## Prasyarat

- Python 3.10+
- Akun Google + channel YouTube (channel harus sudah terverifikasi untuk upload video di atas 15 menit)
- Akun Google Cloud (gratis, pakai akun Google yang sama)

## Setup (sekali saja, ~10 menit)

### 1. Aktifkan YouTube Data API v3

1. Buka [Google Cloud Console](https://console.cloud.google.com/).
2. Buat project baru (misal namanya `yt-uploader`).
3. Menu **APIs & Services > Library**, cari **YouTube Data API v3**, klik **Enable**.

### 2. Buat kredensial OAuth

1. Menu **APIs & Services > Credentials > Create Credentials > OAuth client ID**.
2. Kalau diminta, isi dulu **OAuth consent screen**: tipe **External**, isi nama aplikasi dan email. Di bagian **Test users**, tambahkan email Google kamu sendiri.
3. Application type: **Desktop app**, beri nama misal `yt-uploader-desktop`, klik **Create**.
4. Download JSON-nya, simpan sebagai `client_secret.json` di folder repo ini.

> **Catatan soal consent screen:** selama aplikasi masih mode Testing, hanya email yang terdaftar di Test users yang bisa login. Itu cukup untuk pemakaian sendiri. Kalau mau dipakai orang lain, aplikasi harus lewat verifikasi Google.

### 3. Install

```bash
git clone https://github.com/Lawliet90/youtube-auto-upload-ai-agent.git
cd youtube-auto-upload-ai-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # opsional, untuk setting LLM
```

### 4. Login pertama kali

```bash
python3 upload.py --help
```

Jalankan satu upload percobaan (lihat bawah). Browser akan terbuka untuk login Google dan minta izin upload ke YouTube. Setelah itu token tersimpan di `token.json` dan login berikutnya otomatis (refresh sendiri). Token ini yang dipakai agent saat jalan di background.

> **Jangan pernah commit `client_secret.json` dan `token.json`.** Keduanya sudah ada di `.gitignore`.

## Cara pakai

### Upload satu video

```bash
python3 upload.py video.mp4 \
  --title "Judul Video" \
  --description "Deskripsi video" \
  --tags gaming,shorts,clip \
  --privacy private
```

Outputnya URL video, contoh: `https://www.youtube.com/watch?v=xxxxxxxxxxx`.

Opsi penting:

| Opsi | Fungsi |
| --- | --- |
| `--privacy public/unlisted/private` | Visibilitas. Default `private`, jadi aman dicek dulu sebelum publish |
| `--publish-at 2026-12-10T10:00:00Z` | Jadwalkan publish (format ISO 8601 UTC) |
| `--thumbnail gambar.jpg` | Pasang thumbnail custom |
| `--playlist PLxxxx` | Masukkan ke playlist (pakai ID playlist) |
| `--category 20` | ID kategori (20 Gaming, 22 People & Blogs, 24 Entertainment, 28 Science & Technology) |
| `--json` | Output hasil sebagai JSON (buat dipanggil script lain) |

### Agent otomatis (awasi folder)

```bash
# Sekali jalan: upload semua video yang ada di ./videos lalu keluar
python3 agent.py --watch-dir ./videos --once

# Jalan terus: cek folder tiap 5 menit
python3 agent.py --watch-dir ./videos --interval 300
```

Tiap file yang sukses diupload pindah ke `videos/done/`, yang gagal ke `videos/failed/`. Semua kejadian tercatat di `upload_log.jsonl`, status di `agent_state.json` (jadi file yang sama tidak diupload dua kali).

### Jalan di background (server/VPS)

**systemd** (Linux) — buat file `/etc/systemd/system/yt-agent.service`:

```ini
[Unit]
Description=YouTube auto-upload agent
After=network-online.target

[Service]
WorkingDirectory=/home/user/youtube-auto-upload-ai-agent
ExecStart=/home/user/youtube-auto-upload-ai-agent/.venv/bin/python agent.py --watch-dir ./videos --interval 300
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now yt-agent
sudo systemctl status yt-agent
```

**cron** (alternatif, cek tiap jam):

```bash
0 * * * * cd /home/user/youtube-auto-upload-ai-agent && .venv/bin/python agent.py --watch-dir ./videos --once >> agent_cron.log 2>&1
```

## Bagian AI: metadata otomatis pakai LLM

Tanpa API key, judul diambil dari nama file (`my-video_final.mp4` jadi `My Video Final`). Dengan API key, LLM yang buatkan:

```bash
export LLM_API_KEY="sk-..."
export LLM_BASE_URL="https://api.openai.com/v1"   # atau endpoint Mistral/Gemini/lokal
export LLM_MODEL="gpt-4o-mini"
python3 agent.py --watch-dir ./videos --once
```

Fungsi `generate_metadata_llm()` di `agent.py` mengirim nama file ke LLM dan minta balik JSON `{title, description, tags}`. Prompt-nya ketat: judul maks 100 karakter, tanpa clickbait bohong. Kalau LLM gagal atau tidak ada key, otomatis fallback ke nama file, upload tetap jalan.

### Dipakai bareng AI agent (Muse, dsb)

Alur ini memang dirancang untuk dijalankan agent AI, bukan cuma cron. Contoh cara agent menjalankannya:

1. **Render/edit video** sampai jadi file `.mp4` di folder `videos/`.
2. **Jalankan agent** sekali: `python3 agent.py --watch-dir ./videos --once --privacy private`.
3. **Cek hasilnya** di `upload_log.jsonl`, ambil URL videonya.
4. **Review dulu** sebelum publish: video naik sebagai `private`, agent (atau kamu) bisa ganti ke `public` dari YouTube Studio setelah thumbnail dan judul dicek.

Prompt yang bisa dipakai ke agent AI kamu:

> "Cek folder videos/, upload semua video baru ke YouTube sebagai private pakai agent.py, lalu laporkan judul dan URL tiap video. Jangan ubah privacy ke public sebelum aku bilang."

## Shorts

Video vertikal (9:16) di bawah 60 detik otomatis diklasifikasikan YouTube sebagai Shorts, tidak perlu setting khusus. Tips: beri tag yang relevan dan judul pendek. Upload Shorts pakai perintah yang sama, cukup pastikan filenya vertikal.

## Kuota dan limit (penting)

- **Kuota API default: 10.000 unit/hari.** Satu upload video = **1.600 unit**, jadi sekitar **6 video per hari** di kuota default. Butuh lebih? Minta kenaikan kuota di Google Cloud Console (gratis, tapi perlu review).
- Upload dibatasi **256 GB** per file dan durasi sesuai status verifikasi channel (15 menit kalau channel belum terverifikasi).
- Upload di sini memakai **resumable upload** dengan retry otomatis (maks 10x, backoff eksponensial) kalau koneksi putus di tengah jalan.
- Cek sisa kuota di **APIs & Services > YouTube Data API v3 > Quotas**.

## Troubleshooting

| Gejala | Penyebab umum | Solusi |
| --- | --- | --- |
| `403: quotaExceeded` | Kuota harian habis | Tunggu reset jam 00:00 PT, atau minta kenaikan kuota |
| `403: accessNotConfigured` | API belum di-enable | Enable YouTube Data API v3 di project yang sama |
| Browser login muncul "Google hasn't verified this app" | Aplikasi masih mode Testing | Klik Advanced > Go to (nama aplikasi), ini normal untuk pemakaian sendiri |
| `invalid_grant` / token error | `token.json` kadaluarsa/rusak | Hapus `token.json`, login ulang |
| Upload mentok di 0% lalu retry terus | Koneksi putus / file corrupt | Cek file bisa diputar, coba lagi; retry otomatis sampai 10x |
| Video naik tapi `private` terus | Memang default | Ubah ke public dari YouTube Studio, atau pakai `--privacy public` |

## Keamanan

- `client_secret.json` dan `token.json` = kunci ke channel YouTube kamu. Jangan commit, jangan kirim ke orang lain, jangan taruh di repo publik.
- Token OAuth hanya punya scope `youtube.upload`, tidak bisa baca/hapus data lain di akun Google.
- Kalau token bocor, cabut aksesnya di [Google Account > Third-party access](https://myaccount.google.com/permissions), lalu hapus `token.json` dan login ulang.

## Struktur repo

```
.
├── README.md          # guide ini
├── upload.py          # upload satu video (YouTube Data API v3)
├── agent.py           # agent: awasi folder + metadata LLM + upload otomatis
├── requirements.txt   # dependensi Python
├── .env.example       # contoh konfigurasi (salin ke .env)
├── .gitignore         # lindungi kredensial + video
└── LICENSE            # MIT
```

## Lisensi

MIT. Bebas dipakai, diubah, dan dibagikan.
