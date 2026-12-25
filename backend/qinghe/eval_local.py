"""使用实际检索函数测量首命中及前五命中。题集不是独立盲测。"""
import argparse
import json
import time
from pathlib import Path

from engine import load, retrieve


def evaluate(path, library):
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line]
    ranks, times = [], []
    for item in rows:
        start = time.perf_counter()
        results = retrieve(item["question"], library)
        times.append((time.perf_counter() - start)*1000)
        rank = next((i for i, ref in enumerate(results, 1)
                     if ref["title"] == item["doc"] and ref["section"].startswith(item["section"])), 0)
        ranks.append(rank)
        if rank != 1:
            print(item["question"], "期望", item["section"], "实际", [r["section"] for r in results])
    print(f"{path.name}  Top1 {ranks.count(1)}/{len(rows)}  Top5 {sum(bool(r) for r in ranks)}/{len(rows)}"
          f"  单线程检索 P95 {sorted(times)[int(0.95*len(rows))]:.2f}ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path, default=Path("."),
                        help="包含知识库目录、开发题和口语探针的路径")
    root = parser.parse_args().root
    library = load(root / "知识库")
    print(len(library), "份文档", sum(len(d["sections"]) for d in library), "个章节")
    for filename in ("开发题.jsonl", "口语探针.jsonl"):
        evaluate(root / filename, library)
