# Benchmark Apache CouchDB vs Elasticsearch (BDL Kelompok 12)

## Kebutuhan
Docker Desktop, Python 3, dan koneksi internet (untuk mengunduh dataset dan model).

## Persiapan (PowerShell, di folder repo)
1. Buat file `.env` berisi `COUCHDB_USER=...` dan `COUCHDB_PASSWORD=...`
2. `python -m venv .venv`
3. `.\.venv\Scripts\python -m pip install -r requirements.txt`

## Dataset
AG News (`fancyzhx/ag_news`, 127.600 record) dengan embedding `all-MiniLM-L6-v2` (384 dimensi). `created_at` adalah data sintetis.

    .\.venv\Scripts\python scripts/prepare_dataset.py

Cocokkan hasil `Get-FileHash data\agnews_127600.jsonl` dengan file `.sha256` di `data/`.

## Menjalankan benchmark (protokol v2, dipakai untuk laporan)
Docker aktif, laptop tercolok listrik, aplikasi berat ditutup. Skrip menghapus lalu membuat ulang database/index `bench`.

    .\.venv\Scripts\python scripts/run_all.py --data data/agnews_127600.jsonl --reps 5

Kedua database diselang-seling, semua operasi baca selesai sebelum update, dan spesifikasi mesin dicatat.

Pencarian vektor (Elasticsearch saja):

    docker compose --profile elasticsearch up -d
    .\.venv\Scripts\python scripts/vector_es.py --data data/agnews_127600.jsonl
    docker compose --profile elasticsearch down

## Tabel dan grafik

    .\.venv\Scripts\python scripts/summarize.py --raw results/v2

`summarize.py` menulis tabel ke `results/summary_v2/` dan memanggil `plots.py` untuk grafik di `figures_v2/id` (laporan) dan `figures_v2/en` (paper).

## Isi repo
| Lokasi | Isi |
|---|---|
| `results/v2/` | Latensi mentah, memori, load, dan uji vektor (hasil utama) |
| `results/summary_v2/`, `figures_v2/` | Tabel dan grafik hasil utama |
| `docs/chatbot_architecture.png` | Rancangan usulan studi kasus chatbot; belum diimplementasikan atau diuji |
| `results/raw/`, `results/pilot/`, `results/summary*/` lainnya, `figures*/` lainnya | Riwayat protokol v1 |

## Catatan hasil
- Hasil utama: 23 Desember 2026, 5 ulangan per database.
- Uji vektor: pakai folder `vector_es_*` terbaru. Folder pertama punya pemanasan yang kurang dan urutan tetap.
- Perbaikan pencatat memori di `benchmark.py` belum diterapkan agar skrip sama dengan yang menghasilkan data.
- Protokol v1 (18 dan 21 Desember) disimpan sebagai riwayat. Indeks CouchDB diperbarui di tengah pengukuran, dan run 18 Desember punya jeda ekstrem pada update Elasticsearch.
