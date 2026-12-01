"""Domain layer: address validation, clustering heuristics, risk rules, scoring and report integrity."""
import pytest

from app.domain.address import InvalidAddress, detect_chain, normalize
from app.domain.clustering import ChangeAddressHeuristic, DepositAddressHeuristic, MultiInputHeuristic
from app.domain.models import Chain, Cluster, Label, LabelCategory, Transaction, Transfer
from app.domain.pipeline import ScreeningContext, ScreeningPipeline
from app.domain.report import report_hash, risk_level
from app.domain.rules import RULES, RiskRule, RuleFactory
from app.infrastructure.adapters.demo import DemoDatasetAdapter
from tests.helpers import ROOT, SCENARIOS, MemoryLabels

DATA = str(ROOT / "data" / "demo_dataset.json")
RULES_CFG = RuleFactory.from_file(ROOT / "rules.yaml")


def screen(key, hops=3, rules=None):
    s = SCENARIOS[key]
    chain = Chain(s["chain"])
    pipe = ScreeningPipeline.standard(DemoDatasetAdapter(chain, DATA), MemoryLabels(), rules or RULES_CFG)
    return pipe.run(ScreeningContext(s["address"], chain, max_hops=hops)).report


def fired(report):
    return {r["rule"] for r in report["rules"] if r["fired"]}


# ---------------------------------------------------------------- address validation (security scenario)
@pytest.mark.parametrize("addr,chain", [
    ("0x910Cbd523D972eb0a6f4cAe4618aD62622b39DbF", Chain.ETHEREUM),
    ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", Chain.BITCOIN),
    ("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy", Chain.BITCOIN),
    ("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", Chain.BITCOIN),
])
def test_valid_addresses_are_detected(addr, chain):
    assert detect_chain(addr) is chain


@pytest.mark.parametrize("addr", ["", "0x123", "hello", "0x910cbd523d972eb0a6f4cae4618ad62622b39dbz",
                                  "bc1-not-valid", "'; DROP TABLE reports;--", "1" * 60])
def test_invalid_addresses_are_rejected(addr):
    with pytest.raises(InvalidAddress):
        detect_chain(addr)


def test_ethereum_addresses_are_normalised_to_lowercase():
    assert normalize("0x910Cbd523D972eb0a6f4cAe4618aD62622b39DbF")[0] == "0x910cbd523d972eb0a6f4cae4618ad62622b39dbf"


def test_chain_mismatch_is_rejected():
    with pytest.raises(InvalidAddress):
        normalize("0x910cbd523d972eb0a6f4cae4618ad62622b39dbf", Chain.BITCOIN)


# ---------------------------------------------------------------- scenarios end to end through the pipeline
@pytest.mark.parametrize("key", sorted(SCENARIOS))
def test_every_demo_scenario_gets_its_expected_level(key):
    assert screen(key)["level"] == SCENARIOS[key]["expected_level"]


def test_mixer_rule_explains_with_evidence():
    r = screen("eth_mixer")
    mixer = next(x for x in r["rules"] if x["rule"] == "mixer_exposure")
    assert mixer["fired"] and mixer["evidence"] and "Tornado Cash" in mixer["explanation"]


def test_explainability_every_point_is_traceable_to_a_rule_with_evidence():
    """Quality scenario 'Explainability': 100% of score points traceable to a rule and transactions."""
    for key in SCENARIOS:
        r = screen(key)
        points = sum(x["points"] for x in r["rules"] if x["fired"])
        if r["score"] < 100:
            assert round(points, 1) == pytest.approx(r["score"], abs=0.11)
        for x in r["rules"]:
            if x["fired"] and x["rule"] != "sanctions_proximity":
                assert x["evidence"], (key, x["rule"])


def test_sanctioned_address_is_always_100():
    r = screen("eth_sanctioned")
    assert r["score"] == 100 and r["level"] == "critical"


def test_sanctions_points_decay_with_distance():
    near = next(x for x in screen("eth_sanctions")["rules"] if x["rule"] == "sanctions_proximity")
    assert near["fired"] and near["points"] == 25  # 2 hops -> 50 * 0.5
    assert "2 hops" in near["explanation"]


def test_hop_limit_is_respected():
    assert "sanctions_proximity" not in fired(screen("eth_sanctions", hops=1))


def test_peel_chain_and_illicit_source_detected():
    assert {"peel_chain", "illicit_counterparty"} <= fired(screen("btc_peel"))


def test_clean_wallets_score_zero():
    assert screen("eth_clean")["score"] == 0 and screen("btc_clean")["score"] == 0


