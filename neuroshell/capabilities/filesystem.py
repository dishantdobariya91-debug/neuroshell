"""Filesystem capability — adapter-agnostic file operations."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.adapters.factory import get_platform_adapter
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class FilesystemCapability:
    """
    Filesystem operations dispatched through the active platform adapter.
    This class is registered with the Executor as the 'filesystem' capability.
    """

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        adapter = get_platform_adapter()
        dispatch = {
            "list_directory": self._list_directory,
            "read_file":      self._read_file,
            "write_file":     self._write_file,
            "delete_file":    self._delete_file,
            "move_file":      self._move_file,
            "copy_file":      self._copy_file,
        }
        fn = dispatch.get(method)
        if fn is None:
            raise ValueError(f"Unknown filesystem method: {method}")
        return fn(adapter, args)

    def _list_directory(self, adapter, args):
        import os
        path = args.get("path", "") or ""
        # Use cwd for empty, relative "current", or "." path references
        CURRENT_ALIASES = {"", ".", "current", "current directory",
                           "current folder", "here", "cwd"}
        if path.lower().strip() in CURRENT_ALIASES:
            path = os.getcwd()
        path = adapter.normalize_path(path)
        entries = adapter.list_directory(path)
        return {
            "path": path,
            "count": len(entries),
            "entries": [e.model_dump() for e in entries],
        }

    def _read_file(self, adapter, args):
        path = adapter.normalize_path(args["path"])
        content = adapter.read_file(path)
        return {"path": path, "content": content, "size": len(content)}

    def _write_file(self, adapter, args):
        path = adapter.normalize_path(args["path"])
        content = args.get("content", "")
        adapter.write_file(path, content)
        return {"path": path, "written": len(content)}

    def _delete_file(self, adapter, args):
        path = adapter.normalize_path(args["path"])
        adapter.delete_path(path)
        return {"path": path, "deleted": True}

    def _move_file(self, adapter, args):
        import shutil
        src = adapter.normalize_path(args["source"])
        dst = adapter.normalize_path(args["destination"])
        shutil.move(src, dst)
        return {"source": src, "destination": dst}

    def _copy_file(self, adapter, args):
        import shutil
        src = adapter.normalize_path(args["source"])
        dst = adapter.normalize_path(args["destination"])
        shutil.copy2(src, dst)
        return {"source": src, "destination": dst}
