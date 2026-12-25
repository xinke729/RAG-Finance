"""Quantized BGE embeddings, one shared CPU session; no network during inference."""
import re
import json
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL = Path.home() / ".cache/qinghe/bge"


class Index:
    def __init__(self, library, grams):
        config = ort.SessionOptions()
        config.intra_op_num_threads = 1
        config.inter_op_num_threads = 1
        config.enable_cpu_mem_arena = False
        self.model = ort.InferenceSession(str(MODEL / "model_quantized.onnx"), config,
                                          providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=192)
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.refs = {}
        self.terms = {}
        aliases = json.loads(Path(__file__).with_name('aliases.json').read_text())
        for doc in library:
            for part in doc["sections"]:
                heading = part["section"]
                label = re.sub(r"^C\d+\.\d+ ", "", heading)
                variants = aliases.get(heading.split()[0], [])
                anchors = np.stack([self.encode(t) for t in [label, *variants]])
                self.refs[heading] = anchors, self.encode(label + " " + part["text"])
                if heading.startswith("C"):
                    queries = [grams(value) for value in [label, *variants]]
                    body = grams(part["text"])
                    self.terms[heading] = queries, body, body.union(*queries)
        counts = Counter(term for _, _, all_terms in self.terms.values() for term in all_terms)
        self.idf = {term: math.log((1 + len(self.terms)) / (df + .5))
                    for term, df in counts.items()}

    def encode(self, text):
        ids = np.asarray([self.tokenizer.encode(text).ids], dtype=np.int64)
        vector = self.model.run(None, dict(input_ids=ids, attention_mask=np.ones_like(ids),
                                           token_type_ids=np.zeros_like(ids)))[0][0, 0]
        return vector / max(1e-9, np.linalg.norm(vector))

    def scores(self, question):
        vector = self.encode(question)
        scores = {}
        for key, (anchors, body) in self.refs.items():
            similarities = anchors @ vector
            best = float(similarities.max())
            context = float(body @ vector)
            # Keep the strongest match for recall; require support from other
            # formulations and the evidence itself when ranking similar topics.
            recall = .75 * best + .25 * context
            top_three = float(np.sort(similarities)[-3:].mean())
            scores[key] = recall, .40 * best + .25 * top_three + .35 * context
        return scores

    def lexical_bonus(self, heading, query_terms):
        queries, body, union = self.terms[heading]
        def overlap(tokens):
            return sum(self.idf[g] for g in query_terms & tokens)
        return .003 * (max(map(overlap, queries)) + overlap(body)) + .005 * overlap(union)
