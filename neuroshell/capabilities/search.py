"""
File search capability — find files by name, content, extension, or size.

Supported commands:
  find files named "report.pdf"
  search for *.log files in C:/logs
  find files larger than 100MB
  search files containing "password" in Documents
  find recently modified files
"""
from __future__ import annotations

import fnmatch
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


class SearchCapability:
    MAX_RESULTS = 200

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        dispatch = {
            "find_files":        self._find_files,
            "find_by_content":   self._find_by_content,
            "find_by_extension": self._find_by_extension,
            "find_recent":       self._find_recent,
            "find_large":        self._find_large,
            "search":            self._find_files,   # alias
        }
        fn = dispatch.get(method, self._find_files)
        return fn(args)

    # ── Find files by name pattern ────────────────────────────────────────────
    def _find_files(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query      = args.get("query", args.get("name", args.get("pattern", "*")))
        search_dir = args.get("path", args.get("directory", str(Path.home())))
        max_depth  = int(args.get("depth", 5))
        results    = []

        search_path = Path(os.path.expanduser(search_dir))
        if not search_path.exists():
            search_path = Path.home()

        # Build glob pattern
        if "*" not in query and "." not in query:
            pattern = f"*{query}*"   # partial match
        else:
            pattern = query

        try:
            results = self._walk_find(search_path, pattern, max_depth)
        except PermissionError:
            pass

        return {
            "query":   query,
            "path":    str(search_path),
            "count":   len(results),
            "results": results[:self.MAX_RESULTS],
        }

    # ── Find files containing text ────────────────────────────────────────────
    def _find_by_content(self, args: Dict[str, Any]) -> Dict[str, Any]:
        text       = args.get("text", args.get("content", args.get("query", "")))
        search_dir = args.get("path", str(Path.home()))
        extensions = args.get("extensions", [".txt", ".py", ".js", ".ts", ".md",
                                              ".json", ".csv", ".log", ".yaml", ".toml"])
        results    = []
        searched   = 0

        search_path = Path(os.path.expanduser(search_dir))

        for root, dirs, files in os.walk(search_path):
            # Skip hidden and system dirs
            dirs[:] = [d for d in dirs if not d.startswith(".")
                       and d not in ("node_modules", "__pycache__", "venv", ".git")]
            for fname in files:
                fpath = Path(root) / fname
                if extensions and fpath.suffix.lower() not in extensions:
                    continue
                searched += 1
                try:
                    content = fpath.read_text(encoding="utf-8", errors="ignore")
                    if text.lower() in content.lower():
                        line_num = next(
                            (i + 1 for i, line in enumerate(content.splitlines())
                             if text.lower() in line.lower()), None
                        )
                        results.append({
                            "path":     str(fpath),
                            "name":     fname,
                            "size":     fpath.stat().st_size,
                            "line":     line_num,
                        })
                except Exception:
                    pass
                if len(results) >= self.MAX_RESULTS:
                    break

        return {
            "text":     text,
            "searched": searched,
            "count":    len(results),
            "results":  results,
        }

    # ── Find by extension ─────────────────────────────────────────────────────
    def _find_by_extension(self, args: Dict[str, Any]) -> Dict[str, Any]:
        ext        = args.get("extension", args.get("ext", ".pdf"))
        if not ext.startswith("."):
            ext = f".{ext}"
        search_dir = args.get("path", str(Path.home()))
        return self._find_files({**args, "query": f"*{ext}",
                                  "path": search_dir})

    # ── Find recently modified ────────────────────────────────────────────────
    def _find_recent(self, args: Dict[str, Any]) -> Dict[str, Any]:
        hours      = int(args.get("hours", args.get("since_hours", 24)))
        search_dir = args.get("path", str(Path.home()))
        cutoff     = time.time() - hours * 3600
        results    = []

        search_path = Path(os.path.expanduser(search_dir))
        for root, dirs, files in os.walk(search_path):
            dirs[:] = [d for d in dirs if not d.startswith(".")
                       and d not in ("node_modules", "__pycache__", "venv", ".git")]
            for fname in files:
                fpath = Path(root) / fname
                try:
                    mtime = fpath.stat().st_mtime
                    if mtime >= cutoff:
                        results.append({
                            "path":     str(fpath),
                            "name":     fname,
                            "size":     fpath.stat().st_size,
                            "modified": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
                        })
                except Exception:
                    pass
            if len(results) >= self.MAX_RESULTS:
                break

        results.sort(key=lambda x: x["modified"], reverse=True)
        return {
            "since_hours": hours,
            "path":        str(search_path),
            "count":       len(results),
            "results":     results[:self.MAX_RESULTS],
        }

    # ── Find large files ──────────────────────────────────────────────────────
    def _find_large(self, args: Dict[str, Any]) -> Dict[str, Any]:
        min_mb     = float(args.get("min_mb", args.get("size_mb", 100)))
        search_dir = args.get("path", str(Path.home()))
        min_bytes  = int(min_mb * 1024 * 1024)
        results    = []

        search_path = Path(os.path.expanduser(search_dir))
        for root, dirs, files in os.walk(search_path):
            dirs[:] = [d for d in dirs if not d.startswith(".")
                       and d not in ("node_modules", "__pycache__", "venv", ".git")]
            for fname in files:
                fpath = Path(root) / fname
                try:
                    size = fpath.stat().st_size
                    if size >= min_bytes:
                        results.append({
                            "path":    str(fpath),
                            "name":    fname,
                            "size_mb": round(size / 1024 / 1024, 2),
                            "size":    size,
                        })
                except Exception:
                    pass

        results.sort(key=lambda x: x["size"], reverse=True)
        return {
            "min_mb":  min_mb,
            "path":    str(search_path),
            "count":   len(results),
            "results": results[:self.MAX_RESULTS],
        }

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _walk_find(self, root: Path, pattern: str,
                   max_depth: int, depth: int = 0) -> List[Dict]:
        if depth > max_depth:
            return []
        results = []
        try:
            for item in root.iterdir():
                if item.name.startswith("."):
                    continue
                if fnmatch.fnmatch(item.name.lower(), pattern.lower()):
                    results.append({
                        "path":  str(item),
                        "name":  item.name,
                        "type":  "dir" if item.is_dir() else "file",
                        "size":  item.stat().st_size if item.is_file() else 0,
                    })
                if item.is_dir() and item.name not in \
                   ("node_modules", "__pycache__", "venv", ".git",
                    "Windows", "System32", "$Recycle.Bin"):
                    results.extend(
                        self._walk_find(item, pattern, max_depth, depth + 1)
                    )
                if len(results) >= self.MAX_RESULTS:
                    break
        except PermissionError:
            pass
        return results
