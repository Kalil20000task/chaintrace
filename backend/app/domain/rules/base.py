"""Strategy interface for risk rules. Adding a rule = one new class + one entry in rules.yaml."""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.models import Cluster, RuleResult


class RiskRule(ABC):
    name: str = ""
    title: str = ""
    default_weight: int = 10

    def __init__(self, weight: int | None = None, **params):
        self.weight = int(weight if weight is not None else self.default_weight)
        self.params = params

    def param(self, key: str, default):
        return self.params.get(key, default)

    @abstractmethod
    def evaluate(self, cluster: Cluster) -> RuleResult: ...

    def result(self, fired: bool, points: float, explanation: str, evidence=(), related=()) -> RuleResult:
        return RuleResult(rule=self.name, title=self.title, fired=fired,
                          points=round(min(max(points, 0.0), float(self.weight)), 2) if fired else 0.0,
                          weight=self.weight, explanation=explanation, evidence=list(evidence)[:25],
                          related_addresses=list(related)[:10])
