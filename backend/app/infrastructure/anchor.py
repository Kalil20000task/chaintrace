"""Blockchain connector: writes report hashes to the ReportRegistry contract and reads them back (web3.py)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from web3 import Web3

REGISTRY_ABI = json.loads((Path(__file__).resolve().parent / "registry_abi.json").read_text())


class AnchorError(RuntimeError):
    pass


@dataclass
class OnChainRecord:
    report_hash: str          # hex, no 0x
    anchored_at: datetime | None


def report_id_bytes(report_id: str) -> bytes:
    """32-byte on-chain key for a report id (uuid hex, 16 bytes, left-padded)."""
    return bytes.fromhex(report_id).rjust(32, b"\0")


class AnchorClient:
    def __init__(self, w3: Web3, contract_address: str, private_key: str = "", abi=None):
        self.w3 = w3
        self.contract = w3.eth.contract(address=Web3.to_checksum_address(contract_address), abi=abi or REGISTRY_ABI)
        self.account = w3.eth.account.from_key(private_key) if private_key else None

    @classmethod
    def from_settings(cls, s) -> "AnchorClient | None":
        if not s.eth_rpc_url:
            return None
        address, abi = s.registry_address, None
        if s.registry_deployment_file and Path(s.registry_deployment_file).exists():
            dep = json.loads(Path(s.registry_deployment_file).read_text())
            address, abi = address or dep["address"], dep.get("abi")
        if not address:
            raise AnchorError("Registry contract address unknown (REGISTRY_ADDRESS or REGISTRY_DEPLOYMENT_FILE)")
        return cls(Web3(Web3.HTTPProvider(s.eth_rpc_url, request_kwargs={"timeout": 20})), address,
                   s.anchor_private_key, abi)

    def anchor(self, report_id: str, report_hash: str) -> str:
        fn = self.contract.functions.anchor(report_id_bytes(report_id), bytes.fromhex(report_hash))
        try:
            if self.account:  # sign locally (testnet / production)
                tx = fn.build_transaction({"from": self.account.address,
                                           "nonce": self.w3.eth.get_transaction_count(self.account.address)})
                signed = self.account.sign_transaction(tx)
                tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            else:             # development node: first unlocked account is the contract owner
                tx_hash = fn.transact({"from": self.w3.eth.accounts[0]})
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        except Exception as e:
            raise AnchorError(str(e)) from e
        if receipt.status != 1:
            raise AnchorError("anchor transaction reverted")
        return receipt.transactionHash.hex()

    def get(self, report_id: str) -> OnChainRecord | None:
        h, ts = self.contract.functions.getRecord(report_id_bytes(report_id)).call()
        if int(ts) == 0:
            return None
        return OnChainRecord(h.hex().removeprefix("0x"), datetime.fromtimestamp(int(ts), tz=timezone.utc))
