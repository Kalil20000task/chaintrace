"""Observer / publish-subscribe. Components react to ScreeningCompleted without the worker knowing them.

Local subscribers (ReportAnchorer, AuditLogger) are called in-process; when Redis is configured the event is
also published on the 'chaintrace.events' channel so other processes can subscribe.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Callable

log = logging.getLogger("chaintrace.events")
CHANNEL = "chaintrace.events"


@dataclass(frozen=True)
class ScreeningCompleted:
    type = "ScreeningCompleted"
    job_id: str
    report_id: str
    address: str
    chain: str
    score: float
    level: str
    report_hash: str


@dataclass(frozen=True)
class ScreeningFailed:
    type = "ScreeningFailed"
    job_id: str
    address: str
    error: str


@dataclass(frozen=True)
class ReportAnchored:
    type = "ReportAnchored"
    report_id: str
    tx_hash: str


Handler = Callable[[object], None]


class EventBus:
    def __init__(self, redis=None):
        self.redis = redis
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: str, handler: Handler) -> None:
        self._subs[event_type].append(handler)

    def publish(self, event) -> None:
        for handler in list(self._subs.get(event.type, [])):
            try:
                handler(event)
            except Exception:  # one failing subscriber must not break the others or the publisher
                log.exception("subscriber %s failed for %s", getattr(handler, "__qualname__", handler), event.type)
        if self.redis is not None:
            try:
                self.redis.publish(CHANNEL, json.dumps({"type": event.type, **asdict(event)}))
            except Exception:
                log.warning("could not publish %s to Redis", event.type)
