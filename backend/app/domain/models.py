"""Domain model. Pure Python: no framework, database or blockchain-specific code (layered architecture).

Bitcoin (UTXO) and Ethereum (account) transactions are mapped by the adapters onto one uniform shape:
a transaction has a list of inputs and a list of outputs, each an (address, value) pair.
An Ethereum transfer is simply one input (the sender) and one output (the receiver).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable


class Chain(str, Enum):
    ETHEREUM = "ethereum"
    BITCOIN = "bitcoin"

    @property
    def unit(self) -> str:
        return "ETH" if self is Chain.ETHEREUM else "BTC"


class LabelCategory(str, Enum):
    MIXER = "mixer"
    SANCTIONED = "sanctioned"
    EXCHANGE = "exchange"
    HACK = "hack"
    SCAM = "scam"
    DARKNET = "darknet"
    GAMBLING = "gambling"
    OTHER = "other"


ILLICIT = {LabelCategory.HACK, LabelCategory.SCAM, LabelCategory.DARKNET}


@dataclass(frozen=True)
class Transfer:
    address: str
    value: float


@dataclass(frozen=True)
class Transaction:
    tx_hash: str
    chain: Chain
    timestamp: int                      # unix seconds
    inputs: tuple[Transfer, ...]
    outputs: tuple[Transfer, ...]
    block: int | None = None

    @property
    def input_addresses(self) -> set[str]:
        return {t.address for t in self.inputs}

    @property
    def output_addresses(self) -> set[str]:
        return {t.address for t in self.outputs}

    @property
    def total_in(self) -> float:
        return sum(t.value for t in self.inputs)

    def value_to(self, addresses: set[str]) -> float:
        return sum(t.value for t in self.outputs if t.address in addresses)

    def value_from(self, addresses: set[str]) -> float:
        return sum(t.value for t in self.inputs if t.address in addresses)

    def involves(self, address: str) -> bool:
        return address in self.input_addresses or address in self.output_addresses


@dataclass(frozen=True)
class Label:
    address: str
    chain: Chain
    name: str
    category: LabelCategory
    source: str = ""


@dataclass
class Cluster:
    """The screened entity: the seed address plus the addresses clustered with it, and the transaction
    neighbourhood (up to the hop limit) around them."""

    seed: str
    chain: Chain
    members: set[str]
    transactions: list[Transaction]
    hops: dict[str, int]                                  # address -> distance from the seed
    labels: dict[str, Label] = field(default_factory=dict)
    heuristics: dict[str, list[str]] = field(default_factory=dict)  # heuristic name -> addresses it added

    # ---- helpers used by the risk rules
    def member_transactions(self) -> list[Transaction]:
        return [t for t in self.transactions if t.input_addresses & self.members or t.output_addresses & self.members]

    def inflow(self) -> float:
        """Value received by the cluster from outside the cluster."""
        total = 0.0
        for tx in self.member_transactions():
            if tx.input_addresses & self.members:
                continue  # internal or outgoing
            total += tx.value_to(self.members)
        return total

    def outflow(self) -> float:
        total = 0.0
        for tx in self.member_transactions():
            if tx.input_addresses & self.members:
                total += sum(o.value for o in tx.outputs if o.address not in self.members)
        return total

    def addresses_with(self, *categories: LabelCategory) -> set[str]:
        return {a for a, lab in self.labels.items() if lab.category in categories}

    def share_of_inflow_from(self, *categories: LabelCategory) -> float:
        sources = self.addresses_with(*categories)
        total = self.inflow()
        if total <= 0 or not sources:
            return 0.0
        tainted = sum(tx.value_to(self.members) for tx in self.member_transactions()
                      if tx.input_addresses & sources and not tx.input_addresses & self.members)
        return min(1.0, tainted / total)

    def tx_from(self, *categories: LabelCategory) -> list[Transaction]:
        sources = self.addresses_with(*categories)
        return [tx for tx in self.member_transactions() if tx.input_addresses & sources]


@dataclass
class RuleResult:
    rule: str
    title: str
    fired: bool
    points: float
    weight: int
    explanation: str
    evidence: list[str] = field(default_factory=list)          # transaction hashes
    related_addresses: list[str] = field(default_factory=list)  # e.g. the mixer / sanctioned address

    def as_dict(self) -> dict:
        return {"rule": self.rule, "title": self.title, "fired": self.fired, "points": round(self.points, 2),
                "weight": self.weight, "explanation": self.explanation, "evidence": self.evidence,
                "related_addresses": self.related_addresses}


def unique(items: Iterable[str]) -> list[str]:
    seen: dict[str, None] = {}
    for i in items:
        seen.setdefault(i, None)
    return list(seen)
