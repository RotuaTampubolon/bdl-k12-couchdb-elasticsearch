"""Benchmark CouchDB vs Elasticsearch. Run one database at a time.

python scripts/benchmark.py --db couchdb --data data/agnews_1000.jsonl --reps 1 --ops 200 --queries 50
"""
import argparse, csv, json, random, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import requests

CATS = ["World", "Sports", "Business", "Sci/Tech"]
p = argparse.ArgumentParser()
p.add_argument("--db", choices=["couchdb", "es"], required=True)
p.add_argument("--data", required=True)
p.add_argument("--reps", type=int, default=5)
p.add_argument("--ops", type=int, default=10000, help="reads and updates per run")
p.add_argument("--queries", type=int, default=1000, help="filter and agg per run")
p.add_argument("--concurrency", default="1,8")
p.add_argument("--start-rep", type=int, default=1, help="resume from this repetition")
p.add_argument("--couch-url", default="http://127.0.0.1:5984")
p.add_argument("--es-url", default="http://127.0.0.1:9200")
p.add_argument("--out", default="results/v2")
a = p.parse_args()
COUCH = a.db == "couchdb"
URL = a.couch_url if COUCH else a.es_url
CONTAINER = "bench-couchdb" if COUCH else "bench-es"


RELOGINS = 0


def login(s):
    env = dict(l.split("=", 1) for l in Path(".env").read_text().split() if "=" in l)
    s.cookies.clear()
    s.post(URL + "/_session", json={"name": env["COUCHDB_USER"],
           "password": env["COUCHDB_PASSWORD"]}).raise_for_status()


def new_session():
    s = requests.Session()
    s.trust_env = False  # ignore system proxy
    if COUCH:  # session cookie, not basic auth per request
        login(s)
    return s


def send(s, method, path, **kw):
    global RELOGINS
    r = s.request(method, URL + path, **kw)
    if COUCH and r.status_code == 401:  # session cookie rejected: log in again, retry once
        RELOGINS += 1
        print(f"  note: 401 on {method} {path}, logging in again (#{RELOGINS})", flush=True)
        login(s)
        r = s.request(method, URL + path, **kw)
    return r


def call(s, method, path, ok=(200, 201, 202), **kw):
    r = send(s, method, path, **kw)
    if r.status_code not in ok:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r


def batches(size=1000):
    batch = []
    with open(a.data, encoding="utf-8") as f:
        for line in f:
            batch.append(json.loads(line))
            if len(batch) == size:
                yield batch
                batch = []
    if batch:
        yield batch


def reset(s):
    call(s, "DELETE", "/bench", ok=(200, 202, 404))
    if COUCH:
        call(s, "PUT", "/bench?q=1&n=1")
        return
    types = {"id": "keyword", "label": "integer", "category": "keyword", "text": "text",
             "text_length": "integer", "created_at": "date", "revision": "integer"}
    props = {k: {"type": v} for k, v in types.items()}
    props["embedding"] = {"type": "object", "enabled": False}  # stored, not indexed
    call(s, "PUT", "/bench", json={"settings": {"number_of_shards": 1, "number_of_replicas": 0},
         "mappings": {"properties": props}})


def load(s, keep):
    total, revs, kept = 0.0, {}, {}
    for batch in batches():
        if COUCH:
            body = json.dumps({"docs": [dict(d, _id=d["id"]) for d in batch]})
            path, ctype = "/bench/_bulk_docs", "application/json"
        else:
            body = "".join(json.dumps({"index": {"_id": d["id"]}}) + "\n" + json.dumps(d) + "\n"
                           for d in batch)
            path, ctype = "/bench/_bulk", "application/x-ndjson"
        data = body.encode()
        t = time.perf_counter()
        r = call(s, "POST", path, data=data, headers={"Content-Type": ctype})
        total += time.perf_counter() - t
        if time.perf_counter() - t > 5:
            print(f"  SLOW bulk batch: {time.perf_counter() - t:.1f} s at {datetime.now():%H:%M:%S}", flush=True)
        res = r.json()
        if COUCH:
            bad = [x for x in res if "error" in x]
            if bad:
                raise RuntimeError(f"bulk error: {bad[0]}")
            revs.update({x["id"]: x["rev"] for x in res})
        elif res["errors"]:
            raise RuntimeError("bulk error: " + r.text[:500])
        kept.update({d["id"]: d for d in batch if d["id"] in keep})
    return total, revs, kept


