"""Audit service — full execution logs with query, export, and retention."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ExecutionResult

logger = get_logger(__name__)


class AuditService:
    async def record_execution(self, plan: ExecutionPlan, result: ExecutionResult,
                                user_id: Optional[str] = None,
                                ip_address: Optional[str] = None) -> str:
        record = {
            "event":        "execution",
            "plan_id":      plan.id,
            "result_id":    result.id,
            "user_id":      user_id or "local",
            "action":       plan.intent.action,
            "category":     str(plan.intent.category),
            "capability":   plan.capability,
            "method":       plan.method,
            "risk_level":   str(plan.risk_level),
            "exec_class":   str(plan.execution_class),
            "status":       str(result.status),
            "duration_s":   result.duration_seconds,
            "platform":     str(result.platform),
            "ip_address":   ip_address or "",
            "timestamp":    datetime.now(timezone.utc).isoformat(),
            "raw_input":    plan.intent.raw_input[:256],
            "error":        result.error or "",
            # Governance metadata from SDK adapter
            "governance":   json.dumps(result.metadata) if result.metadata else "{}",
        }
        logger.info("audit", **{k: v for k, v in record.items() if k != "governance"})
        try:
            from neuroshell.storage.repositories.executions import ExecutionRepository
            return await ExecutionRepository().create(record)
        except Exception as e:
            logger.warning("audit_db_write_failed", error=str(e))
            return ""

    async def get_recent(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            from neuroshell.storage.repositories.executions import ExecutionRepository
            return await ExecutionRepository().find_by_user(user_id, limit=limit)
        except Exception:
            return []

    async def get_by_id(self, execution_id: str) -> Optional[Dict[str, Any]]:
        try:
            from neuroshell.storage.repositories.executions import ExecutionRepository
            return await ExecutionRepository().find_by_id(execution_id)
        except Exception:
            return None

    async def get_stats(self, user_id: str) -> Dict[str, Any]:
        """Return execution statistics for a user."""
        try:
            from neuroshell.storage.repositories.executions import ExecutionRepository
            records = await ExecutionRepository().find_by_user(user_id, limit=500)
            total  = len(records)
            success = sum(1 for r in records if r.get("status") == "success")
            blocked = sum(1 for r in records if r.get("status") == "blocked")
            by_action: Dict[str, int] = {}
            for r in records:
                a = r.get("action", "unknown")
                by_action[a] = by_action.get(a, 0) + 1
            return {
                "total":          total,
                "success":        success,
                "failed":         total - success - blocked,
                "blocked":        blocked,
                "success_rate":   round(success / total * 100, 1) if total else 0,
                "top_actions":    sorted(by_action.items(), key=lambda x: -x[1])[:5],
            }
        except Exception as e:
            return {"error": str(e), "total": 0}

    async def export_csv(self, user_id: str, limit: int = 1000) -> str:
        """Export execution history as CSV string."""
        records = await self.get_recent(user_id, limit=limit)
        if not records:
            return "action,status,risk_level,duration_s,timestamp\n"
        lines = ["action,status,risk_level,duration_s,timestamp"]
        for r in records:
            lines.append(f"{r.get('action','')},{r.get('status','')},{r.get('risk_level','')}"
                         f",{r.get('duration_s',0)},{str(r.get('timestamp',''))[:19]}")
        return "\n".join(lines)
