"""Application layer. ScreeningService is the Facade the controllers talk to: they never see the pipeline,
the queue or the repositories."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.config import Settings
from app.domain.address import InvalidAddress, normalize
from app.domain.models import Chain
from app.domain.pipeline import ScreeningContext, ScreeningPipeline
from app.domain.report import report_hash
from app.domain.rules import RuleFactory
from app.infrastructure.adapters.base import DataSourceError
from app.infrastructure.adapters.factory import ChainAdapterFactory
from app.infrastructure.anchor import AnchorClient, AnchorError
from app.infrastructure.db import Database, new_id, utcnow
from app.infrastructure.events import EventBus, ReportAnchored, ScreeningCompleted, ScreeningFailed
from app.infrastructure.repositories import AuditRepository, JobRepository, LabelRepository, ReportRepository

log = logging.getLogger("chaintrace")


class NotFound(LookupError):
    pass


@dataclass
class VerificationResult:
    report_id: str
    status: str                 # valid, tampered, not_anchored, unavailable
    computed_hash: str
    stored_hash: str
    onchain_hash: str | None
    anchored_at: str | None
    anchor_tx: str | None
    message: str


class Container:
    """Composition root: wires infrastructure into the application (one per process)."""

    def __init__(self, settings: Settings, redis=None, queue=None, anchor: AnchorClient | None = None):
        self.settings = settings
        self.db = Database(settings.database_url)
        self.db.create_all()
        self.jobs, self.reports = JobRepository(self.db), ReportRepository(self.db)
        self.labels, self.audit = LabelRepository(self.db), AuditRepository(self.db)
        if self.labels.count() == 0:
            self.labels.seed(settings.labels_file, settings.demo_dataset)
        self.redis, self.queue = redis, queue
        self.adapters = ChainAdapterFactory(settings)
        self.bus = EventBus(redis)
        self._anchor = anchor
        self._anchor_loaded = anchor is not None

    @property
    def anchor(self) -> AnchorClient | None:
        """Blockchain connector, or None when anchoring is not configured. If the contract is not deployed yet
        (e.g. the chain container is still starting) it is retried on the next use instead of being disabled."""
        if self._anchor is None and not self._anchor_loaded:
            if not self.settings.eth_rpc_url:
                self._anchor_loaded = True
                return None
            try:
                self._anchor = AnchorClient.from_settings(self.settings)
                self._anchor_loaded = True
            except AnchorError as e:
                log.warning("anchoring not available yet: %s", e)
        return self._anchor

    def rules(self):
        return RuleFactory.from_file(self.settings.rules_file)


class ScreeningService:
    def __init__(self, c: Container):
        self.c = c

    # ------------------------------------------------------------------ use case: submit (API, fast)
    def submit(self, address: str, chain: Chain | None = None, max_hops: int | None = None):
        addr, detected = normalize(address, chain)              # raises InvalidAddress
        hops = max_hops if max_hops is not None else self.c.settings.max_hops_default
        if not 1 <= hops <= self.c.settings.max_hops_limit:
            raise InvalidAddress(f"max_hops must be between 1 and {self.c.settings.max_hops_limit}")
        job = self.c.jobs.create(addr, detected.value, hops)
        self.c.audit.add("ScreeningRequested", job.id, {"address": addr, "chain": detected.value, "max_hops": hops})
        if self.c.queue is not None:
            from rq import Retry
            self.c.queue.enqueue("app.worker.run_screening_job", job.id, job_id=f"screen-{job.id}",
                                 retry=Retry(max=self.c.settings.max_retries, interval=[2, 4, 8]),
                                 job_timeout=300)
        return self.c.jobs.get(job.id)

    def get_job(self, job_id: str):
        job = self.c.jobs.get(job_id)
        if not job:
            raise NotFound("job not found")
        return job

    # ------------------------------------------------------------------ use case: run (worker, slow)
    def run(self, job_id: str) -> str | None:
        job = self.get_job(job_id)
        if job.status == "done":
            return job.report_id
        self.c.jobs.update(job_id, status="running", attempts=(job.attempts or 0) + 1, error=None)
        chain = Chain(job.chain)
        try:
            source = self.c.adapters.for_address(job.address, chain)
            pipeline = ScreeningPipeline.standard(source, self.c.labels, self.c.rules())
            ctx = pipeline.run(ScreeningContext(job.address, chain, job.max_hops, self.c.settings.max_transactions),
                               on_stage=lambda st: self.c.jobs.update(job_id, stage=st))
        except DataSourceError as e:
            # temporary provider problem: let the queue retry with back-off; final failure is recorded
            self.c.jobs.update(job_id, status="failed", stage=None, error=str(e)[:500])
            self.c.bus.publish(ScreeningFailed(job_id, job.address, str(e)[:500]))
            raise
        except Exception as e:
            self.c.jobs.update(job_id, status="failed", stage=None, error=f"Internal error: {str(e)[:300]}")
            self.c.bus.publish(ScreeningFailed(job_id, job.address, str(e)[:300]))
            raise
        report_id = new_id()
        report = ctx.report
        h = report_hash(report)
        self.c.reports.save(job_id, report, h, report_id)
        if self.c.anchor is None:
            self.c.reports.set_anchor(report_id, "disabled")
        self.c.jobs.update(job_id, status="done", stage=None, report_id=report_id)
        self.c.bus.publish(ScreeningCompleted(job_id, report_id, job.address, job.chain, report["score"],
                                              report["level"], h))
        return report_id

    # ------------------------------------------------------------------ use case: anchor (subscriber, async)
    def anchor_report(self, report_id: str) -> None:
        row = self.c.reports.get(report_id)
        client = self.c.anchor
        if row is None or client is None:
            return
        try:
            existing = client.get(report_id)
            tx = row.anchor_tx
            if existing is None:
                tx = client.anchor(report_id, row.hash)
                existing = client.get(report_id)
            self.c.reports.set_anchor(report_id, "anchored", tx=tx, at=existing.anchored_at if existing else utcnow())
            self.c.bus.publish(ReportAnchored(report_id, tx or ""))
        except Exception as e:
            self.c.reports.set_anchor(report_id, "failed", error=str(e)[:300])
            raise

    # ------------------------------------------------------------------ use case: verify (auditor)
    def verify(self, report_id: str) -> VerificationResult:
        row = self.get_report(report_id)
        computed = report_hash(row.body)
        base = dict(report_id=report_id, computed_hash=computed, stored_hash=row.hash, anchor_tx=row.anchor_tx)
        client = self.c.anchor
        if client is None:
            same = computed == row.hash
            return VerificationResult(**base, status="unavailable", onchain_hash=None, anchored_at=None,
                                      message="Blockchain anchoring is not configured; only the local hash was "
                                              + ("checked and matches." if same else "checked and DOES NOT match."))
        try:
            rec = client.get(report_id)
        except Exception as e:
            return VerificationResult(**base, status="unavailable", onchain_hash=None, anchored_at=None,
                                      message=f"Blockchain node unreachable: {str(e)[:120]}")
        if rec is None:
            return VerificationResult(**base, status="not_anchored", onchain_hash=None, anchored_at=None,
                                      message="This report has not been anchored on-chain yet.")
        ok = rec.report_hash == computed
        self.c.audit.add("ReportVerified", report_id, {"valid": ok})
        return VerificationResult(**base, status="valid" if ok else "tampered", onchain_hash=rec.report_hash,
                                  anchored_at=rec.anchored_at.isoformat(),  # timezone-aware UTC
                                  message="The report is identical to the one anchored on-chain." if ok else
                                  "The report was modified after it was anchored: hashes differ.")

    def get_report(self, report_id: str):
        row = self.c.reports.get(report_id)
        if not row:
            raise NotFound("report not found")
        return row

    def recent_reports(self, limit: int = 20):
        return self.c.reports.recent(limit)


def register_subscribers(c: Container, service: ScreeningService, enqueue_anchor=None) -> None:
    """Observers of ScreeningCompleted. The worker does not know who reacts to its events."""

    def report_anchorer(event: ScreeningCompleted):
        if c.anchor is None:
            return
        if enqueue_anchor:          # asynchronous: the analyst never waits for the blockchain
            enqueue_anchor(event.report_id)
        else:
            service.anchor_report(event.report_id)

    def audit_logger(event):
        subject = getattr(event, "report_id", None) or getattr(event, "job_id", "")
        c.audit.add(event.type, subject, {k: v for k, v in event.__dict__.items()})

    c.bus.subscribe(ScreeningCompleted.type, report_anchorer)
    for t in (ScreeningCompleted.type, ScreeningFailed.type, ReportAnchored.type):
        c.bus.subscribe(t, audit_logger)
