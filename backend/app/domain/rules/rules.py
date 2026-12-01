"""Concrete risk rules (Strategy pattern). Each returns the points it adds and the evidence behind them."""
from __future__ import annotations

from statistics import median

import networkx as nx

from app.domain.models import ILLICIT, Cluster, LabelCategory, unique
from app.domain.rules.base import RiskRule


class MixerExposureRule(RiskRule):
    """Funds received from, or sent to, a mixing service (e.g. Tornado Cash, CoinJoin coordinators)."""
    name, title, default_weight = "mixer_exposure", "Mixer exposure", 40

    def evaluate(self, cluster: Cluster):
        threshold = self.param("threshold", 0.10)
        saturation = self.param("saturation", 0.5)       # at 50% of the flow the rule gives its full weight
        mixers_all = cluster.addresses_with(LabelCategory.MIXER)
        share_in = cluster.share_of_inflow_from(LabelCategory.MIXER)
        txs_in = cluster.tx_from(LabelCategory.MIXER)
        out_total = cluster.outflow()
        txs_out = [tx for tx in cluster.member_transactions()
                   if tx.input_addresses & cluster.members and tx.output_addresses & mixers_all]
        share_out = min(1.0, sum(tx.value_to(mixers_all) for tx in txs_out) / out_total) if out_total else 0.0
        share = max(share_in, share_out)
        mixers = unique(a for tx in txs_in + txs_out for a in tx.input_addresses | tx.output_addresses if a in mixers_all)
        names = ", ".join(sorted({cluster.labels[m].name for m in mixers})) or "mixers"
        parts = []
        if txs_in:
            parts.append(f"{share_in:.0%} of the funds received came directly from {names}")
        if txs_out:
            parts.append(f"{share_out:.0%} of the funds sent went to {names}")
        return self.result(
            share > threshold, self.weight * min(1.0, share / saturation),
            ("; ".join(parts) + ".") if parts else "No funds received from or sent to known mixers.",
            evidence=[t.tx_hash for t in txs_in + txs_out], related=mixers)


class SanctionsProximityRule(RiskRule):
    """Distance (in transaction hops) to a sanctioned address. Being sanctioned itself = maximum risk."""
    name, title, default_weight = "sanctions_proximity", "Sanctions proximity", 50

    def evaluate(self, cluster: Cluster):
        sanctioned = cluster.addresses_with(LabelCategory.SANCTIONED)
        hit = sanctioned & cluster.members
        if hit:
            return self.result(True, self.weight,
                               "The address itself (or its cluster) is on a sanctions list.",
                               related=sorted(hit))
        max_hops = self.param("max_hops", 3)
        decay = self.param("decay", 0.5)
        # undirected transaction graph (NetworkX); a virtual source joins the whole cluster
        g = nx.Graph()
        for tx in cluster.transactions:
            for i in tx.input_addresses:
                for o in tx.output_addresses:
                    if i != o:
                        g.add_edge(i, o)
        g.add_edges_from(("__cluster__", m) for m in cluster.members)
        paths = nx.single_source_shortest_path(g, "__cluster__", cutoff=max_hops + 1)
        reachable = [(len(p) - 2, a) for a, p in paths.items() if a in sanctioned]
        if not reachable:
            return self.result(False, 0, f"No sanctioned address within {max_hops} hops.")
        hops, target = min(reachable)
        path = paths[target][1:]                       # cluster member ... sanctioned address
        evidence = [tx.tx_hash for tx in cluster.transactions
                    if any(tx.involves(a) and tx.involves(b) for a, b in zip(path, path[1:]))]
        label = cluster.labels[target].name
        return self.result(True, self.weight * decay ** (hops - 1),
                           f"{hops} hop{'s' if hops > 1 else ''} away from sanctioned address {label}.",
                           evidence=evidence, related=[target])


