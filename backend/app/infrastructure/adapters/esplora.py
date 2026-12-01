"""Bitcoin data from a Blockstream Esplora API (https://blockstream.info/api), no key needed."""
from __future__ import annotations

from app.domain.models import Chain, Transaction, Transfer
from app.infrastructure.adapters.base import HttpDataSource

SAT = 100_000_000


class EsploraAdapter(HttpDataSource):
    name = "esplora"
    chain = Chain.BITCOIN

    def __init__(self, base_url: str = "https://blockstream.info/api", **kw):
        super().__init__(**kw)
        self.base_url = base_url.rstrip("/")

    def get_transactions(self, address: str, limit: int) -> list[Transaction]:
        out: list[Transaction] = []
        url = f"{self.base_url}/address/{address}/txs"
        while len(out) < limit:
            page = self.get_json(url)
            if not page:
                break
            out += [self._parse(t) for t in page]
            confirmed = [t for t in page if t.get("status", {}).get("confirmed")]
            if len(page) < 25 or not confirmed:
                break
            url = f"{self.base_url}/address/{address}/txs/chain/{confirmed[-1]['txid']}"  # next page
        return out[:limit]

    def _parse(self, t: dict) -> Transaction:
        ins = tuple(Transfer(v["prevout"]["scriptpubkey_address"], v["prevout"]["value"] / SAT)
                    for v in t.get("vin", []) if v.get("prevout") and v["prevout"].get("scriptpubkey_address"))
        outs = tuple(Transfer(v["scriptpubkey_address"], v["value"] / SAT)
                     for v in t.get("vout", []) if v.get("scriptpubkey_address"))
        st = t.get("status", {})
        return Transaction(tx_hash=t["txid"], chain=self.chain, timestamp=int(st.get("block_time") or 0),
                           inputs=ins, outputs=outs, block=st.get("block_height"))
