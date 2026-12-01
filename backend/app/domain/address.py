"""Address validation and chain detection (input validation happens before anything reaches the pipeline)."""
from __future__ import annotations

import re

from app.domain.models import Chain

_ETH = re.compile(r"^0x[0-9a-fA-F]{40}$")
_BTC_BASE58 = re.compile(r"^[13][1-9A-HJ-NP-Za-km-z]{25,34}$")
_BTC_BECH32 = re.compile(r"^(bc1|tb1)[02-9ac-hj-np-z]{11,71}$")


class InvalidAddress(ValueError):
    pass


def detect_chain(address: str) -> Chain:
    a = address.strip()
    if _ETH.match(a):
        return Chain.ETHEREUM
    if _BTC_BASE58.match(a) or _BTC_BECH32.match(a.lower()):
        return Chain.BITCOIN
    raise InvalidAddress("Not a valid Ethereum (0x…) or Bitcoin (1…, 3…, bc1…) address")


def normalize(address: str, chain: Chain | None = None) -> tuple[str, Chain]:
    detected = detect_chain(address)
    if chain is not None and chain != detected:
        raise InvalidAddress(f"This looks like a {detected.value} address, not {chain.value}")
    a = address.strip()
    # Ethereum addresses are case-insensitive (the mixed case is only a checksum); bech32 is lowercase
    if detected is Chain.ETHEREUM or a.lower().startswith(("bc1", "tb1")):
        a = a.lower()
    return a, detected
