"""Microsoft Graph API client with retry, timeout, pagination."""
from __future__ import annotations
import time
from typing import Any, Dict, List, Optional
import httpx
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

GRAPH_BASE    = "https://graph.microsoft.com/v1.0"
MAX_RETRIES   = 3
RETRY_DELAYS  = [1.0, 2.0, 4.0]
DEFAULT_TIMEOUT = 20.0


class GraphClient:
    def __init__(self, access_token: str, timeout: float = DEFAULT_TIMEOUT):
        self._token   = access_token
        self._timeout = timeout
        self._headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type":  "application/json",
        }

    async def get(self, path: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        return await self._request("GET", path, params=params)

    async def post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        return await self._request("POST", path, json=body)

    async def delete(self, path: str) -> bool:
        try:
            await self._request("DELETE", path)
            return True
        except Exception:
            return False

    async def get_list(self, path: str, top: int = 25) -> List[Dict[str, Any]]:
        results = []
        url     = f"{GRAPH_BASE}{path}"
        params  = {"$top": top}
        pages   = 0
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            while url and pages < 3:
                resp = await client.get(url, headers=self._headers, params=params)
                resp.raise_for_status()
                data = resp.json()
                results.extend(data.get("value", []))
                url    = data.get("@odata.nextLink")
                params = None
                pages += 1
        return results

    async def _request(self, method: str, path: str,
                       json: Optional[Dict] = None,
                       params: Optional[Dict] = None) -> Dict[str, Any]:
        url = f"{GRAPH_BASE}{path}"
        last_error: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.request(method, url, headers=self._headers,
                                                json=json, params=params)
                    if resp.status_code == 429:
                        retry_after = int(resp.headers.get("Retry-After", RETRY_DELAYS[attempt]))
                        logger.warning("graph_rate_limited", attempt=attempt + 1, path=path)
                        time.sleep(min(retry_after, 10))
                        continue
                    if resp.status_code >= 500 and attempt < MAX_RETRIES - 1:
                        time.sleep(RETRY_DELAYS[attempt])
                        continue
                    resp.raise_for_status()
                    return resp.json() if resp.content else {}
            except httpx.TimeoutException as e:
                last_error = e
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAYS[attempt])
            except httpx.HTTPStatusError:
                raise
            except Exception as e:
                last_error = e
                break
        raise RuntimeError(f"Graph API failed after {MAX_RETRIES} attempts: {last_error}")
