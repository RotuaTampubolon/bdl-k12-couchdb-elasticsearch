# Audit Kelompok 12 (23 Des 2026)

## Temuan pada hasil yang ada (protokol v1)
| # | Temuan | Bukti | Tindakan |
|---|---|---|---|
| 1 | filter/agg c=8 dijalankan setelah 10.000 update; refresh indeks CouchDB ikut terukur (dugaan penyebab: lazy indexing) | Lonjakan 0,6-1,9 s di 8 permintaan pertama pada sebagian ulangan; agg_c8 rep2 (21 Des): 45% total latensi | Diperbaiki di v2, jalankan ulang |
| 2 | Besar keunggulan tidak stabil antar-sesi | Rasio throughput ES/CouchDB update c=1: 1,03x (18 Des) vs 2,04x (21 Des) | Selang-seling, 5 ulangan setara |
| 3 | Run utama 3 vs 5 ulangan; run 18 Des dikesampingkan | README | Laporkan semua run |
| 4 | Spesifikasi host tidak tercatat (wajib) | results/*/args.json | run_all.py mencatatnya |
| 5 | Embedding tidak diindeks; tidak ada bukti vector search | mapping `enabled: false` | vector_es.py |
| 6 | Ukuran ES kadang dua kali lipat | load.csv: 735 MB | Refresh setelah force merge; verifikasi di v2 |
| 7 | Tiga folder grafik dan ringkasan yang membingungkan; docx kerja ada di root | struktur repo | Arsipkan setelah v2 |

Yang sudah baik: dataset sama (127.600), latensi mentah disimpan, 18 berkas cek jawaban identik (12 query).

## Keterbatasan yang wajib ditulis
- Klien Python multithread berjalan di mesin yang sama (bisa menjadi bottleneck pada c=8).
- Single node: replikasi, sharding, dan failover tidak diuji; hanya kajian literatur.
- ES mengindeks teks penuh, CouchDB tidak; heap ES dipatok 2 GB.

## Kontradiksi / hal yang perlu ditanyakan ke dosen
1. Bagian 6 meminta sitasi APA, rubrik menyebut IEEE. Saran: pakai APA sampai dosen menjawab.
2. "Template terlampir" tidak ada di PDF yang diterima.
3. Tenggat akhir (tanggal) tidak tertulis di PDF.

## Checklist requirement
| Requirement | Status |
|---|---|
| 2 DB terdaftar (CouchDB, Elasticsearch) | Ada di lampiran PDF |
| >=100.000 record, dataset sama | Terpenuhi |
| insert, read, filter/agregasi, update | Terpenuhi |
| >=3 ulangan, rata-rata + SB | Terpenuhi di v1; ulang dengan v2 |
| throughput, rata-rata, p95/p99, load, storage, memori | Terukur |
| Bandingkan dengan literatur | Belum |
| Dimensi 1-7 dengan sitasi | Baru tabel ringkas |
| 5 kebutuhan AI + studi kasus | Baru tabel ringkas |
| Laporan A4, 12 pt, spasi 1,5, 9 bagian | Belum |
| Paper JICSA Inggris, 10-15 hlm, abstrak <=300 kata | Belum |
| >35 referensi, >=80% artikel jurnal 5 tahun terakhir | Belum (min. 36, dengan min. 29 jurnal) |
| Kemiripan <15%, Mendeley/Zotero | Belum |
| Pernyataan penggunaan AI, kontribusi anggota | Belum |
