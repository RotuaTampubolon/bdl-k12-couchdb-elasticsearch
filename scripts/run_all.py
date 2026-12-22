"""Jalankan protokol v2: CouchDB dan Elasticsearch diselang-seling per ulangan.

python scripts/run_all.py --data data/agnews_127600.jsonl --reps 5

Menimpa database/index "bench". Hasil di results/v2/.
"""
import argparse, json, os, platform, subprocess, sys, time
from pathlib import Path
import requests

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True)
ap.add_argument("--reps", type=int, default=5)
ap.add_argument("--ops", type=int, default=10000)
ap.add_argument("--queries", type=int, default=1000)
a = ap.parse_args()
OUT = Path("results/v2")
OUT.mkdir(parents=True, exist_ok=True)
DBS = {"couchdb": ("couchdb", "http://127.0.0.1:5984/_up"),
       "es": ("elasticsearch", "http://127.0.0.1:9200/_cluster/health?wait_for_status=yellow")}


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def wait(url):
    s = requests.Session()
    s.trust_env = False
    for _ in range(120):
        try:
            if s.get(url, timeout=35).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise SystemExit(f"tidak siap: {url}")


info = json.loads(sh("docker", "info", "--format", "{{json .}}"))
env = {"host_os": platform.platform(), "host_cpu": platform.processor(),
       "host_logical_cpus": os.cpu_count(), "python": platform.python_version(),
       "docker_version": info.get("ServerVersion"), "docker_cpus": info.get("NCPU"),
       "docker_memory_bytes": info.get("MemTotal"), "args": vars(a)}
if platform.system() == "Windows":
    env["host_ram_bytes"] = sh("powershell", "-NoProfile", "-Command",
                               "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory")
    env["host_cpu"] = sh("powershell", "-NoProfile", "-Command",
                         "(Get-CimInstance Win32_Processor).Name")
(OUT / f"environment_{time.strftime('%Y%m%d_%H%M%S')}.json").write_text(json.dumps(env, indent=2))

for rep in range(1, a.reps + 1):
    # urutan dibalik tiap ulangan supaya tidak ada database yang selalu pertama
    order = ["couchdb", "es"] if rep % 2 else ["es", "couchdb"]
    for db in order:
        profile, health = DBS[db]
        print(f"== ulangan {rep}: {db}", flush=True)
        sh("docker", "compose", "--profile", profile, "up", "-d")
        try:
            wait(health)
            time.sleep(30)  # biarkan pekerjaan startup selesai
            subprocess.run([sys.executable, "scripts/benchmark.py", "--db", db, "--data", a.data,
                            "--start-rep", str(rep), "--reps", str(rep), "--ops", str(a.ops),
                            "--queries", str(a.queries)], check=True)
        finally:
            sh("docker", "compose", "--profile", profile, "down")

subprocess.run([sys.executable, "scripts/summarize.py", "--raw", str(OUT)], check=True)
