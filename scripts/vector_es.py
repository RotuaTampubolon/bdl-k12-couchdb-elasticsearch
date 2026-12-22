"""Eksperimen kNN Elasticsearch (HNSW): latensi dan recall@k terhadap pencarian eksak.

docker compose --profile elasticsearch up -d
python scripts/vector_es.py --data data/agnews_127600.jsonl

CouchDB tidak punya pencarian vektor bawaan, jadi tidak diuji (dilaporkan N/A).
"""
import argparse, csv, json, random, time
from pathlib import Path
import numpy as np
import requests

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True)
ap.add_argument("--url", default="http://127.0.0.1:9200")
ap.add_argument("--queries", type=int, default=500)
ap.add_argument("--k", type=int, default=10)
ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--candidates", default="10,50,100,500")
a = ap.parse_args()

s = requests.Session()
s.trust_env = False


def call(method, path, **kw):
    r = s.request(method, a.url + path, timeout=600, **kw)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r.json()


with open(a.data, encoding="utf-8") as f:
    docs = [(d["id"], d["embedding"]) for d in map(json.loads, f)]
rng = random.Random(42)
held = set(rng.sample(range(len(docs)), a.queries))  # query tidak ikut diindeks
base = [d for i, d in enumerate(docs) if i not in held]
queries = [docs[i][1] for i in sorted(held)]
ids = [i for i, _ in base]
mat = np.array([v for _, v in base], dtype=np.float32)
mat /= np.linalg.norm(mat, axis=1, keepdims=True)

# ground truth: cosine brute force
truth = []
for q in queries:
    v = np.asarray(q, dtype=np.float32)
    sims = mat @ (v / np.linalg.norm(v))
    truth.append({ids[i] for i in np.argpartition(-sims, a.k)[:a.k]})

out = Path("results/v2") / f"vector_es_{time.strftime('%Y%m%d_%H%M%S')}"
out.mkdir(parents=True)
rows = []
for rep in range(1, a.reps + 1):
    s.delete(a.url + "/bench_vec")
    call("PUT", "/bench_vec", json={
        "settings": {"number_of_shards": 1, "number_of_replicas": 0},
        "mappings": {"properties": {"embedding": {"type": "dense_vector", "dims": mat.shape[1],
                     "index": True, "similarity": "cosine",
                     "index_options": {"type": "hnsw", "m": 16, "ef_construction": 100}}}}})
    t = time.perf_counter()
    for start in range(0, len(base), 1000):
        body = "".join(json.dumps({"index": {"_id": i}}) + "\n" + json.dumps({"embedding": v}) + "\n"
                       for i, v in base[start:start + 1000])
        res = call("POST", "/bench_vec/_bulk", data=body.encode(),
                   headers={"Content-Type": "application/x-ndjson"})
        if res["errors"]:
            raise RuntimeError("bulk error: " + json.dumps(res)[:500])
    call("POST", "/bench_vec/_refresh")
    build_s = time.perf_counter() - t
    call("POST", "/bench_vec/_forcemerge?max_num_segments=1")
    call("POST", "/bench_vec/_refresh")
    size = call("GET", "/bench_vec/_stats/store")["_all"]["total"]["store"]["size_in_bytes"]
    levels = [int(c) for c in a.candidates.split(",")]
    for q in queries:  # pemanasan penuh sebelum mengukur
        call("POST", "/bench_vec/_search", json={"size": a.k, "_source": False, "knn": {
             "field": "embedding", "query_vector": q, "k": a.k, "num_candidates": max(levels)}})
    for nc in random.Random(rep).sample(levels, len(levels)):  # urutan diacak per ulangan
        def search(q):
            return call("POST", "/bench_vec/_search", json={"size": a.k, "_source": False,
                        "knn": {"field": "embedding", "query_vector": q, "k": a.k,
                                "num_candidates": nc}})
        lat, hits = [], 0
        for q, gt in zip(queries, truth):
            t = time.perf_counter()
            r = search(q)
            lat.append((time.perf_counter() - t) * 1000)
            hits += len(gt & {h["_id"] for h in r["hits"]["hits"]})
        row = {"rep": rep, "num_candidates": nc, "recall_at_k": hits / (a.k * len(queries)),
               "avg_ms": float(np.mean(lat)), "p95_ms": float(np.percentile(lat, 95)),
               "p99_ms": float(np.percentile(lat, 99)), "qps_1_thread": 1000 / float(np.mean(lat)),
               "build_s": build_s, "index_bytes": size}
        rows.append(row)
        print(row, flush=True)
        with (out / "vector.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=row.keys())
            w.writeheader()
            w.writerows(rows)
