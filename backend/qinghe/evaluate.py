"""Evaluate against frozen question sets. No external API calls."""
import json
import time
from pathlib import Path

from engine import load, retrieve, ask

DOCS = Path(__file__).resolve().parents[2] / "docs/04-清禾消费贷"


def evaluate():
    library = load(DOCS / "知识库")
    samples = []
    for dataset in ("release", "decline"):
        for line in (DOCS / (dataset + ".jsonl")).read_text().splitlines():
            row = json.loads(line)
            q = row["question"]
            start = time.perf_counter()
            refs = retrieve(q, library)
            ms = (time.perf_counter() - start) * 1000
            expected = row.get("section", "")
            keys = [item["title"] + "/" + item["section"] for item in refs]
            rank = next((i for i, item in enumerate(refs, 1)
                         if item["title"] == row.get("doc") and item["section"].startswith(expected)), 0)
            response = ask(q, library)
            cited = [r["title"] + "/" + r["section"] for r in response["refs"]]
            samples.append(dict(question=q, expected=row.get('doc','')+'/'+expected, rank=rank,
                                retrieved=keys, cited=cited, answer=response["answer"], ms=round(ms,3)))
    return samples


if __name__ == "__main__":
    samples = evaluate()
    Path("results.json").write_text(json.dumps(samples, ensure_ascii=False, indent=1))
    for kind in ("C","M","/"):
        subset = [x for x in samples if x["expected"].startswith(kind)]
        print(kind, len(subset), "top1", sum(x["rank"] == 1 for x in subset),
              "top5", sum(x["rank"] > 0 for x in subset), "拒答", sum(not x["cited"] for x in subset))
    print('P95 ms', sorted(x["ms"] for x in samples)[int(.95*len(samples))])
