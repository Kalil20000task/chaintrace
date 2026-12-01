"""Screening pipeline (pipe-and-filter). Each stage reads and enriches a ScreeningContext.

  1. FetchTransactions   (Adapter)      hop-limited tracing from the seed address
  2. ClusterAddresses    (heuristics)   group addresses controlled by the same entity
  3. AttributeLabels     (Repository)   attach known labels (mixers, sanctioned, exchanges, ...)
  4. EvaluateRules       (Strategy)     run every active RiskRule
  5. ScoreAndBuild       (Builder)      score + explainable report + fund-flow graph
Stage 6 (persist + publish ScreeningCompleted) is done by the application layer.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Protocol

from app.domain.clustering import build_cluster
from app.domain.models import Chain, Cluster, Label, LabelCategory, RuleResult, Transaction
from app.domain.report import RiskReportBuilder
from app.domain.rules import RiskRule


class TransactionSource(Protocol):
    name: str

    def get_transactions(self, address: str, limit: int) -> list[Transaction]: ...


class LabelSource(Protocol):
    def lookup(self, addresses: set[str], chain: Chain) -> dict[str, Label]: ...


@dataclass
class ScreeningContext:
    address: str
    chain: Chain
    max_hops: int = 2
    max_transactions: int = 1000
    transactions: list[Transaction] = field(default_factory=list)
    hops: dict[str, int] = field(default_factory=dict)
    labels: dict[str, Label] = field(default_factory=dict)
    cluster: Cluster | None = None
    results: list[RuleResult] = field(default_factory=list)
    report: dict | None = None
    progress: list[str] = field(default_factory=list)


class Stage(ABC):
    name: str

    @abstractmethod
    def process(self, ctx: ScreeningContext) -> ScreeningContext: ...


class FetchTransactions(Stage):
    name = "fetch"

    def __init__(self, source: TransactionSource, labels: LabelSource, per_address_limit: int = 200):
        self.source, self.labels, self.limit = source, labels, per_address_limit

    def process(self, ctx):
        seen_tx: dict[str, Transaction] = {}
        ctx.hops = {ctx.address: 0}
        frontier = [ctx.address]
        for hop in range(ctx.max_hops):
            next_frontier: list[str] = []
            # do not trace *through* big services: their counterparties are unrelated customers
            known = self.labels.lookup(set(frontier), ctx.chain)
            for addr in frontier:
                if hop > 0 and addr in known and known[addr].category in (LabelCategory.EXCHANGE, LabelCategory.MIXER):
                    continue
                if len(seen_tx) >= ctx.max_transactions:
                    break
                for tx in self.source.get_transactions(addr, self.limit):
                    if tx.tx_hash in seen_tx or len(seen_tx) >= ctx.max_transactions:
                        continue
                    seen_tx[tx.tx_hash] = tx
                    for a in tx.input_addresses | tx.output_addresses:
                        if a not in ctx.hops:
                            ctx.hops[a] = hop + 1
                            next_frontier.append(a)
            frontier = next_frontier
            if not frontier:
                break
        ctx.transactions = sorted(seen_tx.values(), key=lambda t: t.timestamp)
        ctx.progress.append(f"fetched {len(ctx.transactions)} transactions over {ctx.max_hops} hop(s)")
        return ctx


class ClusterAddresses(Stage):
    name = "cluster"

    def __init__(self, labels: LabelSource):
        self.labels = labels

    def process(self, ctx):
        all_addresses = set(ctx.hops)
        known = self.labels.lookup(all_addresses, ctx.chain)  # heuristics must not merge known services
        members, log = build_cluster(ctx.address, ctx.chain, ctx.transactions, known.get)
        ctx.cluster = Cluster(seed=ctx.address, chain=ctx.chain, members=members, transactions=ctx.transactions,
                              hops=ctx.hops, heuristics=log)
        ctx.progress.append(f"cluster of {len(members)} address(es)")
        return ctx


class AttributeLabels(Stage):
    name = "attribute"

    def __init__(self, labels: LabelSource):
        self.labels = labels

    def process(self, ctx):
        ctx.labels = self.labels.lookup(set(ctx.hops), ctx.chain)
        ctx.cluster.labels = ctx.labels
        ctx.progress.append(f"{len(ctx.labels)} labelled address(es)")
        return ctx


class EvaluateRules(Stage):
    name = "evaluate"

    def __init__(self, rules: list[RiskRule]):
        self.rules = rules

    def process(self, ctx):
        ctx.results = [rule.evaluate(ctx.cluster) for rule in self.rules]
        ctx.progress.append(f"{sum(r.fired for r in ctx.results)} of {len(ctx.results)} rules fired")
        return ctx


class ScoreAndBuild(Stage):
    name = "build"

    def __init__(self, data_source: str):
        self.data_source = data_source

    def process(self, ctx):
        ctx.report = (RiskReportBuilder()
                      .for_address(ctx.address, ctx.chain, ctx.max_hops, self.data_source)
                      .with_results(ctx.results, ctx.cluster)
                      .with_cluster(ctx.cluster)
                      .with_graph(ctx.cluster)
                      .build())
        return ctx


class ScreeningPipeline:
    def __init__(self, stages: list[Stage]):
        self.stages = stages

    @classmethod
    def standard(cls, source: TransactionSource, labels: LabelSource, rules: list[RiskRule]) -> "ScreeningPipeline":
        return cls([FetchTransactions(source, labels), ClusterAddresses(labels), AttributeLabels(labels),
                    EvaluateRules(rules), ScoreAndBuild(source.name)])

    def run(self, ctx: ScreeningContext, on_stage: Callable[[str], None] | None = None) -> ScreeningContext:
        for stage in self.stages:
            if on_stage:
                on_stage(stage.name)
            ctx = stage.process(ctx)
        return ctx
