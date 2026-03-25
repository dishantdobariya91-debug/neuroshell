"""
Plugin registry — extensible plugin system for NeuroShell.

Developers can register custom actions as plugins.

Usage:
    from neuroshell.plugins.registry import plugin, register_plugin, execute_plugin

    # Register a custom action
    @plugin(name="update_internal_crm", description="Update our internal CRM system")
    def update_crm(data: dict) -> dict:
        # your custom logic here
        return {"updated": True, "record_id": data.get("id")}

    # Or register a class-based plugin
    class MyPlugin(BasePlugin):
        name = "custom_report"
        description = "Generate custom reports"

        def execute(self, args: dict) -> dict:
            return {"report": "generated"}

    register_plugin(MyPlugin())
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

_PLUGINS: Dict[str, "PluginEntry"] = {}


@dataclass
class PluginEntry:
    name:        str
    description: str
    fn:          Callable
    category:    str = "custom"
    version:     str = "1.0"
    author:      str = ""


class BasePlugin(ABC):
    """Base class for class-based plugins."""
    name:        str = ""
    description: str = ""
    category:    str = "custom"
    version:     str = "1.0"
    author:      str = ""

    @abstractmethod
    def execute(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the plugin action."""

    def to_entry(self) -> PluginEntry:
        return PluginEntry(
            name        = self.name,
            description = self.description,
            fn          = self.execute,
            category    = self.category,
            version     = self.version,
            author      = self.author,
        )


def plugin(
    name: str,
    description: str = "",
    category: str = "custom",
    version: str = "1.0",
    author: str = "",
):
    """Decorator to register a function as a NeuroShell plugin."""
    def decorator(fn: Callable) -> Callable:
        register_plugin_fn(
            name        = name,
            fn          = fn,
            description = description or fn.__doc__ or "",
            category    = category,
            version     = version,
            author      = author,
        )
        return fn
    return decorator


def register_plugin(p: BasePlugin) -> None:
    """Register a class-based plugin."""
    entry = p.to_entry()
    _PLUGINS[entry.name] = entry
    logger.info("plugin_registered", name=entry.name, category=entry.category)


def register_plugin_fn(
    name: str,
    fn: Callable,
    description: str = "",
    category: str = "custom",
    version: str = "1.0",
    author: str = "",
) -> None:
    """Register a function as a plugin directly."""
    _PLUGINS[name] = PluginEntry(
        name=name, description=description, fn=fn,
        category=category, version=version, author=author,
    )
    logger.info("plugin_fn_registered", name=name)


def execute_plugin(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Execute a registered plugin by name."""
    entry = _PLUGINS.get(name)
    if not entry:
        available = list(_PLUGINS.keys())
        raise ValueError(f"Plugin '{name}' not found. Available: {available}")
    logger.info("plugin_execute", name=name)
    try:
        result = entry.fn(args)
        return result if isinstance(result, dict) else {"result": result}
    except Exception as e:
        logger.error("plugin_execute_failed", name=name, error=str(e))
        raise


def get_plugin(name: str) -> Optional[PluginEntry]:
    return _PLUGINS.get(name)


def list_plugins() -> List[Dict[str, str]]:
    return [
        {"name": e.name, "description": e.description,
         "category": e.category, "version": e.version}
        for e in _PLUGINS.values()
    ]


def load_plugins_from_directory(path: str) -> int:
    """
    Auto-discover and load plugins from a directory.
    Any .py file with @plugin decorators will be auto-registered.
    """
    import importlib.util
    import os
    loaded = 0
    for fname in os.listdir(path):
        if fname.endswith(".py") and not fname.startswith("_"):
            fpath = os.path.join(path, fname)
            try:
                spec   = importlib.util.spec_from_file_location(fname[:-3], fpath)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                loaded += 1
                logger.info("plugin_file_loaded", file=fname)
            except Exception as e:
                logger.warning("plugin_file_failed", file=fname, error=str(e))
    return loaded
