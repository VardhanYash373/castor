import os

import requests
from dotenv import load_dotenv

load_dotenv()

LEDGER_MODE = os.getenv("LEDGER_MODE", "mock")
MOCK_LEDGER_URL = os.getenv("MOCK_LEDGER_URL", "http://localhost:5001")
DEFAULT_TIMEOUT = 5


class LedgerError(Exception):
    pass


def anchor(pixel_hash: str, timeout: float = DEFAULT_TIMEOUT) -> dict:
    if LEDGER_MODE == "mock":
        return _mock_anchor(pixel_hash, timeout)
    elif LEDGER_MODE == "polygon":
        return _polygon_anchor(pixel_hash)
    else:
        raise LedgerError(f"Unknown LEDGER_MODE: {LEDGER_MODE}")


def lookup(pixel_hash: str, timeout: float = DEFAULT_TIMEOUT) -> dict:
    if LEDGER_MODE == "mock":
        return _mock_lookup(pixel_hash, timeout)
    elif LEDGER_MODE == "polygon":
        return _polygon_lookup(pixel_hash)
    else:
        raise LedgerError(f"Unknown LEDGER_MODE: {LEDGER_MODE}")


def _mock_anchor(pixel_hash: str, timeout: float) -> dict:
    try:
        resp = requests.post(
            f"{MOCK_LEDGER_URL}/anchor",
            json={"hash": pixel_hash},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        print(f"[ledger] Anchored: {pixel_hash[:16]}... -> {data['status']}")
        return data
    except requests.RequestException as e:
        raise LedgerError(f"Mock ledger unreachable: {e}")


def _mock_lookup(pixel_hash: str, timeout: float) -> dict:
    try:
        resp = requests.get(
            f"{MOCK_LEDGER_URL}/verify/{pixel_hash}",
            timeout=timeout,
        )
        data = resp.json()
        print(f"[ledger] Lookup: {pixel_hash[:16]}... -> {data['status']}")
        return data
    except (requests.RequestException, ValueError) as e:
        raise LedgerError(f"Mock ledger unreachable: {e}")


def _polygon_anchor(pixel_hash: str) -> dict:
    raise NotImplementedError(
        "Polygon Amoy anchoring not yet implemented. Set LEDGER_MODE=mock to use the mock ledger."
    )


def _polygon_lookup(pixel_hash: str) -> dict:
    raise NotImplementedError(
        "Polygon Amoy lookup not yet implemented. Set LEDGER_MODE=mock to use the mock ledger."
    )
