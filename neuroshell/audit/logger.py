"""
Audit logger — structured, tamper-evident execution records.

Every execution (Connect or Direct) produces an AuditRecord.
"""
from __future__ import annotations
import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

_AUDIT_FILE = Path.home() / ".neuroshell" / "audit.jsonl"


@dataclass
class AuditRecord:
    """One audit record per execution."""
    id:           str
    timestamp:    str
    user_id:      str
    action:       str
    mode:         str          # connect | direct | blocked
    connector:    str = ""
    capability:   str = ""
    risk_level:   str = "low"
    status:       str = "success"
    duration_s:   float = 0.0
    evidence:     Dict[str, Any] = field(default_factory=dict)
    error:        str = ""
    record_hash:  str = ""     # SHA-256 of record content


class AuditLogger:
    """Append-only audit log stored locally as JSON Lines."""

    def log(
        self,
        action:     str,
        mode:       str,
        status:     str,
        user_id:    str = "local",
        connector:  str = "",
        capability: str = "",
        risk_level: str = "low",
        duration_s: float = 0.0,
        evidence:   Optional[Dict] = None,
        error:      str = "",
    ) -> AuditRecord:
        import uuid
        record = AuditRecord(
            id        = str(uuid.uuid4()),
            timestamp = datetime.now(timezone.utc).isoformat(),
            user_id   = user_id,
            action    = action,
            mode      = mode,
            connector = connector,
            capability = capability,
            risk_level = risk_level,
            status    = status,
            duration_s = duration_s,
            evidence  = evidence or {},
            error     = error,
        )
        # Compute hash for tamper-evidence
        content = json.dumps({k: v for k, v in asdict(record).items()
                               if k != "record_hash"}, sort_keys=True)
        record.record_hash = hashlib.sha256(content.encode()).hexdigest()

        self._persist(record)
        logger.info("audit_recorded", action=action, mode=mode, status=status,
                    record_id=record.id[:8])
        return record

    def get_recent(self, n: int = 50) -> List[Dict]:
        try:
            if not _AUDIT_FILE.exists():
                return []
            lines = _AUDIT_FILE.read_text().splitlines()
            records = [json.loads(l) for l in lines[-n:] if l.strip()]
            return list(reversed(records))
        except Exception:
            return []

    def _persist(self, record: AuditRecord) -> None:
        try:
            _AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
            with _AUDIT_FILE.open("a") as f:
                f.write(json.dumps(asdict(record)) + "\n")
        except Exception as e:
            logger.warning("audit_persist_failed", error=str(e))


# Global singleton
_audit = AuditLogger()


def get_audit_logger() -> AuditLogger:
    return _audit


# ── Structured per-execution trace ────────────────────────────────────────────

def log_execution(
    trace_id:    str,
    intent:      str,
    mode:        str,
    action:      str,
    status:      str,
    connector:   str = "",
    engine:      str = "",
    duration_s:  float = 0.0,
    evidence:    Optional[Dict] = None,
    error:       str = "",
    user_id:     str = "local",
) -> AuditRecord:
    """
    Single-call structured execution log — required for enterprise audit trails.

    Stores:
      trace_id, intent, mode (connect/direct), action, status, timestamp,
      connector or engine, duration, evidence, error
    """
    return _audit.log(
        action     = action,
        mode       = mode,
        status     = status,
        user_id    = user_id,
        connector  = connector,
        capability = engine,
        duration_s = duration_s,
        evidence   = {
            "trace_id": trace_id,
            "intent":   intent,
            "mode":     mode,
            **(evidence or {}),
        },
        error = error,
    )
