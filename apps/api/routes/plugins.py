"""Plugin management routes."""

from __future__ import annotations

from fastapi import APIRouter
from neuroshell.core.models import ApiResponse

router = APIRouter()


@router.get("/", response_model=ApiResponse)
async def list_plugins():
    from neuroshell.plugins.registry import PluginRegistry
    plugins = PluginRegistry().list_plugins()
    return ApiResponse(success=True, data={"plugins": plugins})


@router.post("/{name}/enable", response_model=ApiResponse)
async def enable_plugin(name: str):
    from neuroshell.plugins.registry import PluginRegistry
    ok = PluginRegistry().set_enabled(name, True)
    return ApiResponse(success=ok, data={"name": name, "enabled": True})


@router.post("/{name}/disable", response_model=ApiResponse)
async def disable_plugin(name: str):
    from neuroshell.plugins.registry import PluginRegistry
    ok = PluginRegistry().set_enabled(name, False)
    return ApiResponse(success=ok, data={"name": name, "enabled": False})
