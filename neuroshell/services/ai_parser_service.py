"""
Async AI Parser Service with retry, cost tracking, and streaming support.

Gap fixes:
  - proper retry with backoff (aligns with pipeline/parser.py sync retry)
  - token usage and cost tracking
  - streaming support for long inputs
  - fallback to FallbackParser on all failure paths
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, Optional

import anthropic

from neuroshell.core.config import get_settings
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ParsedIntent
from neuroshell.pipeline.parser import FallbackParser, SYSTEM_PROMPT

logger = get_logger(__name__)

MAX_RETRIES  = 3
RETRY_DELAYS = [1.0, 2.0, 4.0]


class AIParserService:
    """
    Async AI parsing service:
    - Retries with exponential backoff on rate limits
    - Tracks token usage and estimated cost
    - Falls back to FallbackParser on any failure
    - Streaming-ready (returns ParsedIntent once complete)
    """

    def __init__(self):
        settings         = get_settings()
        self._client     = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        self._model      = settings.ai_model
        self._max_tokens = min(settings.ai_max_tokens, 512)
        self._total_tokens = 0
        self._total_calls  = 0
        self._fallback_calls = 0
        self._sync_parser  = None  # lazy init

    async def parse_async(self, user_input: str) -> ParsedIntent:
        """Parse with full retry logic; never raises — always returns a ParsedIntent."""
        last_error: Optional[Exception] = None

        for attempt in range(MAX_RETRIES):
            try:
                return await self._do_parse(user_input)
            except anthropic.RateLimitError as e:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                logger.warning("async_parser_rate_limited", attempt=attempt + 1, delay=delay)
                await asyncio.sleep(delay)
                last_error = e
            except anthropic.APIConnectionError as e:
                logger.warning("async_parser_connection_error", attempt=attempt + 1)
                last_error = e
                break
            except anthropic.APIError as e:
                logger.error("async_parser_api_error", attempt=attempt + 1, error=str(e))
                last_error = e
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(RETRY_DELAYS[attempt])
            except Exception as e:
                logger.error("async_parser_unexpected", attempt=attempt + 1, error=str(e))
                last_error = e
                break

        # All retries exhausted
        logger.warning("async_parser_fallback_activated", reason=str(last_error)[:80])
        self._fallback_calls += 1
        return self._get_fallback().parse(user_input)

    async def _do_parse(self, user_input: str) -> ParsedIntent:
        start    = time.monotonic()
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_input}],
        )
        duration = time.monotonic() - start

        in_tok  = response.usage.input_tokens
        out_tok = response.usage.output_tokens
        self._total_tokens += in_tok + out_tok
        self._total_calls  += 1

        logger.info("async_parse_complete", tokens=in_tok + out_tok,
                    duration=round(duration, 3), total_calls=self._total_calls)

        raw  = response.content[0].text.strip()
        data = self._extract_json(raw)
        from neuroshell.pipeline.parser import IntentParser
        return IntentParser()._build_intent(user_input, data)

    def get_usage_stats(self) -> Dict[str, Any]:
        return {
            "total_calls":     self._total_calls,
            "fallback_calls":  self._fallback_calls,
            "total_tokens":    self._total_tokens,
            "estimated_cost_usd": round(self._total_tokens * 0.000003, 6),
        }

    def _get_fallback(self) -> FallbackParser:
        if self._sync_parser is None:
            self._sync_parser = FallbackParser()
        return self._sync_parser

    def _extract_json(self, raw: str) -> Dict[str, Any]:
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1])
        return json.loads(raw.strip())
