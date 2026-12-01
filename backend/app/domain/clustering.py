"""Address clustering heuristics (chain-specific).

Bitcoin  - multi-input (common-input-ownership): all inputs of one transaction are controlled by one entity.
         - one-time change: in a 2-output payment, an output to an address never seen before is the change.
           (Meiklejohn et al., "A Fistful of Bitcoins", 2013/2016)
Ethereum - deposit-address reuse: exchange deposit addresses are created per customer and forward their funds
           to the exchange hot wallet; addresses that send to the same deposit address belong to the same
           customer. (Victor, "Address Clustering Heuristics for Ethereum", FC 2020)
Heuristics are conservative on purpose: a false merge would make the whole report misleading.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Callable

from app.domain.models import Chain, Label, LabelCategory, Transaction

LabelLookup = Callable[[str], Label | None]


class ClusteringHeuristic(ABC):
    name: str

    @abstractmethod
    def expand(self, members: set[str], txs: list[Transaction], labels: LabelLookup) -> set[str]:
        """Return addresses to add to the cluster."""


class MultiInputHeuristic(ClusteringHeuristic):
    name = "multi_input"

    def expand(self, members, txs, labels):
        added: set[str] = set()
        for tx in txs:
            ins = tx.input_addresses
            if ins & (members | added) and len(ins) > 1:
                # never merge known services (CoinJoin / exchange batching would cause huge false clusters)
                if any(labels(a) and labels(a).category in (LabelCategory.MIXER, LabelCategory.EXCHANGE) for a in ins):
                    continue
                added |= ins - members
        return added


class ChangeAddressHeuristic(ClusteringHeuristic):
    name = "one_time_change"

    def expand(self, members, txs, labels):
        first_seen: dict[str, int] = {}
        for tx in sorted(txs, key=lambda t: t.timestamp):
            for a in tx.input_addresses | tx.output_addresses:
                first_seen.setdefault(a, tx.timestamp)
        added: set[str] = set()
        for tx in txs:
            if not tx.input_addresses or not tx.input_addresses <= (members | added) or len(tx.outputs) != 2:
                continue
            outs = [o.address for o in tx.outputs]
            fresh = [a for a in outs if first_seen.get(a) == tx.timestamp and a not in tx.input_addresses
                     and not labels(a)]
            if len(fresh) == 1:  # exactly one brand-new output address -> it is the change
                added.add(fresh[0])
        return added - members


class DepositAddressHeuristic(ClusteringHeuristic):
    name = "deposit_address"

    def __init__(self, forward_ratio: float = 0.9):
        self.forward_ratio = forward_ratio

    def expand(self, members, txs, labels):
        received: dict[str, float] = defaultdict(float)
        to_exchange: dict[str, float] = defaultdict(float)
        senders: dict[str, set[str]] = defaultdict(set)
        for tx in txs:
            for o in tx.outputs:
                received[o.address] += o.value
                senders[o.address] |= tx.input_addresses
            for i in tx.inputs:
                if any((lab := labels(o.address)) and lab.category is LabelCategory.EXCHANGE for o in tx.outputs):
                    to_exchange[i.address] += tx.total_in
        added: set[str] = set()
        for dep, value in received.items():
            if value <= 0 or labels(dep) or to_exchange[dep] < self.forward_ratio * value:
                continue
            group = senders[dep]
            if group & members:            # the seed (or a member) uses this deposit address
                added |= group - members - {dep}
        return added


def heuristics_for(chain: Chain) -> list[ClusteringHeuristic]:
    """Factory method: the heuristics depend on the chain model (UTXO vs account)."""
    if chain is Chain.BITCOIN:
        return [MultiInputHeuristic(), ChangeAddressHeuristic()]
    return [DepositAddressHeuristic()]


def build_cluster(seed: str, chain: Chain, txs: list[Transaction], labels: LabelLookup,
                  max_size: int = 200) -> tuple[set[str], dict[str, list[str]]]:
    """Apply the heuristics until nothing changes (fixpoint). Returns members and what each heuristic added."""
    members = {seed}
    log: dict[str, list[str]] = defaultdict(list)
    changed = True
    while changed and len(members) < max_size:
        changed = False
        for h in heuristics_for(chain):
            new = h.expand(members, txs, labels) - members
            if new:
                new = set(sorted(new)[: max_size - len(members)])
                members |= new
                log[h.name].extend(sorted(new))
                changed = True
    return members, dict(log)