class IllicitCounterpartyRule(RiskRule):
    """Direct transactions with addresses labelled as hacks, scams or darknet markets."""
    name, title, default_weight = "illicit_counterparty", "Illicit counterparties", 30

    def evaluate(self, cluster: Cluster):
        bad = cluster.addresses_with(*ILLICIT) - cluster.members
        txs = [tx for tx in cluster.member_transactions() if (tx.input_addresses | tx.output_addresses) & bad]
        if not txs:
            return self.result(False, 0, "No direct transactions with hack, scam or darknet addresses.")
        involved = unique(a for tx in txs for a in (tx.input_addresses | tx.output_addresses) if a in bad)
        names = ", ".join(sorted({f"{cluster.labels[a].name} ({cluster.labels[a].category.value})" for a in involved}))
        value = sum(tx.value_to(cluster.members) + tx.value_from(cluster.members) for tx in txs)
        # at least half the weight for any direct contact, full weight when it is most of the money received
        share = cluster.share_of_inflow_from(*ILLICIT)
        points = self.weight * max(0.5, min(1.0, share / 0.5))
        return self.result(True, points,
                           f"{len(txs)} transaction(s) worth {value:,.4f} {cluster.chain.unit} with {names}.",
                           evidence=[t.tx_hash for t in txs], related=involved)


class PeelChainRule(RiskRule):
    """Peel chain: funds hop through a series of fresh addresses, 'peeling off' a small payment at each step.
    A classic pattern for cashing out stolen or laundered coins in small amounts."""
    name, title, default_weight = "peel_chain", "Peel chain", 25

    def evaluate(self, cluster: Cluster):
        min_len = self.param("min_length", 3)
        small = self.param("small_share", 0.2)
        by_input: dict[str, list] = {}
        for tx in cluster.transactions:
            for a in tx.input_addresses:
                by_input.setdefault(a, []).append(tx)
        best: list = []
        for start in cluster.members:
            chain, addr, seen = [], start, set()
            while addr not in seen:
                seen.add(addr)
                spends = [t for t in by_input.get(addr, []) if len(t.outputs) == 2]
                if len(spends) != 1:
                    break
                tx = spends[0]
                outs = sorted(tx.outputs, key=lambda o: o.value)
                total = sum(o.value for o in outs)
                if total <= 0 or outs[0].value > small * total:
                    break
                chain.append(tx)
                addr = outs[1].address  # follow the large "change" output
            if len(chain) > len(best):
                best = chain
        fired = len(best) >= min_len
        return self.result(
            fired, self.weight * min(1.0, len(best) / min_len),
            f"Funds follow a peel chain of {len(best)} consecutive small payments." if fired
            else "No peel-chain pattern found.",
            evidence=[t.tx_hash for t in best])


class FastPassThroughRule(RiskRule):
    """Funds are forwarded almost entirely and almost immediately (a 'pass-through' or money-mule wallet)."""
    name, title, default_weight = "fast_pass_through", "Fast pass-through", 15

    def evaluate(self, cluster: Cluster):
        window = self.param("max_median_seconds", 3600)
        min_ratio = self.param("min_forward_ratio", 0.9)
        inflow, outflow = cluster.inflow(), cluster.outflow()
        if inflow <= 0:
            return self.result(False, 0, "No incoming funds to analyse.")
        ins = sorted((tx.timestamp, tx) for tx in cluster.member_transactions() if not tx.input_addresses & cluster.members)
        outs = sorted((tx.timestamp, tx) for tx in cluster.member_transactions() if tx.input_addresses & cluster.members)
        delays = []
        for t_in, _ in ins:
            later = [t for t, _ in outs if t >= t_in]
            if later:
                delays.append(later[0] - t_in)
        ratio = outflow / inflow
        med = median(delays) if delays else None
        fired = ratio >= min_ratio and med is not None and med <= window
        when = f"{med / 60:.0f} minutes" if med is not None else "n/a"
        return self.result(
            fired, self.weight,
            f"{ratio:.0%} of incoming funds were sent on, typically within {when}." if fired
            else f"{min(ratio, 9.99):.0%} of incoming funds forwarded (median delay {when}).",
            evidence=[tx.tx_hash for _, tx in (ins + outs)][:20] if fired else [])


RULES = {cls.name: cls for cls in (MixerExposureRule, SanctionsProximityRule, IllicitCounterpartyRule,
                                   PeelChainRule, FastPassThroughRule)}
