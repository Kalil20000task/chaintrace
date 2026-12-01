"""API + application layer, end to end with the in-memory database and inline execution."""
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.application.service import Container
from app.config import Settings
from tests.helpers import ROOT, SCENARIOS


@pytest.fixture()
def client():
    s = Settings(database_url="sqlite://", queue_mode="inline", data_source="demo", eth_rpc_url="",
                 rules_file=str(ROOT / "rules.yaml"), labels_file=str(ROOT / "data/labels.csv"),
                 demo_dataset=str(ROOT / "data/demo_dataset.json"))
    with TestClient(create_app(Container(s))) as c:
        yield c


def screen(client, address, **kw):
    r = client.post("/api/screenings", json={"address": address, **kw})
    assert r.status_code == 202, r.text
    job = client.get(f"/api/screenings/{r.json()['id']}").json()   # inline mode: done after the request
    assert job["status"] == "done", job
    return client.get(f"/api/reports/{job['report_id']}").json()


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_submit_returns_a_job_immediately(client):
    r = client.post("/api/screenings", json={"address": SCENARIOS["eth_mixer"]["address"]})
    assert r.status_code == 202 and r.json()["status"] in ("queued", "running", "done")


@pytest.mark.parametrize("bad", ["0x123", "not-an-address", "<script>alert(1)</script>xxxxxxxxxxxxxxxxxxxx"])
def test_invalid_addresses_rejected_with_422(client, bad):
    assert client.post("/api/screenings", json={"address": bad}).status_code == 422


def test_hop_limit_validated(client):
    assert client.post("/api/screenings", json={"address": SCENARIOS["eth_mixer"]["address"], "max_hops": 9}).status_code == 422


def test_full_report_for_mixer_scenario(client):
    rep = screen(client, SCENARIOS["eth_mixer"]["address"].upper().replace("0X", "0x"))
    assert rep["level"] == "high" and rep["report"]["address"] == SCENARIOS["eth_mixer"]["address"]
    assert len(rep["hash"]) == 64 and rep["anchor"]["status"] == "disabled"
    assert any(r["fired"] and r["rule"] == "mixer_exposure" for r in rep["report"]["rules"])


def test_recent_reports_and_scenarios(client):
    screen(client, SCENARIOS["btc_peel"]["address"])
    assert client.get("/api/reports").json()[0]["level"] == "high"
    assert len(client.get("/api/demo/scenarios").json()) == len(SCENARIOS)
    assert {r["name"] for r in client.get("/api/rules").json()} >= {"mixer_exposure", "peel_chain"}


def test_verify_without_blockchain_checks_local_hash(client):
    rep = screen(client, SCENARIOS["eth_clean"]["address"])
    v = client.post(f"/api/reports/{rep['id']}/verify").json()
    assert v["status"] == "unavailable" and v["computed_hash"] == rep["hash"]


def test_unknown_ids_give_404(client):
    assert client.get("/api/screenings/nope").status_code == 404
    assert client.get("/api/reports/nope").status_code == 404
    assert client.post("/api/reports/nope/verify").status_code == 404


def test_failed_data_source_marks_job_failed(client, monkeypatch):
    from app.infrastructure.adapters.base import DataSourceError

    def boom(*a, **k):
        raise DataSourceError("etherscan unavailable after 3 retries: HTTP 503")
    svc = client.app.state.service
    monkeypatch.setattr(svc.c.adapters, "for_address", boom)
    r = client.post("/api/screenings", json={"address": "0x" + "ab" * 20})
    job = client.get(f"/api/screenings/{r.json()['id']}").json()
    assert job["status"] == "failed" and "503" in job["error"]
    # the API stays responsive and other screenings are unaffected
    assert client.get("/api/health").status_code == 200


def test_audit_log_records_the_lifecycle(client):
    screen(client, SCENARIOS["eth_clean"]["address"])
    events = [a.event for a in client.app.state.container.audit.recent()]
    assert "ScreeningRequested" in events and "ScreeningCompleted" in events
