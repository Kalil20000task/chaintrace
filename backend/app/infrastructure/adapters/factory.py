"""Factory method: picks the right adapter for a chain and the configured data mode."""
from __future__ import annotations

from app.config import Settings
from app.domain.models import Chain
from app.infrastructure.adapters.base import ChainDataSource
from app.infrastructure.adapters.demo import DemoDatasetAdapter
from app.infrastructure.adapters.esplora import EsploraAdapter
from app.infrastructure.adapters.etherscan import EtherscanAdapter


class ChainAdapterFactory:
    def __init__(self, settings: Settings):
        self.s = settings

    def for_address(self, address: str, chain: Chain) -> ChainDataSource:
        demo = DemoDatasetAdapter(chain, self.s.demo_dataset)
        mode = self.s.data_source
        if mode == "demo" or (mode == "auto" and demo.knows(address)):
            return demo
        kw = dict(timeout=self.s.http_timeout, max_retries=self.s.max_retries)
        if chain is Chain.ETHEREUM:
            return EtherscanAdapter(self.s.etherscan_api_key, self.s.etherscan_url, **kw)
        return EsploraAdapter(self.s.esplora_url, **kw)
