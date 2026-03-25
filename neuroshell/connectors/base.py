"""
Base connector contract — every NeuroShell connector implements this.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class ConnectorContext:
    user_id:       str
    access_token:  str = ""
    refresh_token: str = ""
    config:        Dict[str, Any] = field(default_factory=dict)
    dry_run:       bool = False


@dataclass
class ConnectorResult:
    success:     bool
    action:      str
    connector:   str
    data:        Dict[str, Any] = field(default_factory=dict)
    error:       str = ""
    evidence:    Dict[str, Any] = field(default_factory=dict)
    executed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class BaseConnector(ABC):
    name:              str = "base"
    display_name:      str = "Base Connector"
    supported_actions: List[str] = []
    requires_oauth:    bool = False

    @abstractmethod
    async def authenticate(self, context: ConnectorContext) -> ConnectorContext: ...
    @abstractmethod
    async def validate_permissions(self, action: str, context: ConnectorContext) -> bool: ...
    @abstractmethod
    async def dry_run(self, action: str, args: Dict[str, Any], context: ConnectorContext) -> ConnectorResult: ...
    @abstractmethod
    async def execute(self, action: str, args: Dict[str, Any], context: ConnectorContext) -> ConnectorResult: ...
    @abstractmethod
    async def verify(self, result: ConnectorResult, context: ConnectorContext) -> ConnectorResult: ...

    def supports(self, action: str) -> bool:
        return action in self.supported_actions

    def _ok(self, action: str, data: Dict, evidence: Optional[Dict] = None) -> ConnectorResult:
        return ConnectorResult(success=True, action=action, connector=self.name,
                               data=data, evidence=evidence or {})

    def _err(self, action: str, error: str) -> ConnectorResult:
        return ConnectorResult(success=False, action=action,
                               connector=self.name, error=error)
