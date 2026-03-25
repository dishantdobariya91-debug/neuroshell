"""
NPC-CAN-1.1  Canonical Serialization & Hashing Specification

Core guarantee:
    Hash(O) = Hash(CanonicalSerialize(O))  ∀ valid systems

Hash chain rule (§6.3):
    prev_hash_k = hash_{k-1}

ChainBreak ⇒ TraceInvalid

NPC-DCS-1.1 §6:
    Hash = SHA256(CanonicalObject)
    StoredFields = HashedFields  (no hidden runtime variables)
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ── §4 Canonical serialization rules ─────────────────────────────────────────

def canonical_serialize(obj: Any) -> str:
    """
    NPC-CAN-1.1 §4 canonical serialization.

    Rules:
    - Sort object keys lexicographically
    - Preserve array order
    - Reject circular references (raises ValueError)
    - undefined/None → null
    - BigInt / large int → string
    - Functions/symbols → null
    - UTF-8 encoding
    - Deterministic numeric formatting (no float rounding surprise)
    """
    return json.dumps(
        _normalize(obj),
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),   # no extra whitespace
        allow_nan=False,         # NaN/Inf not deterministic
    )


def _normalize(obj: Any, _seen: Optional[set] = None) -> Any:
    """Recursively normalize to JSON-safe canonical form."""
    if _seen is None:
        _seen = set()

    # Functions, symbols, callables → null (check early — lambdas have __dict__)
    if callable(obj) and not isinstance(obj, type):
        return None
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int):
        # Large ints → string to avoid platform-specific overflow
        if abs(obj) > 2 ** 53:
            return str(obj)
        return obj
    if isinstance(obj, float):
        if obj != obj or obj == float("inf") or obj == float("-inf"):
            return None   # NaN / Inf → null
        return round(obj, 10)  # deterministic precision
    if isinstance(obj, str):
        return obj
    if isinstance(obj, (list, tuple)):
        return [_normalize(item, _seen) for item in obj]
    if isinstance(obj, dict):
        obj_id = id(obj)
        if obj_id in _seen:
            raise ValueError("Circular reference detected — serialization aborted")
        _seen.add(obj_id)
        result = {str(k): _normalize(v, _seen) for k, v in obj.items()}
        _seen.discard(obj_id)
        return result
    if hasattr(obj, "model_dump"):
        return _normalize(obj.model_dump(), _seen)
    if hasattr(obj, "__dict__"):
        return _normalize(
            {k: v for k, v in vars(obj).items() if not k.startswith("_")},
            _seen
        )
    return str(obj)


def canonical_hash(obj: Any) -> str:
    """
    NPC-CAN-1.1 §6.1  SHA-256 of canonical object.

        Hash = SHA256(CanonicalObject)
    """
    return hashlib.sha256(canonical_serialize(obj).encode("utf-8")).hexdigest()


# ── §6.3 Hash chain ───────────────────────────────────────────────────────────

@dataclass
class ChainRecord:
    """
    One link in the NPC-DCS / NPC-CAN hash chain.

        prev_hash_k = hash_{k-1}
    """
    index:       int
    timestamp:   float
    payload:     Dict[str, Any]
    prev_hash:   str
    record_hash: str = field(init=False)

    def __post_init__(self):
        # Hash = SHA256(index + timestamp + payload + prev_hash)
        data = {
            "index":     self.index,
            "timestamp": self.timestamp,
            "payload":   self.payload,
            "prev_hash": self.prev_hash,
        }
        self.record_hash = canonical_hash(data)


class HashChain:
    """
    Append-only hash chain for NPC-CAN-1.1 §6.3 audit integrity.

    ChainBreak ⇒ TraceInvalid

    Usage:
        chain = HashChain()
        chain.append({"action": "list_directory", "status": "success"})
        chain.append({"action": "kill_process",  "status": "blocked"})
        assert chain.verify()
    """

    GENESIS_HASH = "0" * 64

    def __init__(self):
        self._records: List[ChainRecord] = []

    def append(self, payload: Dict[str, Any]) -> ChainRecord:
        prev_hash = (
            self._records[-1].record_hash
            if self._records
            else self.GENESIS_HASH
        )
        record = ChainRecord(
            index=len(self._records),
            timestamp=time.time(),
            payload=payload,
            prev_hash=prev_hash,
        )
        self._records.append(record)
        return record

    def verify(self) -> bool:
        """
        Replay-validate the entire chain.

        Returns True if every prev_hash matches the previous record's hash.
        A False return means the chain has been tampered with.
        """
        if not self._records:
            return True

        for i, record in enumerate(self._records):
            expected_prev = (
                self.GENESIS_HASH if i == 0
                else self._records[i - 1].record_hash
            )
            if record.prev_hash != expected_prev:
                return False

            # Re-derive expected hash
            data = {
                "index":     record.index,
                "timestamp": record.timestamp,
                "payload":   record.payload,
                "prev_hash": record.prev_hash,
            }
            if canonical_hash(data) != record.record_hash:
                return False

        return True

    def as_list(self) -> List[Dict[str, Any]]:
        return [
            {
                "index":       r.index,
                "timestamp":   r.timestamp,
                "payload":     r.payload,
                "prev_hash":   r.prev_hash,
                "record_hash": r.record_hash,
            }
            for r in self._records
        ]

    @property
    def head_hash(self) -> str:
        return self._records[-1].record_hash if self._records else self.GENESIS_HASH

    def __len__(self) -> int:
        return len(self._records)
