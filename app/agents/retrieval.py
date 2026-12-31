"""Local hybrid search over three schema views and a versioned example bank."""

import re
from collections import Counter, deque
from functools import lru_cache

import numpy as np

from app.agents.bank import NEGATIVES, candidates
from app.analytics import DELIVERED_ONLY, MEASURES
from app.catalog import GLOSSARY


def terms(text):
    return re.findall("[a-z0-9]+", text.lower())


def normalize(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def reusable_example(example):
    """Keep historical answers intact without teaching superseded examples."""
    plan = example.get("plan", {})
    group, measure = plan.get("group"), plan.get("measure")
    if measure in DELIVERED_ONLY and plan.get("status") != "delivered":
        return False
    if group == "status" and plan.get("status"):
        return False
    if group == "year" and plan.get("period"):
        return False
    if group == "city" and "customer_state" not in example.get("sql", ""):
        return False
    if (
        group
        and measure in MEASURES
        and MEASURES[measure][2] == "mean"
        and "sample_size" not in example.get("sql", "")
    ):
        return False
    return example["polarity"] == "positive" and not (group == "score" and measure == "rating")


class Index:
    def __init__(self, schema):
        self.columns = {}
        self.literals = {}
        documents = []
        for table, cols in schema["tables"].items():
            for col, info in cols.items():
                key = f"{table}.{col}"
                self.columns[key] = info
                self.literals[key] = [s.lower() for s in info["examples"]]
                documents.extend([key, info["description"], " ".join(info["examples"])])
        self.n = len(documents)
        self.bank = candidates()
        documents.extend(ex["question"] for ex in self.bank)
        documents.extend(f"{key} {definition}" for key, definition in GLOSSARY.items())
        self.docs = [set(terms(doc)) for doc in documents]
        self.vocab = {token: i for i, token in enumerate(sorted(set.union(*self.docs)))}
        freq = Counter(token for doc in self.docs for token in doc)
        self.idf = np.log([1 + len(documents) / (freq[t] + 1) for t in self.vocab])
        self.matrix = normalize(np.stack([self.vector(tokens) for tokens in self.docs]))
        # Latent semantic indexing. No hosted embedding API or weight downloads.
        _, _, axes = np.linalg.svd(self.matrix, full_matrices=False)
        self.axes = axes[:32].T
        self.dense = normalize(self.matrix @ self.axes)
        self.joins = schema["joins"]

    def vector(self, tokens):
        return self.idf * np.array([token in tokens for token in self.vocab])

    def search(self, question, auto=()):
        tokens = set(terms(question))
        q = normalize(self.vector(tokens))
        literals = {
            key for key, values in self.literals.items() if any(set(terms(v)) <= tokens for v in values)
        }
        weight = 0.72 if literals or any(t.isdigit() for t in tokens) else 0.4
        scores = weight * (self.matrix @ q) + (1 - weight) * (self.dense @ normalize(q @ self.axes))
        # Re-rank using lexical coverage and exact filter literals.
        scores += np.array([len(tokens & doc) / max(1, len(tokens | doc)) for doc in self.docs]) * 0.35
        relevance = scores[: self.n].reshape((-1, 3)).max(axis=1)
        ranked = sorted(
            zip(self.columns, relevance, strict=True),
            key=lambda it: it[1] + (it[0] in literals),
            reverse=True,
        )
        keys = [name for name, score in ranked[:8] if score > 0.05 or name in literals]
        joins = connect(keys, self.joins)
        for edge in joins:
            keys.extend(edge)
        examples = list(zip(self.bank, scores[self.n : self.n + len(self.bank)], strict=True))
        for ex in auto:
            if reusable_example(ex):
                examples.append(
                    (ex, float(normalize(self.vector(set(terms(ex["question"])))) @ q) * 0.85)
                )
        examples.sort(key=lambda pair: pair[1], reverse=True)
        return {
            "columns": {key: self.columns[key] for key in dict.fromkeys(keys)},
            "joins": joins,
            "examples": [ex for ex, score in examples[:4] if score > 0.08],
            "avoid": [ex for ex in NEGATIVES if set(terms(ex["question"])) & tokens],
            "glossary": {key: v for key, v in GLOSSARY.items() if key in tokens},
            "sparse_weight": weight,
        }


def connect(columns, edges):
    targets = list(dict.fromkeys(c.split(".")[0] for c in columns))
    if not targets:
        return []
    links = []
    seen = {targets[0]}
    for target in targets[1:]:
        path = shortest_path(seen, target, edges)
        links.extend(path)
        seen.update(c.split(".")[0] for edge in path for c in edge)
    return links


def shortest_path(seen, target, edges):
    queue = deque((name, []) for name in sorted(seen))
    visited = set()
    while queue:
        name, path = queue.popleft()
        if name in visited:
            continue
        visited.add(name)
        if name == target:
            return path
        for edge in edges:
            a, b = [col.split(".")[0] for col in edge]
            if name in (a, b):
                queue.append((a if name == b else b, [*path, edge]))
    return []


@lru_cache(maxsize=2)
def index(encoded_schema):
    import json

    return Index(json.loads(encoded_schema))
