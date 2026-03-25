"""Reminder repository."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import select

from neuroshell.storage.db import get_db_session
from neuroshell.storage.models import ReminderModel


class ReminderRepository:
    async def create(self, record: Dict[str, Any]) -> str:
        async with get_db_session() as db:
            model = ReminderModel(
                task_id=record.get("task_id", ""),
                user_id=record.get("user_id"),
                message=record.get("message", ""),
                when_iso=record.get("when_iso", ""),
            )
            db.add(model)
            await db.flush()
            return model.id

    async def find_all(self, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        async with get_db_session() as db:
            q = select(ReminderModel)
            if user_id:
                q = q.where(ReminderModel.user_id == user_id)
            result = await db.execute(q.order_by(ReminderModel.when_iso))
            rows = result.scalars().all()
            return [
                {
                    "id":       r.id,
                    "message":  r.message,
                    "when_iso": r.when_iso,
                    "fired":    r.fired,
                }
                for r in rows
            ]

    async def mark_fired(self, reminder_id: str) -> None:
        async with get_db_session() as db:
            result = await db.execute(
                select(ReminderModel).where(ReminderModel.id == reminder_id)
            )
            reminder = result.scalar_one_or_none()
            if reminder:
                reminder.fired = True
