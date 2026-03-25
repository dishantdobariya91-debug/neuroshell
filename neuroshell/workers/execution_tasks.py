"""Celery execution tasks with Redis-backed idempotency."""
from __future__ import annotations
import hashlib
import json
import time
from typing import Any, Dict, Optional
from neuroshell.workers.celery_app import celery_app
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)
_IDEMPOTENCY_TTL = 3600  # 1 hour


def _idempotency_key(raw_input: str, user_id: Optional[str]) -> str:
    return f"idempotency:{hashlib.sha256(f'{user_id}:{raw_input}'.encode()).hexdigest()}"


def _check_and_claim(key: str) -> Optional[Dict]:
    """Redis-based idempotency check. Returns cached result or None."""
    try:
        import redis as _redis
        from neuroshell.core.config import get_settings
        r = _redis.from_url(get_settings().redis_url, socket_connect_timeout=1,
                            socket_timeout=1, decode_responses=True)
        cached = r.get(key)
        if cached:
            return json.loads(cached)
        # Claim the key atomically with a 30-second lock
        r.set(key, json.dumps({"status": "processing"}), ex=30, nx=True)
        return None
    except Exception:
        return None  # Redis unavailable — allow execution


def _store_result(key: str, result: Dict) -> None:
    try:
        import redis as _redis
        from neuroshell.core.config import get_settings
        r = _redis.from_url(get_settings().redis_url, decode_responses=True)
        r.setex(key, _IDEMPOTENCY_TTL, json.dumps(result))
    except Exception:
        pass


@celery_app.task(bind=True,
                 name="neuroshell.workers.execution_tasks.run_background_execution",
                 max_retries=2, default_retry_delay=5)
def run_background_execution(self, raw_input: str,
                              user_id: Optional[str] = None,
                              override_permissions: Optional[list] = None) -> Dict[str, Any]:
    logger.info("worker_start", task_id=self.request.id, input=raw_input[:80])

    # Redis idempotency check
    ikey   = _idempotency_key(raw_input, user_id)
    cached = _check_and_claim(ikey)
    if cached and cached.get("status") != "processing":
        logger.info("worker_idempotent_return", task_id=self.request.id)
        return cached

    try:
        from neuroshell.pipeline.pro import PipelineOrchestrator
        perms  = set(override_permissions) if override_permissions else None
        result = PipelineOrchestrator(
            confirm_fn=lambda _: True, user_permissions=perms
        ).run(raw_input)

        output = {
            "task_id":   self.request.id,
            "result_id": result.id,
            "status":    result.status.value,
            "output":    result.output,
            "error":     result.error,
            "duration":  result.duration_seconds,
        }
        _store_result(ikey, output)
        logger.info("worker_complete", task_id=self.request.id, status=result.status)
        return output
    except Exception as exc:
        logger.error("worker_error", task_id=self.request.id, error=str(exc))
        raise self.retry(exc=exc)


@celery_app.task(name="neuroshell.workers.execution_tasks.run_shell_async")
def run_shell_async(command: str) -> Dict[str, Any]:
    from neuroshell.adapters.factory import get_platform_adapter
    return get_platform_adapter().run_shell_command(command).model_dump()
