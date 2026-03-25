"""
Connector registry — discovers and manages all available connectors.
"""
from __future__ import annotations
from typing import Dict, List, Optional, Type
from neuroshell.connectors.base import BaseConnector
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

_REGISTRY: Dict[str, BaseConnector] = {}


def register(connector: BaseConnector) -> None:
    _REGISTRY[connector.name] = connector
    logger.debug("connector_registered", name=connector.name,
                 actions=connector.supported_actions)


def get(name: str) -> Optional[BaseConnector]:
    return _REGISTRY.get(name)


def find_for_action(action: str) -> Optional[BaseConnector]:
    """Return the first registered connector that supports action."""
    for c in _REGISTRY.values():
        if c.supports(action):
            return c
    return None


def all_connectors() -> List[BaseConnector]:
    return list(_REGISTRY.values())


def list_names() -> List[str]:
    return list(_REGISTRY.keys())


def bootstrap() -> None:
    """Register all built-in connectors."""
    from neuroshell.connectors.microsoft.connector import MicrosoftConnector
    from neuroshell.connectors.gmail.connector import GmailConnector
    from neuroshell.connectors.clio.connector import ClioConnector
    from neuroshell.connectors.ringcentral.connector import RingCentralConnector
    from neuroshell.connectors.salesforce.connector import SalesforceConnector
    for cls in [GmailConnector, MicrosoftConnector, ClioConnector,  # Gmail first — SMTP always works
                RingCentralConnector, SalesforceConnector]:
        try:
            register(cls())
        except Exception as e:
            logger.warning("connector_bootstrap_failed", connector=cls.__name__, error=str(e))
    logger.info("connectors_bootstrapped", count=len(_REGISTRY))
