"""Generate data/demo_dataset.json: synthetic, reproducible screening scenarios for offline demos and tests.

All addresses and transactions are invented (derived from a hash of a name), EXCEPT the labelled
public service addresses taken from data/labels.csv (e.g. Tornado Cash pools), which are real and public.
    python -m scripts.generate_demo_dataset
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
T0 = 1_761_955_200  # 2025-11-01 00:00 UTC
H, D = 3600, 86400


def h(name: str) -> bytes:
    return hashlib.sha256(name.encode()).digest()


def eth(name: str) -> str:
    return "0x" + h("eth:" + name).hex()[:40]


def btc(name: str) -> str:
    return "bc1q" + "".join(BECH32[b % 32] for b in h("btc:" + name)[:38])


def txid(chain: str, n: int) -> str:
    return ("0x" if chain == "ethereum" else "") + h(f"tx:{chain}:{n}").hex()


TXS: list[dict] = []
LABELS: list[dict] = []
SCENARIOS: list[dict] = []


def tx(chain: str, t: int, inputs: list[tuple[str, float]], outputs: list[tuple[str, float]]):
    TXS.append({"tx_hash": txid(chain, len(TXS)), "chain": chain, "timestamp": t,
                "inputs": [{"address": a, "value": v} for a, v in inputs],
                "outputs": [{"address": a, "value": v} for a, v in outputs]})


def label(address: str, chain: str, name: str, category: str):
    LABELS.append({"address": address, "chain": chain, "name": name, "category": category, "source": "demo dataset"})


def scenario(key: str, address: str, chain: str, title: str, description: str, expected: str):
    SCENARIOS.append({"key": key, "address": address, "chain": chain, "title": title,
                      "description": description, "expected_level": expected})


def eth_transfer(t, a, b, v):
    tx("ethereum", t, [(a, v)], [(b, v)])


# ---------------- shared Ethereum services
TORNADO_10 = "0x910cbd523d972eb0a6f4cae4618ad62622b39dbf"   # Tornado Cash 10 ETH pool (public, see labels.csv)
TORNADO_1 = "0x47ce0c6ed5b0ce3d3a51fdb1c52dc66a7c3c2936"    # Tornado Cash 1 ETH pool
EXCHANGE = eth("exchange-hot-wallet")
label(EXCHANGE, "ethereum", "Demo Exchange hot wallet", "exchange")
SANCTIONED = eth("sanctioned-entity")
label(SANCTIONED, "ethereum", "Sanctioned entity (demo)", "sanctioned")
EXPLOIT = eth("defi-exploiter")
label(EXPLOIT, "ethereum", "DeFi bridge exploiter (demo)", "hack")

# 1. clean Ethereum wallet: salary from the exchange, a few payments, deposits back to the exchange
alice, alice_dep, alice_2 = eth("alice"), eth("alice-deposit"), eth("alice-second-wallet")
eth_transfer(T0, EXCHANGE, alice, 3.2)
eth_transfer(T0 + 3 * D, alice, eth("coffee-shop"), 0.02)
eth_transfer(T0 + 5 * D, alice, eth("landlord"), 0.9)
eth_transfer(T0 + 9 * D, alice, alice_dep, 1.5)
eth_transfer(T0 + 9 * D + 2 * H, alice_2, alice_dep, 0.7)         # second wallet, same deposit address
eth_transfer(T0 + 9 * D + 3 * H, alice_dep, EXCHANGE, 2.2)         # deposit address forwards to the exchange
eth_transfer(T0 + 2 * D, EXCHANGE, alice_2, 1.0)
scenario("eth_clean", alice, "ethereum", "Everyday wallet",
         "Salary from an exchange, small payments, deposits back to the exchange. Shows the deposit-address "
         "clustering heuristic (a second wallet uses the same exchange deposit address).", "low")

# 2. mixer-funded wallet: withdraws from Tornado Cash and passes the funds on within minutes
bob = eth("bob-mixer-user")
for i, (pool, v) in enumerate([(TORNADO_10, 10.0), (TORNADO_10, 10.0), (TORNADO_1, 1.0), (TORNADO_1, 1.0)]):
    eth_transfer(T0 + 10 * D + i * 40 * 60, pool, bob, v)
eth_transfer(T0 + 10 * D + 5 * H, EXCHANGE, bob, 2.0)
for i in range(3):
    eth_transfer(T0 + 10 * D + (i + 1) * 50 * 60 + 600, bob, eth(f"bob-out-{i}"), 6.9)
eth_transfer(T0 + 10 * D + 6 * H, bob, EXCHANGE, 3.2)
scenario("eth_mixer", bob, "ethereum", "Mixer withdrawals",
         "Receives 22 ETH from Tornado Cash pools and forwards almost all of it within the hour.", "high")

# 3. two hops from a sanctioned address
mid, carol = eth("intermediary"), eth("carol")
eth_transfer(T0 + 12 * D, SANCTIONED, mid, 40.0)
eth_transfer(T0 + 12 * D + 3 * H, mid, carol, 12.0)
eth_transfer(T0 + 12 * D + 4 * H, mid, eth("other-recipient"), 27.9)
eth_transfer(T0 + 14 * D, EXCHANGE, carol, 5.0)
eth_transfer(T0 + 20 * D, carol, eth("car-dealer"), 4.0)
scenario("eth_sanctions", carol, "ethereum", "Sanctions proximity",
         "Received funds from an intermediary that was paid directly by a sanctioned entity (2 hops).", "medium")

# 4. receives proceeds of a DeFi exploit and moves them on to a mixer
dave = eth("dave-hacker-mule")
eth_transfer(T0 + 15 * D, EXPLOIT, dave, 120.0)
eth_transfer(T0 + 15 * D + 20 * 60, dave, TORNADO_10, 10.0)
eth_transfer(T0 + 15 * D + 25 * 60, dave, TORNADO_10, 10.0)
eth_transfer(T0 + 15 * D + 30 * 60, dave, eth("dave-out"), 99.5)
eth_transfer(T0 + 13 * D, SANCTIONED, EXPLOIT, 1.0)  # the exploiter is itself linked to the sanctioned entity
scenario("eth_hack", dave, "ethereum", "Exploit proceeds",
         "Paid directly by a DeFi exploiter, then sends funds to Tornado Cash and onwards within 30 minutes.",
         "critical")

# 5. the sanctioned address itself
scenario("eth_sanctioned", SANCTIONED, "ethereum", "Sanctioned address",
         "An address on a sanctions list: always scored 100 (critical).", "critical")

# ---------------- Bitcoin
DARKNET = btc("darknet-market")
label(DARKNET, "bitcoin", "Darknet market (demo)", "darknet")
BTC_EXCHANGE = btc("btc-exchange")
label(BTC_EXCHANGE, "bitcoin", "Demo Exchange (BTC)", "exchange")
COINJOIN = btc("coinjoin-coordinator")
label(COINJOIN, "bitcoin", "CoinJoin mixer (demo)", "mixer")

# 6. peel chain: 2 BTC peeled in small payments through fresh addresses
erin = btc("erin-peel-start")
tx("bitcoin", T0 + 3 * D, [(DARKNET, 2.5)], [(erin, 2.0), (btc("darknet-change"), 0.4999)])
prev, amount = erin, 2.0
for i in range(5):
    nxt = btc(f"erin-peel-{i}")
    pay = round(0.05 + 0.01 * i, 4)
    tx("bitcoin", T0 + 3 * D + (i + 1) * 2 * H, [(prev, amount)], [(btc(f"peel-payee-{i}"), pay), (nxt, round(amount - pay - 0.0001, 4))])
    prev, amount = nxt, round(amount - pay - 0.0001, 4)
scenario("btc_peel", erin, "bitcoin", "Peel chain",
         "Darknet-market funds, then a chain of 5 small 'peeled' payments, each time moving the rest to a fresh address.",
         "high")

# 7. multi-input + change clustering: one wallet with three addresses; one of them was paid via CoinJoin
f1, f2, f3, frank_change = btc("frank-1"), btc("frank-2"), btc("frank-3"), btc("frank-change")
tx("bitcoin", T0 + 1 * D, [(BTC_EXCHANGE, 1.4)], [(f1, 0.6), (btc("other-exchange-user"), 0.7999)])
tx("bitcoin", T0 + 2 * D, [(COINJOIN, 0.9)], [(f2, 0.45), (btc("coinjoin-peer"), 0.4499)])
tx("bitcoin", T0 + 2 * D + H, [(btc("friend"), 0.3)], [(f3, 0.25), (btc("friend-change"), 0.0499)])
tx("bitcoin", T0, [(btc("bike-customer"), 0.3)], [(btc("bike-shop"), 0.2), (btc("bike-customer-change"), 0.0999)])
tx("bitcoin", T0 + 6 * D, [(f1, 0.6), (f2, 0.45), (f3, 0.25)], [(btc("bike-shop"), 0.8), (frank_change, 0.4998)])
tx("bitcoin", T0 + 9 * D, [(frank_change, 0.4998)], [(BTC_EXCHANGE, 0.4997)])
scenario("btc_cluster", f1, "bitcoin", "Wallet clustering",
         "Three addresses spent together in one transaction (multi-input heuristic) plus a fresh change address; "
         "part of the wallet's funds came from a CoinJoin.", "medium")

# 8. clean bitcoin wallet
gina = btc("gina")
tx("bitcoin", T0 + 4 * D, [(BTC_EXCHANGE, 0.5)], [(gina, 0.2), (btc("exchange-change-2"), 0.2999)])
tx("bitcoin", T0 + 30 * D, [(gina, 0.2)], [(btc("gina-savings"), 0.1999)])
scenario("btc_clean", gina, "bitcoin", "Savings wallet",
         "Bought on an exchange and moved to cold storage.", "low")


if __name__ == "__main__":
    out = ROOT / "data" / "demo_dataset.json"
    out.write_text(json.dumps({"description": "Synthetic ChainTrace demo data - all addresses invented except "
                                              "public service labels from labels.csv.",
                               "scenarios": SCENARIOS, "labels": LABELS, "transactions": TXS}, indent=1))
    print(f"wrote {out} ({len(TXS)} transactions, {len(SCENARIOS)} scenarios)")