def test_graph_contains_seed_and_labelled_nodes():
    g = screen("eth_mixer")["graph"]
    seed = [n for n in g["nodes"] if n["is_seed"]]
    assert len(seed) == 1 and any(n["category"] == "mixer" for n in g["nodes"]) and g["edges"]


# ---------------------------------------------------------------- clustering heuristics
def _tx(h, ins, outs, t=0, chain=Chain.BITCOIN):
    return Transaction(h, chain, t, tuple(Transfer(a, v) for a, v in ins), tuple(Transfer(a, v) for a, v in outs))


def test_multi_input_heuristic_merges_co_spent_inputs():
    txs = [_tx("t1", [("a", 1), ("b", 1), ("c", 1)], [("x", 3)])]
    assert MultiInputHeuristic().expand({"a"}, txs, lambda a: None) == {"b", "c"}


def test_multi_input_never_merges_through_a_mixer():
    mixer = Label("m", Chain.BITCOIN, "CoinJoin", LabelCategory.MIXER)
    txs = [_tx("t1", [("a", 1), ("m", 1), ("z", 1)], [("x", 3)])]
    assert MultiInputHeuristic().expand({"a"}, txs, {"m": mixer}.get) == set()


def test_change_heuristic_picks_the_only_fresh_output():
    txs = [_tx("t0", [("p", 1)], [("shop", 1)], t=1), _tx("t1", [("a", 2)], [("shop", 1), ("new", 0.9)], t=5)]
    assert ChangeAddressHeuristic().expand({"a"}, txs, lambda a: None) == {"new"}


def test_change_heuristic_abstains_when_ambiguous():
    txs = [_tx("t1", [("a", 2)], [("new1", 1), ("new2", 0.9)], t=5)]
    assert ChangeAddressHeuristic().expand({"a"}, txs, lambda a: None) == set()


def test_deposit_address_heuristic_links_wallets_sharing_a_deposit_address():
    ex = Label("ex", Chain.ETHEREUM, "Exchange", LabelCategory.EXCHANGE)
    e = Chain.ETHEREUM
    txs = [_tx("1", [("w1", 1)], [("dep", 1)], chain=e), _tx("2", [("w2", 2)], [("dep", 2)], chain=e),
           _tx("3", [("dep", 3)], [("ex", 3)], chain=e)]
    assert DepositAddressHeuristic().expand({"w1"}, txs, {"ex": ex}.get) == {"w2"}


def test_demo_clustering_results():
    assert screen("btc_cluster")["cluster"]["size"] == 4      # three co-spent inputs + change
    assert screen("eth_clean")["cluster"]["size"] == 2        # second wallet via the deposit address


# ---------------------------------------------------------------- modifiability: rules come from configuration
def test_rules_are_built_from_configuration():
    assert {r.name for r in RULES_CFG} == set(RULES)


def test_disabled_rule_is_not_evaluated():
    rules = RuleFactory.from_config({"rules": {"mixer_exposure": {"enabled": False}, "peel_chain": {}}})
    assert [r.name for r in rules] == ["peel_chain"]


def test_unknown_rule_in_config_is_an_error():
    with pytest.raises(ValueError):
        RuleFactory.from_config({"rules": {"does_not_exist": {}}})


def test_a_new_rule_plugs_in_without_touching_the_pipeline():
    class AlwaysTen(RiskRule):
        name, title, default_weight = "always_ten", "Test rule", 10

        def evaluate(self, cluster: Cluster):
            return self.result(True, 10, "test", evidence=["x"])

    r = screen("eth_clean", rules=RULES_CFG + [AlwaysTen()])
    assert r["score"] == 10 and "always_ten" in fired(r)


# ---------------------------------------------------------------- scoring and integrity
@pytest.mark.parametrize("score,level", [(0, "low"), (24.9, "low"), (25, "medium"), (50, "high"), (75, "critical"), (100, "critical")])
def test_risk_levels(score, level):
    assert risk_level(score) == level


def test_report_hash_is_stable_and_detects_any_change():
    r = screen("eth_mixer")
    h = report_hash(r)
    assert len(h) == 64 and h == report_hash(dict(r))
    assert report_hash({**r, "id": "x", "anchor": {"tx": "y"}}) == h    # metadata is not hashed
    tampered = {**r, "score": r["score"] - 1}
    assert report_hash(tampered) != h
    tampered_rule = {**r, "rules": [dict(r["rules"][0], explanation="edited")] + r["rules"][1:]}
    assert report_hash(tampered_rule) != h
