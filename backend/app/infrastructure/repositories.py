"""Repository pattern: the application and domain never see SQL or SQLAlchemy sessions."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app.domain.models import Chain, Label, LabelCategory
from app.infrastructure.db import AuditRow, Database, JobRow, LabelRow, ReportRow, utcnow


class JobRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, address: str, chain: str, max_hops: int) -> JobRow:
        with self.db.session() as s, s.begin():
            job = JobRow(address=address, chain=chain, max_hops=max_hops)
            s.add(job)
        return job

    def get(self, job_id: str) -> JobRow | None:
        with self.db.session() as s:
            return s.get(JobRow, job_id)

    def update(self, job_id: str, **fields) -> None:
        with self.db.session() as s, s.begin():
            job = s.get(JobRow, job_id)
            if job:
                for k, v in fields.items():
                    setattr(job, k, v)
                job.updated_at = utcnow()


class ReportRepository:
    def __init__(self, db: Database):
        self.db = db

    def save(self, job_id: str, report: dict, report_hash: str, report_id: str) -> ReportRow:
        with self.db.session() as s, s.begin():
            row = ReportRow(id=report_id, job_id=job_id, address=report["address"], chain=report["chain"],
                            score=report["score"], level=report["level"], body=report, hash=report_hash)
            s.add(row)
        return row

    def get(self, report_id: str) -> ReportRow | None:
        with self.db.session() as s:
            return s.get(ReportRow, report_id)

    def recent(self, limit: int = 20) -> list[ReportRow]:
        with self.db.session() as s:
            return list(s.scalars(select(ReportRow).order_by(ReportRow.created_at.desc()).limit(limit)))

    def set_anchor(self, report_id: str, status: str, tx: str | None = None, error: str | None = None,
                   at: datetime | None = None) -> None:
        with self.db.session() as s, s.begin():
            row = s.get(ReportRow, report_id)
            if row:
                row.anchor_status, row.anchor_tx, row.anchor_error, row.anchored_at = status, tx, error, at


class LabelRepository:
    """Known address labels (mixers, sanctioned, exchanges, ...). Implements the domain's LabelSource."""

    def __init__(self, db: Database):
        self.db = db

    def lookup(self, addresses: set[str], chain: Chain) -> dict[str, Label]:
        if not addresses:
            return {}
        out: dict[str, Label] = {}
        items = list(addresses)
        with self.db.session() as s:
            for i in range(0, len(items), 500):  # keep IN (...) lists reasonably small
                rows = s.scalars(select(LabelRow).where(LabelRow.chain == chain.value, LabelRow.address.in_(items[i:i + 500])))
                for r in rows:
                    out[r.address] = Label(r.address, Chain(r.chain), r.name, LabelCategory(r.category), r.source)
        return out

    def upsert(self, rows: list[dict]) -> int:
        n = 0
        with self.db.session() as s, s.begin():
            for r in rows:
                addr = r["address"].strip().lower() if r["chain"] == "ethereum" else r["address"].strip()
                LabelCategory(r["category"])  # validate
                existing = s.scalar(select(LabelRow).where(LabelRow.address == addr, LabelRow.chain == r["chain"]))
                if existing:
                    existing.name, existing.category, existing.source = r["name"], r["category"], r.get("source", "")
                else:
                    s.add(LabelRow(address=addr, chain=r["chain"], name=r["name"], category=r["category"],
                                   source=r.get("source", "")))
                n += 1
        return n

    def count(self) -> int:
        with self.db.session() as s:
            return len(list(s.scalars(select(LabelRow.id))))

    def seed(self, labels_csv: str, demo_dataset: str) -> int:
        rows = []
        if Path(labels_csv).exists():
            with open(labels_csv, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        if Path(demo_dataset).exists():
            rows += json.loads(Path(demo_dataset).read_text())["labels"]
        return self.upsert(rows)


class AuditRepository:
    def __init__(self, db: Database):
        self.db = db

    def add(self, event: str, subject: str, details: dict) -> None:
        with self.db.session() as s, s.begin():
            s.add(AuditRow(event=event, subject=subject, details=details))

    def recent(self, limit: int = 50) -> list[AuditRow]:
        with self.db.session() as s:
            return list(s.scalars(select(AuditRow).order_by(AuditRow.id.desc()).limit(limit)))
