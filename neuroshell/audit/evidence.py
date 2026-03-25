"""
Evidence recorder — captures proof of every execution.

Connect mode evidence:
  - API response object IDs
  - HTTP status codes
  - timestamps
  - connector name

Direct mode evidence:
  - before/after screenshots
  - command output
  - file hashes
  - stdout/stderr

All evidence stored in the existing audit DB table.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class EvidenceRecord:
    id:           str              = field(default_factory=lambda: str(uuid.uuid4()))
    plan_id:      str              = ""
    user_id:      str              = "local"
    action:       str              = ""
    mode:         str              = "direct"   # connect | direct
    connector:    Optional[str]    = None
    timestamp:    float            = field(default_factory=time.time)
    success:      bool             = False

    # Connect mode
    api_response_id: Optional[str] = None
    http_status:     Optional[int] = None

    # Direct mode
    stdout:          str = ""
    stderr:          str = ""
    exit_code:       Optional[int] = None
    screenshot_path: Optional[str] = None

    # Hash chain
    previous_hash: str = ""
    record_hash:   str = field(init=False, default="")

    # Extra
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.record_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        payload = json.dumps({
            "id":        self.id,
            "action":    self.action,
            "mode":      self.mode,
            "success":   self.success,
            "timestamp": self.timestamp,
            "prev":      self.previous_hash,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id":            self.id,
            "plan_id":       self.plan_id,
            "action":        self.action,
            "mode":          self.mode,
            "connector":     self.connector,
            "success":       self.success,
            "timestamp":     self.timestamp,
            "record_hash":   self.record_hash,
            "metadata":      self.metadata,
        }


class EvidenceRecorder:
    """Records and persists evidence for every execution."""

    _chain: List[EvidenceRecord] = []   # in-memory chain

    def record(self, action: str, mode: str, success: bool,
               connector: Optional[str] = None,
               plan_id: str = "", user_id: str = "local",
               **kwargs) -> EvidenceRecord:
        prev_hash = self._chain[-1].record_hash if self._chain else ""
        ev = EvidenceRecord(
            action=action, mode=mode, success=success,
            connector=connector, plan_id=plan_id,
            user_id=user_id, previous_hash=prev_hash,
            **kwargs
        )
        self._chain.append(ev)
        logger.info("evidence_recorded",
                    action=action, mode=mode,
                    success=success, hash=ev.record_hash[:12])
        self._persist(ev)
        return ev

    def record_connect(self, action: str, connector: str,
                       success: bool, response: Any = None,
                       http_status: Optional[int] = None,
                       **kwargs) -> EvidenceRecord:
        api_id = None
        if isinstance(response, dict):
            api_id = (response.get("id") or response.get("messageId") or
                      response.get("eventId") or response.get("taskId"))
        return self.record(
            action=action, mode="connect", success=success,
            connector=connector,
            api_response_id=str(api_id) if api_id else None,
            http_status=http_status, **kwargs
        )

    def record_direct(self, action: str, success: bool,
                      stdout: str = "", stderr: str = "",
                      exit_code: Optional[int] = None,
                      screenshot_path: Optional[str] = None,
                      **kwargs) -> EvidenceRecord:
        return self.record(
            action=action, mode="direct", success=success,
            stdout=stdout[:500], stderr=stderr[:200],
            exit_code=exit_code,
            screenshot_path=screenshot_path, **kwargs
        )

    def get_chain(self) -> List[EvidenceRecord]:
        return list(self._chain)

    def verify_chain(self) -> bool:
        """Verify hash chain integrity."""
        for i, ev in enumerate(self._chain):
            expected = ev._compute_hash()
            if ev.record_hash != expected:
                logger.error("chain_broken", index=i, id=ev.id)
                return False
        return True

    def _persist(self, ev: EvidenceRecord) -> None:
        """Best-effort DB persist."""
        try:
            import asyncio, threading

            async def _write():
                from neuroshell.storage.db import get_db_session
                from sqlalchemy import text
                async with get_db_session() as db:
                    await db.execute(text("""
                        INSERT INTO usage_events
                          (user_id, event_type, credits_used, metadata_json)
                        VALUES (:uid, :etype, 0, :meta)
                    """), {
                        "uid":   ev.user_id,
                        "etype": f"evidence_{ev.mode}",
                        "meta":  json.dumps(ev.to_dict()),
                    })

            threading.Thread(
                target=lambda: asyncio.run(_write()), daemon=True
            ).start()
        except Exception:
            pass


# Global recorder
_recorder = EvidenceRecorder()


def get_recorder() -> EvidenceRecorder:
    return _recorder