def retry(s, method, path, **kw):
    for _ in range(360):
        r = send(s, method, path, **kw)
        if r.status_code == 200:
            return r
        time.sleep(5)
    raise RuntimeError(f"index not ready: {r.text[:300]}")


def make_queryable(s):
    t = time.perf_counter()
    if COUCH:
        call(s, "POST", "/bench/_index", json={"index": {"fields": ["category", "text_length"]},
             "ddoc": "filter", "name": "cat-len", "type": "json"})
        call(s, "PUT", "/bench/_design/agg", json={"views": {"len": {
             "map": "function(d){if(d.category){emit([d.category,d.text_length],d.text_length)}}",
             "reduce": "_stats"}}})
        retry(s, "POST", "/bench/_find", json=find_body("World", 200))
        retry(s, "GET", "/bench/_design/agg/_view/len", params=view_params("World", 200))
    else:
        call(s, "POST", "/bench/_refresh")
    return time.perf_counter() - t


def find_body(cat, lo):
    return {"selector": {"category": cat, "text_length": {"$gte": lo, "$lte": lo + 20}},
            "sort": [{"category": "asc"}, {"text_length": "asc"}],
            "use_index": ["filter", "cat-len"], "limit": 10}


def view_params(cat, lo):
    return {"startkey": json.dumps([cat, lo]), "endkey": json.dumps([cat, lo + 20])}


def es_query(cat, lo):
    return {"bool": {"filter": [{"term": {"category": cat}},
            {"range": {"text_length": {"gte": lo, "lte": lo + 20}}}]}}


def do_filter(s, q):
    if COUCH:
        return call(s, "POST", "/bench/_find", json=find_body(*q))
    return call(s, "POST", "/bench/_search", json={"query": es_query(*q), "size": 10,
                "sort": [{"text_length": "asc"}, {"id": "asc"}], "track_total_hits": False})


def do_agg(s, q):
    if COUCH:
        return call(s, "GET", "/bench/_design/agg/_view/len", params=view_params(*q))
    return call(s, "POST", "/bench/_search?request_cache=false", json={"size": 0,
                "query": es_query(*q), "aggs": {"len": {"stats": {"field": "text_length"}}}})


def answer(s, q):
    f, g = do_filter(s, q).json(), do_agg(s, q).json()
    if COUCH:
        if "warning" in f:
            print("WARNING:", f["warning"])
        ids = [d["id"] for d in f["docs"]]
        st = g["rows"][0]["value"] if g["rows"] else {"count": 0, "sum": 0}
    else:
        ids = [h["_id"] for h in f["hits"]["hits"]]
        st = g["aggregations"]["len"]
    return {"query": list(q), "ids": ids, "count": int(st["count"]), "sum": int(st["sum"])}


def run(fn, items, threads):
    local = threading.local()

    def one(item):
        if not hasattr(local, "s"):
            local.s = new_session()
        t = time.perf_counter()
        fn(local.s, item)
        took = (time.perf_counter() - t) * 1000
        if took > 1000:
            print(f"  SLOW {phase}: {took:.0f} ms at {datetime.now():%H:%M:%S}", flush=True)
        return took

    start = time.perf_counter()
    with ThreadPoolExecutor(threads) as ex:
        lat = list(ex.map(one, items))
    return time.perf_counter() - start, lat


def pct(values, q):
    v = sorted(values)
    return v[max(0, -(-len(v) * q // 100) - 1)]


def sizes(s):
    if not COUCH:
        last = None
        for _ in range(30):  # wait until the size is stable
            now = call(s, "GET", "/bench/_stats/store").json()["_all"]["total"]["store"]["size_in_bytes"]
            if now == last:
                return now
            last = now
            time.sleep(2)
        return last
    total = call(s, "GET", "/bench").json()["sizes"]["file"]
    for d in ("filter", "agg"):
        total += call(s, "GET", f"/bench/_design/{d}/_info").json()["view_index"]["sizes"]["file"]
    return total


def compact(s):
    if not COUCH:
        call(s, "POST", "/bench/_forcemerge?max_num_segments=1")
        call(s, "POST", "/bench/_flush")
        call(s, "POST", "/bench/_refresh")  # lepaskan segmen lama sebelum diukur
        return
    paths = ["/bench/_compact", "/bench/_compact/filter", "/bench/_compact/agg"]
    for path in paths:
        call(s, "POST", path, json={})
    time.sleep(5)
    while (call(s, "GET", "/bench").json()["compact_running"] or any(
            call(s, "GET", f"/bench/_design/{d}/_info").json()["view_index"]["compact_running"]
            for d in ("filter", "agg"))):
        time.sleep(5)


out = Path(a.out) / f"{a.db}_{datetime.now():%Y%m%d_%H%M%S}"
out.mkdir(parents=True)
(out / "args.json").write_text(json.dumps(vars(a)))


def save(name, row):
    path = out / name
    first = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=row.keys())
        if first:
            w.writeheader()
        w.writerow(row)


phase = "start"


def sample_memory():
    while True:
        r = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}",
                            CONTAINER], capture_output=True, text=True)
        if r.returncode == 0:
            save("memory.csv", {"time": time.time(), "phase": phase,
                                "usage": r.stdout.split("/")[0].strip()})
        time.sleep(2)


