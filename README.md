# Vision — Dashboard Computer Vision CCTV Perpustakaan dan Arsip UGM

Aplikasi lokal untuk memantau kamera CCTV dengan computer vision: deteksi orang/objek, tracking, penghitungan okupansi per zona (ROI), penghitungan lintasan garis virtual, serta dashboard web untuk monitoring live dan analitik.

> Status: prototype magang (Biro Transformasi Digital UGM). Dijalankan secara lokal, belum production-ready.

## Fitur

- **Multi-kamera** — sumber RTSP atau HTTP snapshot, dikelola lewat halaman *Cameras*.
- **Deteksi objek** — YOLO / RT-DETR (Ultralytics), dengan pilihan model, device (CPU/GPU), confidence, IoU, dan ukuran input per kamera.
- **Tracking & counting** — ID tracking, okupansi per zona ROI, dan penghitungan crossing garis virtual.
- **Pra-pemrosesan opsional** — CLAHE, motion gate, filter bounding box, dan smoothing.
- **Dashboard web** — login, overview, live view, video wall, analitik, pengaturan kamera, dan pengaturan sistem.
- **Penyimpanan event** — SQLite (`data/cctv_vision.db`) dengan retensi data yang bisa diatur.
- **REST API** — `/api/v1/...` untuk kamera, snapshot, stream, pengaturan, analitik, dan kontrol runtime.

## Struktur Proyek

```text
cctv-vision/
├── app/
│   ├── main.py              # Entry point server (Starlette + Uvicorn)
│   ├── api/routes.py        # Endpoint REST /api/v1
│   ├── storage/             # Config store (JSON) & database event (SQLite)
│   └── vision/              # Ingestion, preprocess, detector, tracker, worker
├── config/
│   ├── cameras.example.json # Contoh daftar kamera (alamat server disensor)
│   ├── cameras.json         # Daftar kamera asli (tidak di-commit)
│   └── settings.json        # Pengaturan global (model, device, threshold, retensi)
├── web/                     # Frontend dashboard (HTML/CSS/JS)
├── tests/test_core.py       # Unit test
├── anti-slop/               # Catatan audit kualitas kode
├── requirements.txt
└── .env.example
```

## Cara Menjalankan

1. Buat virtual environment dan pasang dependensi:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Salin `.env.example` menjadi `.env`, lalu isi kredensial kamera jika diperlukan:

   ```env
   CCTV_USERNAME=
   CCTV_PASSWORD=
   APP_HOST=127.0.0.1
   APP_PORT=8080
   ```

3. Salin `config/cameras.example.json` menjadi `config/cameras.json`, lalu ganti `*****` pada setiap `url` dengan alamat server CCTV yang sebenarnya. File `cameras.json` tidak ikut di-commit.

4. Jalankan server:

   ```bash
   python -m app.main
   ```

   Tambahkan `--no-autostart` jika kamera tidak ingin langsung berjalan saat server dinyalakan.

5. Buka dashboard di `http://127.0.0.1:8080/login.html`. Cek kesehatan API di `http://127.0.0.1:8080/api/v1/health`.

> Bobot model (`yolo11n.pt`, `rtdetr-l.pt`, dll.) tidak disertakan di repository. Ultralytics akan mengunduhnya otomatis saat pertama kali dipakai, atau letakkan file model di folder `models/`.

## Endpoint API Utama

| Method | Endpoint | Fungsi |
|---|---|---|
| GET | `/api/v1/health` | Status server |
| GET | `/api/v1/overview` | Ringkasan seluruh kamera |
| GET/POST | `/api/v1/cameras` | Daftar / tambah-ubah kamera |
| DELETE | `/api/v1/cameras/{id}` | Hapus kamera |
| POST | `/api/v1/cameras/{id}/start` · `/stop` · `/test` | Kontrol worker kamera |
| GET | `/api/v1/cameras/{id}/snapshot` · `/raw-snapshot` · `/stream` | Snapshot beranotasi, snapshot mentah, stream MJPEG |
| GET/PUT | `/api/v1/settings` | Pengaturan global |
| GET | `/api/v1/analytics` | Data analitik event |
| POST | `/api/v1/runtime/start-all` · `/stop-all` | Jalankan / hentikan semua kamera |

## Pengujian

```bash
pytest
```

## Teknologi

Python · Ultralytics (YOLO, RT-DETR) · OpenCV · Starlette · Uvicorn · SQLite · HTML/CSS/JavaScript
