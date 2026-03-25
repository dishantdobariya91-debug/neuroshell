"""
Telemetry service — command usage analytics and failure tracking.

Privacy-first:
  - No PII collected (no email, no file contents, no command args)
  - Only structural metadata: action type, risk level, status, duration, platform
  - Stored locally in SQLite by default; opt-in cloud export
  - Disabled via NEUROSHELL_TELEMETRY=false in .env
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class TelemetryService:
    """
    Lightweight analytics for:
      - Which commands are used most
      - Failure patterns (what fails, how often)
      - Performance (p50/p95 duration per action)
      - Plugin adoption
    """

    # In-memory ring buffer (persisted to DB when available)
    _ring: List[Dict[str, Any]] = []
    _MAX_RING = 10_000

    def is_enabled(self) -> bool:
        try:
            from neuroshell.core.config import get_settings
            s = get_settings()
            return getattr(s, "telemetry_enabled", True)
        except Exception:
            return True

    def record(
        self,
        action: str,
        category: str,
        status: str,
        duration_s: float,
        risk_level: str = "low",
        platform: str = "unknown",
        exec_class: str = "normal",
        error_type: Optional[str] = None,
        governance_G: Optional[float] = None,
    ) -> None:
        """Record one execution event. Fire-and-forget — never raises."""
        if not self.is_enabled():
            return
        try:
            event = {
                "ts":         time.time(),
                "action":     action,
                "category":   category,
                "status":     status,
                "duration_s": round(duration_s, 3),
                "risk_level": risk_level,
                "platform":   platform,
                "exec_class": exec_class,
                "error_type": self._classify_error(error_type),
                "G":          round(governance_G, 3) if governance_G else None,
            }
            self._ring.append(event)
            if len(self._ring) > self._MAX_RING:
                self._ring = self._ring[-self._MAX_RING:]

            # Async DB persist (best-effort)
            self._persist_async(event)
        except Exception as e:
            logger.debug("telemetry_record_failed", error=str(e))

    def get_summary(self, hours: int = 24) -> Dict[str, Any]:
        """Return usage summary for the last N hours."""
        cutoff = time.time() - hours * 3600
        events = [e for e in self._ring if e["ts"] >= cutoff]

        if not events:
            return {"period_hours": hours, "total": 0}

        total     = len(events)
        successes = sum(1 for e in events if e["status"] == "success")
        failures  = sum(1 for e in events if e["status"] in ("failed", "blocked"))

        # Top actions by frequency
        action_counts: Dict[str, int] = {}
        for e in events:
            action_counts[e["action"]] = action_counts.get(e["action"], 0) + 1
        top_actions = sorted(action_counts.items(), key=lambda x: -x[1])[:10]

        # Failure breakdown
        error_types: Dict[str, int] = {}
        for e in events:
            if e.get("error_type"):
                et = e["error_type"]
                error_types[et] = error_types.get(et, 0) + 1

        # Duration percentiles
        durations = sorted(e["duration_s"] for e in events)
        p50 = durations[len(durations) // 2]
        p95 = durations[int(len(durations) * 0.95)]

        # Platform breakdown
        platforms: Dict[str, int] = {}
        for e in events:
            p = e.get("platform", "unknown")
            platforms[p] = platforms.get(p, 0) + 1

        # Category breakdown
        categories: Dict[str, int] = {}
        for e in events:
            c = e.get("category", "unknown")
            categories[c] = categories.get(c, 0) + 1

        return {
            "period_hours":   hours,
            "total":          total,
            "success":        successes,
            "failed":         failures,
            "success_rate":   round(successes / total, 3) if total else 0.0,
            "top_actions":    top_actions,
            "error_types":    error_types,
            "duration_p50_s": round(p50, 3),
            "duration_p95_s": round(p95, 3),
            "by_platform":    platforms,
            "by_category":    categories,
        }

    def get_failure_report(self, hours: int = 24) -> List[Dict[str, Any]]:
        """Return recent failures with context for debugging."""
        cutoff = time.time() - hours * 3600
        failures = [
            e for e in self._ring
            if e["ts"] >= cutoff and e["status"] in ("failed", "blocked")
        ]
        # Sort newest first, cap at 50
        failures.sort(key=lambda x: -x["ts"])
        return failures[:50]

    def get_top_commands(self, n: int = 10) -> List[Dict[str, Any]]:
        """Return top N most-used actions with success rates."""
        counts: Dict[str, Dict[str, int]] = {}
        for e in self._ring:
            a = e["action"]
            if a not in counts:
                counts[a] = {"total": 0, "success": 0}
            counts[a]["total"] += 1
            if e["status"] == "success":
                counts[a]["success"] += 1

        result = [
            {
                "action":       action,
                "count":        stats["total"],
                "success_rate": round(stats["success"] / stats["total"], 2),
            }
            for action, stats in counts.items()
        ]
        return sorted(result, key=lambda x: -x["count"])[:n]

    @staticmethod
    def _classify_error(error_msg: Optional[str]) -> Optional[str]:
        """Map raw error to a privacy-safe category."""
        if not error_msg:
            return None
        lower = error_msg.lower()
        if "permission" in lower or "pbac" in lower:   return "permission_denied"
        if "stop" in lower or "hold" in lower:          return "governance_blocked"
        if "microsoft" in lower or "oauth" in lower:   return "ms_auth_required"
        if "timeout" in lower or "timed out" in lower:                          return "timeout"
        if "not found" in lower:                        return "not_found"
        if "connection" in lower:                       return "connection_error"
        if "quota" in lower:                            return "quota_exceeded"
        return "other_error"

    def _persist_async(self, event: Dict[str, Any]) -> None:
        """Best-effort DB persist (fire-and-forget)."""
        try:
            import asyncio, threading

            async def _write():
                from neuroshell.storage.db import get_db_session
                from sqlalchemy import text
                async with get_db_session() as db:
                    await db.execute(text("""
                        INSERT INTO usage_events (user_id, event_type, credits_used, metadata_json)
                        VALUES ('telemetry', :etype, 0, :meta)
                    """), {
                        "etype": f"exec_{event['status']}",
                        "meta":  json.dumps({k: v for k, v in event.items() if k != "ts"}),
                    })

            # Run in background thread to avoid blocking
            def _run():
                loop = asyncio.new_event_loop()
                try:
                    loop.run_until_complete(_write())
                except Exception:
                    pass
                finally:
                    loop.close()

            threading.Thread(target=_run, daemon=True).start()
        except Exception:
            pass  # Telemetry is never critical


# Singleton
_telemetry = TelemetryService()


def record_execution(result_dict: Dict[str, Any]) -> None:
    """Called from SDK adapter after every execution."""
    _telemetry.record(
        action     = result_dict.get("action", "unknown"),
        category   = result_dict.get("category", "unknown"),
        status     = result_dict.get("status", "unknown"),
        duration_s = result_dict.get("duration_s", 0.0),
        risk_level = result_dict.get("risk_level", "low"),
        platform   = result_dict.get("platform", "unknown"),
        exec_class = result_dict.get("exec_class", "normal"),
        error_type = result_dict.get("error"),
        governance_G = result_dict.get("governance_G"),
    )


def get_telemetry() -> TelemetryService:
    return _telemetry
