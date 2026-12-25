"""Offline RAGAS 0.3.9, no LLM judge or API credentials."""
import os
os.environ["RAGAS_DO_NOT_TRACK"] = "true"
import asyncio
import json
from pathlib import Path
from statistics import mean
from ragas.dataset_schema import SingleTurnSample
from ragas.metrics import IDBasedContextRecall, IDBasedContextPrecision

async def run():
    recall, precision = IDBasedContextRecall(), IDBasedContextPrecision()
    scores = {"recall_at_5": [], "precision_at_1": []}
    for row in json.loads(Path("results.json").read_text()):
        if row["expected"] == "/":
            continue
        def key(value):
            return value.split(" ")[0] if value.startswith("C") else value
        refs = [key(x) for x in row["retrieved"]]
        for metric, name, ids in [(recall,"recall_at_5",refs),(precision,"precision_at_1",refs[:1])]:
            sample = SingleTurnSample(reference_context_ids=[row["expected"]],
                                      retrieved_context_ids=ids)
            scores[name].append(float(await metric.single_turn_ascore(sample)) if ids else 0.0)
    print({k:mean(v) for k,v in scores.items()})

asyncio.run(run())