threading.Thread(target=sample_memory, daemon=True).start()

with open(a.data, encoding="utf-8") as fh:
    n = sum(1 for _ in fh)
ids = [f"news-{i:06d}" for i in range(n)]
ops = min(a.ops, n)

for rep in range(a.start_rep, a.reps + 1):
    rng = random.Random(1000 + rep)  # same workload for both databases
    levels = [int(c) for c in a.concurrency.split(",")]
    reads = {c: rng.choices(ids, k=ops) for c in levels}
    upds = {c: rng.sample(ids, ops) for c in levels}
    qs = {c: [(rng.choice(CATS), rng.randint(100, 300)) for _ in range(a.queries)] for c in levels}
    keep = {i for c in levels for i in upds[c]}
    s = new_session()
    phase = f"rep{rep}-load"
    reset(s)
    bulk_s, revs, docs = load(s, keep)
    index_s = make_queryable(s)
    s = new_session()
    before = sizes(s)
    phase = f"rep{rep}-compact"
    compact(s)
    s = new_session()
    save("load.csv", {"rep": rep, "records": n, "bulk_s": bulk_s, "index_s": index_s,
                      "queryable_s": bulk_s + index_s, "bytes_before": before,
                      "bytes_after": sizes(s)})
    print(f"rep {rep}: loaded {n} in {bulk_s:.1f}s, index/refresh {index_s:.1f}s", flush=True)

    check = [answer(s, (c, lo)) for c in CATS for lo in (150, 200, 250)]
    (out / f"check_rep{rep}.json").write_text(json.dumps(check))

    def read(sess, i):
        call(sess, "GET", f"/bench/{i}" if COUCH else f"/bench/_doc/{i}")

    def update(sess, i):
        doc = dict(docs[i], revision=rep)
        if COUCH:
            doc["_rev"] = revs[i]
            revs[i] = call(sess, "PUT", f"/bench/{i}", json=doc).json()["rev"]
        else:
            call(sess, "PUT", f"/bench/_doc/{i}", json=doc)

    # warm-up, not recorded
    run(read, rng.choices(ids, k=min(1000, n)), 4)
    for fn in (do_filter, do_agg):
        run(fn, [(rng.choice(CATS), rng.randint(100, 300)) for _ in range(50)], 4)

    # All read-only phases run before any update. Otherwise CouchDB refreshes its
    # indexes inside the first queries that follow the updates (protocol v1 flaw).
    plan = [(c, name, fn, items) for c in levels for name, fn, items in
            (("read", read, reads[c]), ("filter", do_filter, qs[c]), ("agg", do_agg, qs[c]))]
    plan += [(c, "update", update, upds[c]) for c in levels]
    for c, name, fn, items in plan:
        phase = f"rep{rep}-{name}-c{c}"
        secs, lat = run(fn, items, c)
        (out / f"lat_{name}_c{c}_rep{rep}.csv").write_text("\n".join(map(str, lat)))
        row = {"db": a.db, "rep": rep, "op": name, "concurrency": c, "n": len(lat),
               "seconds": secs, "ops_per_s": len(lat) / secs, "avg_ms": sum(lat) / len(lat),
               "p95_ms": pct(lat, 95), "p99_ms": pct(lat, 99), "max_ms": max(lat)}
        save("summary.csv", row)
        print(f"  {name:6} c={c}: {row['ops_per_s']:.0f} ops/s, avg {row['avg_ms']:.2f} ms, "
              f"p99 {row['p99_ms']:.2f} ms", flush=True)

print("Done:", out, "| re-logins:", RELOGINS)
