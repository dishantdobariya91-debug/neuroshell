"""
Web search capability — search Google/DuckDuckGo and fetch pages.

Supported commands:
  search web for "Python tutorials"
  google "best restaurants near me"
  open browser with "github.com"
  fetch page "https://news.ycombinator.com"
  what is the weather in Mumbai
"""
from __future__ import annotations

import os
import platform
import subprocess
import urllib.parse
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional


class WebCapability:
    USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 Chrome/120.0 Safari/537.36")

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        dispatch = {
            "web_search":   self._web_search,
            "search":       self._web_search,
            "open_browser": self._open_browser,
            "open_url":     self._open_browser,
            "fetch_page":   self._fetch_page,
            "google":       self._web_search,
            "duckduckgo":   self._duckduckgo,
        }
        fn = dispatch.get(method, self._web_search)
        return fn(args)

    # ── DuckDuckGo instant answer API (no API key needed) ─────────────────────
    def _web_search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query = args.get("query", args.get("search", args.get("text", "")))
        if not query:
            raise ValueError("Search query is required")

        # DuckDuckGo Instant Answer API — free, no key needed
        encoded = urllib.parse.urlencode({"q": query, "format": "json",
                                           "no_html": "1", "skip_disambig": "1"})
        url = f"https://api.duckduckgo.com/?{encoded}"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": self.USER_AGENT})
            with urllib.request.urlopen(req, timeout=8) as resp:
                import json
                data = json.loads(resp.read())

            results = []

            # Instant answer
            if data.get("Answer"):
                results.append({
                    "type":    "instant_answer",
                    "title":   "Answer",
                    "snippet": data["Answer"],
                    "url":     "",
                })

            # Abstract
            if data.get("AbstractText"):
                results.append({
                    "type":    "abstract",
                    "title":   data.get("Heading", query),
                    "snippet": data["AbstractText"][:400],
                    "url":     data.get("AbstractURL", ""),
                    "source":  data.get("AbstractSource", ""),
                })

            # Related topics
            for topic in data.get("RelatedTopics", [])[:6]:
                if isinstance(topic, dict) and topic.get("Text"):
                    results.append({
                        "type":    "related",
                        "title":   topic.get("Text", "")[:80],
                        "snippet": topic.get("Text", "")[:200],
                        "url":     topic.get("FirstURL", ""),
                    })

            # Open in browser option
            browser_url = f"https://duckduckgo.com/?q={urllib.parse.quote(query)}"

            return {
                "query":       query,
                "results":     results,
                "count":       len(results),
                "browser_url": browser_url,
                "tip":         f"Run: neuro run \"open browser {browser_url}\" for full results",
            }

        except Exception as e:
            # Fallback: just provide the search URL
            browser_url = f"https://www.google.com/search?q={urllib.parse.quote(query)}"
            return {
                "query":       query,
                "results":     [],
                "count":       0,
                "browser_url": browser_url,
                "error":       str(e),
                "tip":         f"Opening browser: {browser_url}",
            }

    # ── DuckDuckGo explicit ───────────────────────────────────────────────────
    def _duckduckgo(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self._web_search(args)

    # ── Open URL in default browser ───────────────────────────────────────────
    def _open_browser(self, args: Dict[str, Any]) -> Dict[str, Any]:
        url = args.get("url", args.get("query", args.get("text", "")))
        if not url:
            raise ValueError("URL is required")

        # Add https if missing
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        system = platform.system().lower()
        try:
            if system == "windows":
                os.startfile(url)
            elif system == "darwin":
                subprocess.Popen(["open", url])
            else:
                subprocess.Popen(["xdg-open", url])

            return {"opened": True, "url": url,
                    "message": f"Opened {url} in your browser"}
        except Exception as e:
            return {"opened": False, "url": url, "error": str(e)}

    # ── Fetch page text ───────────────────────────────────────────────────────
    def _fetch_page(self, args: Dict[str, Any]) -> Dict[str, Any]:
        url = args.get("url", args.get("query", ""))
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": self.USER_AGENT})
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")

            # Strip HTML tags simply
            import re
            text = re.sub(r"<script[^>]*>.*?</script>", "", raw, flags=re.DOTALL)
            text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()

            return {
                "url":     url,
                "length":  len(text),
                "preview": text[:1000],
                "full":    text[:5000],
            }
        except Exception as e:
            return {"url": url, "error": str(e), "preview": ""}
