"""Ethereum data from the Etherscan API (v2, chainid=1). Needs a free API key (ETHERSCAN_API_KEY)."""
from __future__ import annotations

from app.domain.models import Chain, Transaction, Transfer
from app.infrastructure.adapters.base import DataSourceError, HttpDataSource

WEI = 10 ** 18


class EtherscanAdapter(HttpDataSource):
    name = "etherscan"
    chain = Chain.ETHEREUM

    def __init__(self, api_key: str, base_url: str = "https://api.etherscan.io/v2/api", **kw):
        super().__init__(**kw)
        if not api_key:
            raise DataSourceError("ETHERSCAN_API_KEY is not set - live Ethereum screening is unavailable")
        self.api_key, self.base_url = api_key, base_url

    def get_transactions(self, address: str, limit: int) -> list[Transaction]:
        data = self.get_json(self.base_url, {"chainid": 1, "module": "account", "action": "txlist",
                                             "address": address, "startblock": 0, "endblock": 99999999,
                                             "page": 1, "offset": min(limit, 1000), "sort": "desc",
                                             "apikey": self.api_key})
        if str(data.get("status")) != "1":
            if "No transactions found" in str(data.get("message")):
                return []
            raise DataSourceError(f"etherscan: {data.get('message')}: {str(data.get('result'))[:200]}")
        out = []
        for t in data["result"]:
            if t.get("isError") == "1" or not t.get("to"):
                continue  # failed transactions and contract creations move no value
            value = int(t["value"]) / WEI
            out.append(Transaction(tx_hash=t["hash"], chain=self.chain, timestamp=int(t["timeStamp"]),
                                   inputs=(Transfer(t["from"].lower(), value),),
                                   outputs=(Transfer(t["to"].lower(), value),), block=int(t["blockNumber"])))
        return out
