"""Screening worker (RQ). Same codebase as the API (ADR-1): consumes jobs and runs the pipeline.
    python -m app.worker
"""
from __future__ import annotations

import logging
from functools import lru_cache

from app.application.service import Container, ScreeningService, register_subscribers
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@lru_cache
def _service() -> ScreeningService:
    from redis import Redis
    from rq import Queue, Retry

    s = get_settings()
    redis = Redis.from_url(s.redis_url)
    queue = Queue("screenings", connection=redis)
    c = Container(s, redis=redis, queue=queue)
    svc = ScreeningService(c)
    register_subscribers(c, svc, enqueue_anchor=lambda rid: queue.enqueue(
        "app.worker.anchor_report_job", rid, job_id=f"anchor-{rid}", retry=Retry(max=3, interval=[5, 15, 30])))
    return svc


def run_screening_job(job_id: str) -> str | None:
    return _service().run(job_id)


def anchor_report_job(report_id: str) -> None:
    _service().anchor_report(report_id)


def main() -> None:
    from rq import Worker
    svc = _service()
    Worker([svc.c.queue], connection=svc.c.redis).work(with_scheduler=True)


if __name__ == "__main__":
    main()
