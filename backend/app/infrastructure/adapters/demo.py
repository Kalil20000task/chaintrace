"""Offline demo dataset (data/demo_dataset.json): used for demos, tests, and when external APIs are down."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.domain.models import Chain, Transaction, Transfer
from app.infrastructure.adapters.base import ChainDataSource


@lru_cache
def load_dataset(path: str) -> dict:
    return json.loads(Path(path).read_text())


def parse_tx(d: dict) -> Transaction:
    return Transaction(tx_hash=d["tx_hash"], chain=Chain(d["chain"]), timestamp=int(d["timestamp"]),
                       inputs=tuple(Transfer(i["address"], float(i["value"])) for i in d["inputs"]),
                       outputs=tuple(Transfer(o["address"], float(o["value"])) for o in d["outputs"]))


class DemoDatasetAdapter(ChainDataSource):
    name = "demo"

    def __init__(self, chain: Chain, path: str):
        self.chain = chain
        data = load_dataset(path)
        self._txs = [parse_tx(t) for t in data["transactions"] if t["chain"] == chain.value]
        self.addresses = {a for t in self._txs for a in t.input_addresses | t.output_addresses}

    def knows(self, address: str) -> bool:
        return address in self.addresses

    def get_transactions(self, address: str, limit: int) -> list[Transaction]:
        return [t for t in self._txs if t.involves(address)][:limit]
