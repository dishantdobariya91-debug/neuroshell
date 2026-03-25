"""Celery retry tasks — dead-letter queue and failed execution recovery."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from neuroshell.workers.celery_app import celery_app
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@celery_app.task(name="neuroshell.workers.retry_tasks.retry_failed_execution",
                 bind=True, max_retries=3, default_retry_delay=30)
def retry_failed_execution(self, plan_id: str, raw_input: str,
                            user_id: Optional[str] = None, attempt: int = 1) -> Dict[str, Any]:
    """Re-queue a failed execution for retry with exponential backoff."""
    logger.info("retry_attempt", plan_id=plan_id, attempt=attempt, task_id=self.request.id)
    try:
        from neuroshell.workers.execution_tasks import run_background_execution
        result = run_background_execution(raw_input=raw_input, user_id=user_id)
        logger.info("retry_succeeded", plan_id=plan_id, attempt=attempt)
        return {"plan_id": plan_id, "attempt": attempt, "result": result}
    except Exception as exc:
        logger.error("retry_failed", plan_id=plan_id, attempt=attempt, error=str(exc))
        raise self.retry(exc=exc, countdown=30 * attempt)


@celery_app.task(name="neuroshell.workers.retry_tasks.cleanup_expired_tokens")
def cleanup_expired_tokens() -> Dict[str, Any]:
    """Periodic task: remove expired refresh tokens from DB."""
    import asyncio
    async def _run():
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import RefreshTokenModel
        from sqlalchemy import delete
        now = datetime.now(timezone.utc)
        async with get_db_session() as db:
            result = await db.execute(
                delete(RefreshTokenModel).where(RefreshTokenModel.expires_at < now)
            )
            return result.rowcount
    loop = asyncio.new_event_loop()
    try:
        deleted = loop.run_until_complete(_run())
    except Exception as e:
        logger.warning("token_cleanup_error", error=str(e))
        deleted = 0
    finally:
        loop.close()
    logger.info("expired_tokens_cleaned", count=deleted)
    return {"deleted": deleted}


@celery_app.task(name="neuroshell.workers.retry_tasks.reset_monthly_usage")
def reset_monthly_usage() -> Dict[str, Any]:
    """Monthly task: reset execution counters for all users."""
    import asyncio
    async def _run():
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import SubscriptionModel
        from sqlalchemy import update
        async with get_db_session() as db:
            result = await db.execute(
                update(SubscriptionModel).values(executions_this_month=0)
            )
            return result.rowcount
    loop = asyncio.new_event_loop()
    try:
        updated = loop.run_until_complete(_run())
    except Exception as e:
        logger.warning("monthly_reset_error", error=str(e))
        updated = 0
    finally:
        loop.close()
    logger.info("monthly_usage_reset", users_updated=updated)
    return {"users_updated": updated}
