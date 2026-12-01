"""Integrity scenario: reports anchored on a real EVM (in-process py-evm chain) with the compiled contract,
and the RQ queue + worker + event flow (fakeredis)."""
import json

import pytest
from sqlalchemy import update
from web3 import EthereumTesterProvider, Web3

from app.api.main import create_app
from app.application.service import Container, ScreeningService, register_subscribers
from app.config import Settings
from app.infrastructure.anchor import AnchorClient
from app.infrastructure.db import ReportRow
from tests.helpers import ROOT, SCENARIOS

ARTIFACT = json.loads((ROOT / "tests" / "fixtures" / "ReportRegistry.json").read_text())


def settings(**kw):
    base = dict(database_url="sqlite://", queue_mode="inline", data_source="demo", eth_rpc_url="",
                rules_file=str(ROOT / "rules.yaml"), labels_file=str(ROOT / "data/labels.csv"),
                demo_dataset=str(ROOT / "data/demo_dataset.json"))
    return Settings(**{**base, **kw})


@pytest.fixture()
def chain():
    w3 = Web3(EthereumTesterProvider())
    owner = w3.eth.accounts[0]
    Registry = w3.eth.contract(abi=ARTIFACT["abi"], bytecode=ARTIFACT["bytecode"])
    receipt = w3.eth.wait_for_transaction_receipt(Registry.constructor(owner).transact({"from": owner}))
    return w3, receipt.contractAddress


@pytest.fixture()
def anchored_app(chain):
    w3, address = chain
    c = Container(settings(), anchor=AnchorClient(w3, address))
    from fastapi.testclient import TestClient
    with TestClient(create_app(c)) as client:
        yield client, c, w3, address


def screen(client, key):
    r = client.post("/api/screenings", json={"address": SCENARIOS[key]["address"]})
    job = client.get(f"/api/screenings/{r.json()['id']}").json()
    return client.get(f"/api/reports/{job['report_id']}").json()


def test_report_hash_is_anchored_on_chain(anchored_app):
    client, c, w3, address = anchored_app
    rep = screen(client, "eth_mixer")
    assert rep["anchor"]["status"] == "anchored" and rep["anchor"]["tx_hash"]
    onchain = c.anchor.get(rep["id"])
    assert onchain.report_hash == rep["hash"]


def test_verify_untouched_report_is_valid(anchored_app):
    client, *_ = anchored_app
    rep = screen(client, "btc_peel")
    v = client.post(f"/api/reports/{rep['id']}/verify").json()
    assert v["status"] == "valid" and v["onchain_hash"] == v["computed_hash"]


def test_tampering_with_the_database_is_detected(anchored_app):
    """Quality scenario 'Integrity': 100% of modifications detected."""
    client, c, *_ = anchored_app
    rep = screen(client, "eth_hack")
    for change in (lambda b: {**b, "score": 5.0, "level": "low"},
                   lambda b: {**b, "rules": b["rules"][1:]},
                   lambda b: {**b, "address": "0x" + "00" * 20}):
        with c.db.session() as s, s.begin():
            row = s.get(ReportRow, rep["id"])
            original = row.body
            s.execute(update(ReportRow).where(ReportRow.id == rep["id"]).values(body=change(original)))
        v = client.post(f"/api/reports/{rep['id']}/verify").json()
        assert v["status"] == "tampered", change
        with c.db.session() as s, s.begin():
            s.execute(update(ReportRow).where(ReportRow.id == rep["id"]).values(body=original))
    assert client.post(f"/api/reports/{rep['id']}/verify").json()["status"] == "valid"


def test_only_the_owner_can_anchor(chain):
    w3, address = chain
    stranger = AnchorClient(w3, address)
    fn = stranger.contract.functions.anchor(b"\x01" * 32, b"\x02" * 32)
    with pytest.raises(Exception) as err:
        fn.transact({"from": w3.eth.accounts[1]})
    # reverted with OwnableUnauthorizedAccount(address), selector 0x118cdaa7
    assert "\\x11\\x8c\\xda\\xa7" in str(err.value)
    assert stranger.get("01" * 16) is None   # nothing was written


def test_anchoring_is_idempotent(anchored_app):
    client, c, *_ = anchored_app
    rep = screen(client, "eth_clean")
    svc = client.app.state.service
    svc.anchor_report(rep["id"])        # second attempt (e.g. a retried job) must not fail
    assert client.get(f"/api/reports/{rep['id']}").json()["anchor"]["status"] == "anchored"


def test_queue_worker_and_events(chain):
    """Event-driven flow: API enqueues -> worker runs pipeline -> ScreeningCompleted -> ReportAnchorer
    enqueues an anchoring job -> anchored. Uses RQ with fakeredis in synchronous mode."""
    import fakeredis
    from rq import Queue
    import app.worker as worker

    w3, address = chain
    redis = fakeredis.FakeStrictRedis()
    q = Queue("screenings", connection=redis, is_async=False)
    c = Container(settings(), redis=redis, queue=q, anchor=AnchorClient(w3, address))
    svc = ScreeningService(c)
    register_subscribers(c, svc, enqueue_anchor=lambda rid: q.enqueue("app.worker.anchor_report_job", rid))
    worker._service.cache_clear()
    worker._service = lambda: svc          # the worker functions use this service
    pubsub = redis.pubsub()
    pubsub.subscribe("chaintrace.events")
    job = svc.submit(SCENARIOS["eth_sanctions"]["address"])
    job = svc.get_job(job.id)
    assert job.status == "done"
    row = c.reports.get(job.report_id)
    assert row.anchor_status == "anchored"
    messages = [json.loads(m["data"]) for m in iter(lambda: pubsub.get_message(timeout=0.1), None) if m["type"] == "message"]
    assert {m["type"] for m in messages} >= {"ScreeningCompleted", "ReportAnchored"}
