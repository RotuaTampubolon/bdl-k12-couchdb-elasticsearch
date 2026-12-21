import argparse, hashlib, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from datasets import load_dataset, concatenate_datasets
from sentence_transformers import SentenceTransformer

p = argparse.ArgumentParser()
p.add_argument("--limit", type=int, default=0)
args = p.parse_args()

names = ["World", "Sports", "Business", "Sci/Tech"]
ds = load_dataset("fancyzhx/ag_news")
data = concatenate_datasets([ds["train"], ds["test"]])
if args.limit:
    data = data.select(range(args.limit))

model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
out = Path("data")
name = f"agnews_{len(data)}.jsonl"
base = datetime(2026, 1, 1, tzinfo=timezone.utc)  # synthetic timestamp
sha = hashlib.sha256()

with (out / name).open("wb") as f, (out / "sample_100.jsonl").open("wb") as s:
    for start in range(0, len(data), 1000):
        batch = data[start:start + 1000]
        vecs = model.encode(batch["text"], batch_size=64,
                            normalize_embeddings=True, show_progress_bar=False)
        rows = zip(batch["text"], batch["label"], vecs)
        for i, (text, label, vec) in enumerate(rows, start):
            doc = {
                "id": f"news-{i:06d}",
                "label": label,
                "category": names[label],
                "text": text,
                "text_length": len(text),
                "created_at": (base + timedelta(minutes=i)).isoformat(),
                "embedding": [round(float(x), 6) for x in vec],
            }
            line = (json.dumps(doc) + "\n").encode("utf-8")
            f.write(line)
            sha.update(line)
            if i < 100:
                s.write(line)
        print(f"{min(start + 1000, len(data))}/{len(data)}", flush=True)

(out / (name + ".sha256")).write_text(f"{sha.hexdigest()}  {name}\n")
