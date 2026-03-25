"""Platform adapter factory — detects OS and returns the correct adapter."""

from __future__ import annotations

import platform
from functools import lru_cache

from neuroshell.adapters.base import PlatformAdapter
from neuroshell.core.errors import UnsupportedPlatformError


@lru_cache(maxsize=1)
def get_platform_adapter() -> PlatformAdapter:
    """
    Detect the current OS and return the matching adapter.

    This is the ONLY place in the codebase that should check platform.system().
    All pipeline code should call this function.
    """
    system = platform.system().lower()

    if system == "windows":
        from neuroshell.adapters.windows.adapter import WindowsAdapter
        return WindowsAdapter()

    if system == "linux":
        from neuroshell.adapters.linux.adapter import LinuxAdapter
        return LinuxAdapter()

    if system == "darwin":
        from neuroshell.adapters.macos.adapter import MacOSAdapter
        return MacOSAdapter()

    raise UnsupportedPlatformError(system)


def get_platform_name() -> str:
    return get_platform_adapter().get_platform_name()
