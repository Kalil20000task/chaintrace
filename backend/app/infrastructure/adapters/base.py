"""Adapter pattern: every data provider is wrapped behind the same ChainDataSource interface."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections import OrderedDict

import httpx

from app.domain.models import Chain, Transaction


class DataSourceError(RuntimeError):
    """External data provider failed (after retries)."""


class ChainDataSource(ABC):
    name: str
    chain: Chain

    @abstractmethod
    def get_transactions(self, address: str, limit: int) -> list[Transaction]: ...


class HttpDataSource(ChainDataSource):
    """Base for public APIs: retries with exponential back-off on rate limits and outages, plus a small cache."""

    def __init__(self, timeout: float = 15.0, max_retries: int = 3, backoff: float = 1.0,
                 client: httpx.Client | None = None, cache_size: int = 512, cache_ttl: int = 600):
        self.client = client or httpx.Client(timeout=timeout, headers={"User-Agent": "ChainTrace/1.0"})
        self.max_retries, self.backoff = max_retries, backoff
        self._cache: OrderedDict[str, tuple[float, object]] = OrderedDict()
        self.cache_size, self.cache_ttl = cache_size, cache_ttl

    def get_json(self, url: str, params: dict | None = None):
        key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()) if k != "apikey")
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < self.cache_ttl:
            return hit[1]
        last = None
        for attempt in range(self.max_retries + 1):
            try:
                r = self.client.get(url, params=params)
                if r.status_code == 429 or r.status_code >= 500:
                    raise DataSourceError(f"{self.name}: HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise DataSourceError(f"{self.name}: HTTP {r.status_code} {r.text[:200]}")
                data = r.json()
                self._cache[key] = (time.time(), data)
                if len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
                return data
            except (httpx.HTTPError, DataSourceError, ValueError) as e:
                last = e
                if isinstance(e, DataSourceError) and "HTTP 4" in str(e) and "429" not in str(e):
                    break  # client errors are not retried
                if attempt < self.max_retries:
                    time.sleep(self.backoff * 2 ** attempt)
        raise DataSourceError(f"{self.name} unavailable after {self.max_retries} retries: {last}")
