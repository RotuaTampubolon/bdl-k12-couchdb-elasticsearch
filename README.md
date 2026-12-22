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

## Benchmark (satu database pada satu waktu)
CouchDB:

    docker compose --profile couchdb up -d
    .\.venv\Scripts\python scripts/benchmark.py --db couchdb --data data/agnews_127600.jsonl --reps 5
    docker compose --profile couchdb down

Elasticsearch:

    docker compose --profile elasticsearch up -d
    .\.venv\Scripts\python scripts/benchmark.py --db es --data data/agnews_127600.jsonl --reps 5
    docker compose --profile elasticsearch down

Tunggu database siap sebelum menjalankan skrip. Perhatian: skrip menghapus lalu membuat ulang database/index bernama `bench`.

## Tabel dan grafik

    .\.venv\Scripts\python scripts/summarize.py --day 20261221

Hasil tersimpan di `results/summary_20261221/` dan `figures_20261221/`.

## Protokol v2 (dipakai untuk laporan)
Jalankan dengan Docker aktif, laptop tercolok listrik, dan aplikasi berat ditutup:

    .\.venv\Scripts\python scripts/run_all.py --data data/agnews_127600.jsonl --reps 5

Kedua database diselang-seling, semua operasi baca selesai sebelum update, dan spesifikasi mesin dicatat.
Hasil: `results/v2/`, `results/summary_v2/`, `figures_v2/`.

Pencarian vektor (Elasticsearch saja):

    docker compose --profile elasticsearch up -d
    .\.venv\Scripts\python scripts/vector_es.py --data data/agnews_127600.jsonl

## Catatan hasil
- Protokol v1 (18 dan 21 Desember) disimpan sebagai riwayat; urutan fasenya membuat indeks CouchDB diperbarui di tengah pengukuran.
- Run v1 21 Desember 2026 (CouchDB 3 ulangan, Elasticsearch 5 ulangan).
- Run 18 Desember tetap disimpan; ada jeda ekstrem pada update Elasticsearch.
