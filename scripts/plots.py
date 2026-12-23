"""Grafik protokol v2: titik = tiap ulangan, garis = median.

python scripts/plots.py             # label Indonesia -> figures_v2/id
python scripts/plots.py --lang en   # label Inggris   -> figures_v2/en
"""
import argparse, re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--raw", default="results/v2")
ap.add_argument("--out", default="figures_v2")
ap.add_argument("--lang", choices=["id", "en"], default="id")
a = ap.parse_args()
RAW, OUT = Path(a.raw), Path(a.out) / a.lang
OUT.mkdir(parents=True, exist_ok=True)
EN = a.lang == "en"
def L(i, e): return e if EN else i

DB = {"couchdb": ("CouchDB", "#2a78d6", "o"), "es": ("Elasticsearch", "#eb6834", "s")}
OPS = {"read": "Read", "filter": "Filter", "agg": L("Agregasi", "Aggregation"), "update": "Update"}
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.alpha": .25, "axes.axisbelow": True})
plain = FuncFormatter(lambda v, _: f"{v:,.0f}")


def read(db, name):
    frames = [pd.read_csv(f).assign(run=f.parent.name) for f in sorted(RAW.glob(f"{db}_*/{name}"))]
    return pd.concat(frames, ignore_index=True)


def dots(ax, x, values, db, label=None):
    name, color, marker = DB[db]
    n = len(values)
    ax.scatter([x + (i - (n - 1) / 2) * .045 for i in range(n)], values, s=28, color=color,
               marker=marker, alpha=.75, edgecolors="white", linewidths=.6, label=label, zorder=3)
    ax.hlines(values.median(), x - .15, x + .15, color=color, linewidth=2.5, zorder=4)


def finish(fig, ax, name, note):
    h, l = ax.get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, frameon=False)
    fig.text(.5, .01, note, ha="center", fontsize=8.5, color="#555555")
    fig.tight_layout(rect=(0, .05, 1, .93))
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


summ = {db: read(db, "summary.csv") for db in DB}
NOTE = L("Titik = satu ulangan (n=5); garis = median.", "Dot = one repetition (n=5); line = median.")

for metric, name, ylabel, log in [
        ("ops_per_s", "throughput", L("operasi/detik", "operations/s"), False),
        ("avg_ms", "latency_avg", L("latensi rata-rata (ms, skala log)", "mean latency (ms, log scale)"), True),
        ("p95_ms", "latency_p95", L("latensi p95 (ms, skala log)", "p95 latency (ms, log scale)"), True),
        ("p99_ms", "latency_p99", L("latensi p99 (ms, skala log)", "p99 latency (ms, log scale)"), True)]:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
    for ax, c in zip(axes, [1, 8]):
        for k, db in enumerate(DB):
            d = summ[db]
            for j, op in enumerate(OPS):
                v = d[(d.op == op) & (d.concurrency == c)][metric]
                dots(ax, j + (k - .5) * .36, v, db, DB[db][0] if j == 0 else None)
        ax.set_xticks(range(len(OPS)), OPS.values())
        ax.set_title(f"Concurrency {c}")
        if log:
            ax.set_yscale("log")
            ax.yaxis.set_major_formatter(plain)
    if not log:
        axes[0].set_ylim(0)
    axes[0].set_ylabel(ylabel)
    finish(fig, axes[0], name, NOTE)

load = {db: read(db, "load.csv") for db in DB}
fig, axes = plt.subplots(1, 3, figsize=(10, 4))
for ax, (col, title) in zip(axes, [("bulk_s", L("Bulk load (detik)", "Bulk load (s)")),
                                   ("queryable_s", L("Sampai bisa di-query (detik)", "Time to queryable (s)")),
                                   ("bytes_after", L("Ukuran setelah pemadatan (MB)", "Size after compaction (MB)"))]):
    for k, db in enumerate(DB):
        v = load[db][col] / (1e6 if col == "bytes_after" else 1)
        dots(ax, k * .6, v, db, DB[db][0])
    ax.set_xticks([0, .6], ["CouchDB", "Elasticsearch"])
    ax.set_xlim(-.3, .9)
    ax.set_ylim(0, ax.get_ylim()[1] * 1.08)
    ax.set_title(title, fontsize=10)
finish(fig, axes[0], "load_storage", NOTE)


def mib(text):
    value, unit = re.match(r"([\d.]+)\s*([A-Za-z]+)", text).groups()
    return float(value) * {"MiB": 1, "GiB": 1024, "KiB": 1 / 1024}[unit]


stages = {"load": "Load", "compact": L("Pemadatan", "Compaction"), **OPS}
fig, ax = plt.subplots(figsize=(10, 4.4))
for k, db in enumerate(DB):
    m = read(db, "memory.csv")
    m["MiB"] = m.usage.map(mib)
    m["stage"] = m.phase.str.extract(r"rep\d+-(\w+)")[0]
    peak = m.dropna(subset=["stage"]).groupby(["stage", "run"]).MiB.max()
    for j, s in enumerate(stages):
        dots(ax, j + (k - .5) * .36, peak.loc[s], db, DB[db][0] if j == 0 else None)
ax.set_xticks(range(len(stages)), stages.values())
ax.set_ylim(0, 4096)
ax.set_ylabel(L("memori puncak container (MiB)", "peak container memory (MiB)"))
finish(fig, ax, "memory", NOTE + L(" Batas container 4 GiB; heap ES 2 GiB. Sampel memori ulangan 1 CouchDB tidak lengkap.",
                                   " Container limit 4 GiB; ES heap 2 GiB. CouchDB repetition 1 memory samples are incomplete."))

folders = sorted(RAW.glob("vector_es_*"))
if folders:  # hanya run terbaru
    v = pd.read_csv(folders[-1] / "vector.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    levels = sorted(v.num_candidates.unique())
    for ax, (col, ylabel) in zip(axes, [("recall_at_k", "recall@10"),
                                        ("avg_ms", L("latensi rata-rata (ms)", "mean latency (ms)"))]):
        for j, nc in enumerate(levels):
            dots(ax, j, v[v.num_candidates == nc][col], "es", "Elasticsearch" if j == 0 else None)
        ax.set_xticks(range(len(levels)), levels)
        ax.set_xlabel("num_candidates")
        ax.set_ylabel(ylabel)
    axes[1].set_ylim(0)
    finish(fig, axes[0], "vector_knn", L("Titik = satu ulangan (n=3); garis = median. Sumbu recall tidak mulai dari nol.",
                                         "Dot = one repetition (n=3); line = median. Recall axis does not start at zero."))
print("Grafik tersimpan di", OUT)
