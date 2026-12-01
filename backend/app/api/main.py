"""REST API (presentation layer): controllers only validate input and call the ScreeningService facade."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.schemas import JobOut, ReportOut, ReportSummary, ScreeningRequest, VerificationOut
from app.application.service import Container, NotFound, ScreeningService, register_subscribers
from app.config import Settings, get_settings
from app.domain.address import InvalidAddress
from app.domain.rules import RULES

log = logging.getLogger("chaintrace.api")


def build_container(s: Settings) -> Container:
    if s.queue_mode == "inline":
        return Container(s)
    from redis import Redis
    from rq import Queue
    redis = Redis.from_url(s.redis_url)
    return Container(s, redis=redis, queue=Queue("screenings", connection=redis))


def create_app(container: Container | None = None) -> FastAPI:
    s = container.settings if container else get_settings()
    c = container or build_container(s)
    service = ScreeningService(c)
    if c.queue is None:  # inline mode: subscribers run in the API process
        register_subscribers(c, service)

    app = FastAPI(title="ChainTrace API", version="1.0.0", docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json",
                  description="Screen Ethereum and Bitcoin addresses for money-laundering risk. "
                              "Reports are explainable and their hashes are anchored on-chain.")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    app.state.container, app.state.service = c, service

    def svc(request: Request) -> ScreeningService:
        return request.app.state.service

    def report_out(row) -> ReportOut:
        return ReportOut(id=row.id, address=row.address, chain=row.chain, score=row.score, level=row.level,
                         created_at=row.created_at, anchor_status=row.anchor_status, hash=row.hash,
                         anchor={"status": row.anchor_status, "tx_hash": row.anchor_tx,
                                 "anchored_at": row.anchored_at, "error": row.anchor_error},
                         report=row.body)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "queue": "inline" if c.queue is None else "redis", "data_source": s.data_source,
                "anchoring": "enabled" if c.anchor is not None else "disabled"}

    @app.post("/api/screenings", response_model=JobOut, status_code=202)
    def submit(body: ScreeningRequest, background: BackgroundTasks, service: ScreeningService = Depends(svc)):
        """Accepts the address and returns a job id immediately (ADR-3). Poll GET /api/screenings/{id}."""
        try:
            job = service.submit(body.address, body.chain, body.max_hops)
        except InvalidAddress as e:
            raise HTTPException(422, str(e)) from e
        if c.queue is None:
            background.add_task(_run_inline, service, job.id)
        return job

    @app.get("/api/screenings/{job_id}", response_model=JobOut)
    def job_status(job_id: str, service: ScreeningService = Depends(svc)):
        try:
            return service.get_job(job_id)
        except NotFound as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/reports", response_model=list[ReportSummary])
    def recent(limit: int = 20, service: ScreeningService = Depends(svc)):
        rows = service.recent_reports(max(1, min(limit, 100)))
        return [ReportSummary(id=r.id, address=r.address, chain=r.chain, score=r.score, level=r.level,
                              created_at=r.created_at, anchor_status=r.anchor_status) for r in rows]

    @app.get("/api/reports/{report_id}", response_model=ReportOut)
    def get_report(report_id: str, service: ScreeningService = Depends(svc)):
        try:
            return report_out(service.get_report(report_id))
        except NotFound as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/api/reports/{report_id}/verify", response_model=VerificationOut)
    def verify(report_id: str, service: ScreeningService = Depends(svc)):
        """Recomputes the report hash and compares it with the hash stored in the ReportRegistry contract."""
        try:
            return service.verify(report_id).__dict__
        except NotFound as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/rules")
    def rules():
        return [{"name": r.name, "title": r.title, "weight": r.weight, "description": (RULES[r.name].__doc__ or "").strip(),
                 "params": r.params} for r in c.rules()]

    @app.get("/api/demo/scenarios")
    def demo_scenarios():
        path = Path(s.demo_dataset)
        return json.loads(path.read_text())["scenarios"] if path.exists() else []

    return app


def _run_inline(service: ScreeningService, job_id: str) -> None:
    try:
        service.run(job_id)
    except Exception:
        log.exception("screening %s failed", job_id)


app = None  # created lazily by `uvicorn app.api.main:create_app --factory`
