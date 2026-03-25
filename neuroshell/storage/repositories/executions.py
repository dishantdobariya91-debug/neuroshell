"""Execution repository — full CRUD with find_by_id."""
from __future__ import annotations
from typing import Any, Dict, List, Optional
from sqlalchemy import desc, select
from neuroshell.storage.db import get_db_session
from neuroshell.storage.models import ExecutionModel


class ExecutionRepository:
    async def create(self, record: Dict[str, Any]) -> str:
        async with get_db_session() as db:
            model = ExecutionModel(**{k: v for k, v in record.items()
                                      if hasattr(ExecutionModel, k)})
            db.add(model)
            await db.flush()
            return model.id

    async def find_by_user(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        async with get_db_session() as db:
            result = await db.execute(
                select(ExecutionModel).where(ExecutionModel.user_id == user_id)
                .order_by(desc(ExecutionModel.timestamp)).limit(limit)
            )
            return [self._to_dict(r) for r in result.scalars().all()]

    async def find_by_id(self, execution_id: str) -> Optional[Dict[str, Any]]:
        async with get_db_session() as db:
            result = await db.execute(
                select(ExecutionModel).where(ExecutionModel.id == execution_id)
            )
            row = result.scalar_one_or_none()
            return self._to_dict(row) if row else None

    async def find_recent_all(self, limit: int = 100) -> List[Dict[str, Any]]:
        async with get_db_session() as db:
            result = await db.execute(
                select(ExecutionModel).order_by(desc(ExecutionModel.timestamp)).limit(limit)
            )
            return [self._to_dict(r) for r in result.scalars().all()]

    def _to_dict(self, model: ExecutionModel) -> Dict[str, Any]:
        return {
            "id":         model.id,
            "user_id":    model.user_id,
            "action":     model.action,
            "status":     model.status,
            "risk_level": model.risk_level,
            "duration_s": model.duration_s,
            "platform":   model.platform,
            "timestamp":  model.timestamp.isoformat() if model.timestamp else None,
            "error":      model.error or "",
        }
