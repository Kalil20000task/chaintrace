"""Shared test helpers: an in-memory label source built from the demo dataset and labels.csv."""
import csv
import json
from pathlib import Path

from app.domain.models import Chain, Label, LabelCategory

ROOT = Path(__file__).resolve().parent.parent
DATASET = json.loads((ROOT / "data" / "demo_dataset.json").read_text())
SCENARIOS = {s["key"]: s for s in DATASET["scenarios"]}


class MemoryLabels:
    def __init__(self, extra=()):
        rows = DATASET["labels"] + list(csv.DictReader(open(ROOT / "data" / "labels.csv"))) + list(extra)
        self.labels = {(r["address"], r["chain"]): Label(r["address"], Chain(r["chain"]), r["name"],
                                                         LabelCategory(r["category"]), r.get("source", ""))
                       for r in rows}

    def lookup(self, addresses, chain):
        return {a: self.labels[(a, chain.value)] for a in addresses if (a, chain.value) in self.labels}
