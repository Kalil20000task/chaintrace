"""Adapters for the public APIs (Etherscan, Esplora): parsing, pagination, retries with back-off.
Uses httpx.MockTransport - no network."""
import httpx
import pytest

from app.domain.models import Chain
from app.infrastructure.adapters.base import DataSourceError
from app.infrastructure.adapters.esplora import EsploraAdapter
from app.infrastructure.adapters.etherscan import EtherscanAdapter

A = "0x" + "ab" * 20
B = "0x" + "cd" * 20


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_etherscan_maps_transfers_and_skips_failed_ones():
    def handler(req):
        assert req.url.params["address"] == A and req.url.params["chainid"] == "1"
        return httpx.Response(200, json={"status": "1", "message": "OK", "result": [
            {"hash": "0x1", "from": A.upper().replace("0X", "0x"), "to": B, "value": str(2 * 10**18),
             "timeStamp": "1700000000", "blockNumber": "1", "isError": "0"},
            {"hash": "0x2", "from": A, "to": B, "value": "5", "timeStamp": "1700000001", "blockNumber": "2", "isError": "1"},
            {"hash": "0x3", "from": A, "to": "", "value": "0", "timeStamp": "1700000002", "blockNumber": "3", "isError": "0"},
        ]})
    txs = EtherscanAdapter("key", client=client(handler)).get_transactions(A, 100)
    assert len(txs) == 1 and txs[0].chain is Chain.ETHEREUM
    assert txs[0].inputs[0].address == A and txs[0].outputs[0].value == 2.0


def test_etherscan_without_key_is_a_clear_error():
    with pytest.raises(DataSourceError, match="ETHERSCAN_API_KEY"):
        EtherscanAdapter("")


def test_etherscan_no_transactions():
    h = lambda req: httpx.Response(200, json={"status": "0", "message": "No transactions found", "result": []})
    assert EtherscanAdapter("k", client=client(h)).get_transactions(A, 10) == []


def test_retries_with_backoff_then_succeeds():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json={"status": "0", "message": "No transactions found", "result": []})
    assert EtherscanAdapter("k", client=client(handler), backoff=0).get_transactions(A, 10) == []
    assert calls["n"] == 3


def test_gives_up_after_max_retries():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(503)
    with pytest.raises(DataSourceError, match="after 3 retries"):
        EsploraAdapter(client=client(handler), backoff=0, max_retries=3).get_transactions("bc1qxyz", 10)
    assert calls["n"] == 4  # first try + 3 retries


def test_client_errors_are_not_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(400, text="bad address")
    with pytest.raises(DataSourceError):
        EsploraAdapter(client=client(handler), backoff=0).get_transactions("bc1qxyz", 10)
    assert calls["n"] == 1


def test_esplora_parses_utxo_transactions_and_paginates():
    def tx(i):
        return {"txid": f"t{i}", "status": {"confirmed": True, "block_time": 1700000000 + i, "block_height": i},
                "vin": [{"prevout": {"scriptpubkey_address": "bc1qin", "value": 150_000_000}}],
                "vout": [{"scriptpubkey_address": "bc1qout", "value": 100_000_000},
                         {"scriptpubkey_address": "bc1qchange", "value": 49_990_000},
                         {"scriptpubkey_type": "op_return", "value": 0}]}
    pages = {"/api/address/bc1qin/txs": [tx(i) for i in range(25)],
             "/api/address/bc1qin/txs/chain/t24": [tx(i) for i in range(25, 30)]}
    h = lambda req: httpx.Response(200, json=pages[req.url.path])
    txs = EsploraAdapter(client=client(h)).get_transactions("bc1qin", 100)
    assert len(txs) == 30
    t = txs[0]
    assert t.inputs[0].value == 1.5 and [o.address for o in t.outputs] == ["bc1qout", "bc1qchange"]


def test_responses_are_cached():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(200, json=[])
    a = EsploraAdapter(client=client(handler))
    a.get_transactions("bc1qx", 10)
    a.get_transactions("bc1qx", 10)
    assert calls["n"] == 1
