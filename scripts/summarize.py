"""Summarize benchmark results: tables (mean +/- SD), equivalence check, outlier flags, charts.

python scripts/summarize.py
"""
import argparse, hashlib, re, subprocess, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--day", default="20261218", help="tanggal run, format YYYYMMDD")
ap.add_argument("--raw", default="results/raw", help="folder hasil mentah")
ARGS = ap.parse_args()
V2 = Path(ARGS.raw).name == "v2"
if V2:
    ARGS.day = "*"  # semua sesi v2 digabung
SUF = "_v2" if V2 else "" if ARGS.day == "20261218" else f"_{ARGS.day}"
RAW, OUT, FIG = Path(ARGS.raw), Path(f"results/summary{SUF}"), Path(f"figures{SUF}")
OUT.mkdir(parents=True, exist_ok=True)
FIG.mkdir(exist_ok=True)
DBS = {"couchdb": "CouchDB", "es": "Elasticsearch"}
OPS = ["read", "filter", "agg", "update"]


def folders(db):
    return sorted(p for p in RAW.glob(f"{db}_{ARGS.day}_*") if p.is_dir())


def concat(db, name):
    frames = [pd.read_csv(p / name) for p in folders(db) if (p / name).exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def to_mib(text):
    m = re.match(r"([\d.]+)\s*([A-Za-z]+)", str(text))
    if not m:
        return None
    unit = {"B": 1 / 1048576, "KIB": 1 / 1024, "KB": 1 / 1000 / 1.048576, "MIB": 1,
            "MB": 1 / 1.048576, "GIB": 1024, "GB": 1000 / 1.048576}
    return float(m.group(1)) * unit.get(m.group(2).upper(), float("nan"))


def ms(s):
    return f"{s.mean():.2f} ± {s.std(ddof=1):.2f}"


summ = pd.concat([concat(k, "summary.csv") for k in DBS], ignore_index=True)
load = pd.concat([concat(k, "load.csv").assign(db=k) for k in DBS], ignore_index=True)

# 1. operation table: mean +/- SD across repetitions
rows = []
for (db, c, op), g in summ.groupby(["db", "concurrency", "op"]):
    rows.append({"db": db, "concurrency": c, "op": op, "reps": len(g),
                 "ops_per_s": ms(g.ops_per_s), "median_ops_per_s": f"{g.ops_per_s.median():.1f}",
                 "avg_ms": ms(g.avg_ms), "p95_ms": ms(g.p95_ms), "p99_ms": ms(g.p99_ms)})
table = pd.DataFrame(rows)
table.to_csv(OUT / "operations_mean_sd.csv", index=False)
print("\n== Operasi (rata-rata ± simpangan baku) ==")
print(table.to_string(index=False))

# 2. load, storage
load["MB_before"] = load.bytes_before / 1e6
load["MB_after"] = load.bytes_after / 1e6
cols = ["bulk_s", "index_s", "queryable_s", "MB_before", "MB_after"]
lt = load.groupby("db")[cols].agg(lambda s: ms(s))
lt.to_csv(OUT / "load_storage_mean_sd.csv")
print("\n== Load dan penyimpanan ==")
print(lt.to_string())
print("\nPer ulangan (cek kejanggalan):")
print(load[["db", "rep", "bulk_s", "index_s", "queryable_s", "MB_after"]].round(2).to_string(index=False))

# 3. memory (docker stats samples)
mem_rows = []
for db in DBS:
    m = concat(db, "memory.csv")
    if m.empty:
        continue
    m["MiB"] = m.usage.map(to_mib)
    m["stage"] = m.phase.str.extract(r"rep\d+-(\w+)")[0]
    for stage, g in m.groupby("stage"):
        mem_rows.append({"db": db, "stage": stage, "mean_MiB": g.MiB.mean(), "peak_MiB": g.MiB.max()})
mem = pd.DataFrame(mem_rows)
mem.to_csv(OUT / "memory.csv", index=False)
print("\n== Memori container (MiB) ==")
print(mem.round(0).to_string(index=False))

# 4. equivalence check between databases
print("\n== Kecocokan jawaban query ==")
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
checks = {k: {} for k in DBS}
for db in DBS:
    for folder in folders(db):
        for f in folder.glob("check_rep*.json"):
            checks[db][f.stem] = digest(f)
for name in sorted(set(checks["couchdb"]) & set(checks["es"])):
    print(name, "SAMA" if checks["couchdb"][name] == checks["es"][name] else "BEDA  <-- periksa!")

# 5. outlier flags from raw latencies
print("\n== Penanda kejanggalan (latensi maksimum > 100x median) ==")
found = False
for db in DBS:
    for folder in folders(db):
        for f in sorted(folder.glob("lat_*.csv")):
            v = pd.read_csv(f, header=None)[0]
            if v.max() > 100 * v.median():
                found = True
                print(f"{db} {folder.name} {f.name}: median {v.median():.1f} ms, max {v.max():.0f} ms")
if not found:
    print("tidak ada")

# 6. charts
if V2:  # grafik v2 dibuat oleh plots.py (titik per ulangan dan median)
    for lang in ("id", "en"):
        subprocess.run([sys.executable, str(Path(__file__).with_name("plots.py")), "--raw", str(RAW),
                        "--lang", lang], check=True)
    print(f"\nSelesai. Tabel di {OUT}, grafik di {FIG}.")
    sys.exit()


def bars(ax, metric, op_list, c, title, ylabel):
    width = 0.38
    for i, db in enumerate(DBS):
        means, sds = [], []
        for op in op_list:
            g = summ[(summ.db == db) & (summ.op == op) & (summ.concurrency == c)][metric]
            means.append(g.mean())
            sds.append(g.std(ddof=1))
        xs = [j + (i - 0.5) * width for j in range(len(op_list))]
        ax.bar(xs, means, width, yerr=sds, capsize=3, label=DBS[db])
    ax.set_xticks(range(len(op_list)))
    ax.set_xticklabels(op_list)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.legend()


for metric, name, ylabel in [("ops_per_s", "throughput", "operasi/detik"),
                             ("avg_ms", "latency_avg", "ms"), ("p99_ms", "latency_p99", "ms")]:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, c in zip(axes, sorted(summ.concurrency.unique())):
        bars(ax, metric, OPS, c, f"{name} (concurrency {c})", ylabel)
    fig.tight_layout()
    fig.savefig(FIG / f"{name}.png", dpi=150)
    plt.close(fig)

fig, axes = plt.subplots(1, 3, figsize=(12, 4))
for ax, (col, title) in zip(axes, [("bulk_s", "Bulk load (s)"), ("queryable_s", "Sampai bisa di-query (s)"),
                                   ("MB_after", "Ukuran setelah pemadatan (MB)")]):
    ax.bar([DBS[d] for d in DBS], [load[load.db == d][col].mean() for d in DBS],
           yerr=[load[load.db == d][col].std(ddof=1) for d in DBS], capsize=3, color=["#4472C4", "#ED7D31"])
    ax.set_title(title)
fig.tight_layout()
fig.savefig(FIG / "load_storage.png", dpi=150)
print(f"\nSelesai. Tabel di {OUT}, grafik di {FIG}.")
