"""RiskReportBuilder (Builder pattern) and tamper-evident hashing of reports."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from app.domain.models import Chain, Cluster, LabelCategory, RuleResult

REPORT_VERSION = "1.0"
LEVELS = [(75, "critical"), (50, "high"), (25, "medium"), (0, "low")]


def risk_level(score: float) -> str:
    return next(level for limit, level in LEVELS if score >= limit)


class RiskReportBuilder:
    """Assembles a report step by step: subject, score, fired rules with evidence, cluster, fund-flow graph."""

    def __init__(self):
        self._r: dict = {"version": REPORT_VERSION}

    def for_address(self, address: str, chain: Chain, max_hops: int, data_source: str) -> "RiskReportBuilder":
        self._r.update(address=address, chain=chain.value, max_hops=max_hops, data_source=data_source)
        return self

    def with_results(self, results: list[RuleResult], cluster: Cluster) -> "RiskReportBuilder":
        score = sum(r.points for r in results if r.fired)
        if cluster.addresses_with(LabelCategory.SANCTIONED) & cluster.members:
            score = 100.0  # a sanctioned entity is always critical, whatever the other rules say
        score = round(min(100.0, score), 1)
        self._r.update(score=score, level=risk_level(score),
                       rules=[r.as_dict() for r in sorted(results, key=lambda r: (-r.points, r.rule))])
        return self

    def with_cluster(self, cluster: Cluster) -> "RiskReportBuilder":
        self._r["cluster"] = {
            "size": len(cluster.members),
            "members": sorted(cluster.members)[:200],
            "heuristics": cluster.heuristics,
            "inflow": round(cluster.inflow(), 8),
            "outflow": round(cluster.outflow(), 8),
            "unit": cluster.chain.unit,
        }
        self._r["stats"] = {
            "transactions": len(cluster.transactions),
            "addresses": len(cluster.hops),
            "labelled_addresses": len(cluster.labels),
        }
        return self

    def with_graph(self, cluster: Cluster, max_edges: int = 300) -> "RiskReportBuilder":
        """Fund-flow graph: one edge per (sender, receiver, transaction)."""
        nodes: dict[str, dict] = {}
        edges: list[dict] = []
        for tx in sorted(cluster.transactions, key=lambda t: t.timestamp):
            for i in tx.inputs:
                for o in tx.outputs:
                    if i.address == o.address or len(edges) >= max_edges:
                        continue
                    share = i.value / tx.total_in if tx.total_in else 0
                    edges.append({"source": i.address, "target": o.address, "tx_hash": tx.tx_hash,
                                  "value": round(o.value * share if len(tx.inputs) > 1 else o.value, 8),
                                  "timestamp": tx.timestamp})
                    for a in (i.address, o.address):
                        if a not in nodes:
                            lab = cluster.labels.get(a)
                            nodes[a] = {"id": a, "hop": cluster.hops.get(a), "in_cluster": a in cluster.members,
                                        "is_seed": a == cluster.seed,
                                        "label": lab.name if lab else None,
                                        "category": lab.category.value if lab else None}
        self._r["graph"] = {"nodes": list(nodes.values()), "edges": edges, "truncated": len(edges) >= max_edges}
        return self

    def build(self) -> dict:
        self._r["generated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        missing = {"address", "score", "rules", "cluster", "graph"} - self._r.keys()
        if missing:
            raise ValueError(f"Report is incomplete, missing: {sorted(missing)}")
        return self._r


# fields that are added after the report is sealed and are therefore not part of the hash
UNHASHED = {"id", "hash", "anchor"}


def canonical_json(report: dict) -> bytes:
    body = {k: v for k, v in report.items() if k not in UNHASHED}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def report_hash(report: dict) -> str:
    """SHA-256 of the canonical JSON of the report (hex, 64 chars). Any change to the content changes it."""
    return hashlib.sha256(canonical_json(report)).hexdigest()
