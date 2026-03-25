"""
Browser automation agent — Playwright-based.

Supports:
  - Fill web forms
  - Click elements
  - Navigate pages
  - Screenshot verification
  - Login via browser
"""
from __future__ import annotations
import asyncio
import base64
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BrowserStep:
    action:  str                   # navigate, click, fill, screenshot, wait
    target:  str = ""              # URL or CSS selector
    value:   str = ""              # text to type
    timeout: int = 10000           # ms


@dataclass
class BrowserResult:
    success:       bool
    action:        str
    screenshots:   List[str] = field(default_factory=list)   # base64 PNG
    page_text:     str = ""
    page_url:      str = ""
    error:         str = ""
    evidence:      Dict[str, Any] = field(default_factory=dict)


class BrowserAgent:
    """
    Playwright-based browser automation.

    Requires: pip install playwright && playwright install chromium
    """

    def __init__(self, headless: bool = True):
        self._headless = headless
        self._browser  = None
        self._page     = None

    async def __aenter__(self):
        await self._launch()
        return self

    async def __aexit__(self, *_):
        await self._close()

    async def _launch(self):
        try:
            from playwright.async_api import async_playwright
            self._pw      = await async_playwright().start()
            self._browser = await self._pw.chromium.launch(headless=self._headless)
            self._page    = await self._browser.new_page()
            logger.info("browser_launched", headless=self._headless)
        except ImportError:
            raise RuntimeError(
                "Playwright not installed. Run: pip install playwright && playwright install chromium"
            )

    async def _close(self):
        try:
            if self._browser:
                await self._browser.close()
            if hasattr(self, '_pw'):
                await self._pw.stop()
        except Exception:
            pass

    async def navigate(self, url: str, wait_for: str = "load") -> BrowserResult:
        try:
            await self._page.goto(url, wait_until=wait_for, timeout=30000)
            return BrowserResult(success=True, action="navigate",
                                  page_url=self._page.url)
        except Exception as e:
            return BrowserResult(success=False, action="navigate", error=str(e))

    async def click(self, selector: str, timeout: int = 5000) -> BrowserResult:
        try:
            await self._page.click(selector, timeout=timeout)
            return BrowserResult(success=True, action="click", page_url=self._page.url)
        except Exception as e:
            return BrowserResult(success=False, action="click", error=str(e))

    async def fill(self, selector: str, value: str) -> BrowserResult:
        try:
            await self._page.fill(selector, value)
            return BrowserResult(success=True, action="fill")
        except Exception as e:
            return BrowserResult(success=False, action="fill", error=str(e))

    async def screenshot(self) -> str:
        """Take screenshot, return base64-encoded PNG."""
        try:
            png = await self._page.screenshot(type="png")
            return base64.b64encode(png).decode()
        except Exception:
            return ""

    async def get_text(self) -> str:
        try:
            return await self._page.inner_text("body")
        except Exception:
            return ""

    async def run_steps(self, steps: List[BrowserStep],
                         verify: bool = True) -> BrowserResult:
        """Run a sequence of browser steps with optional before/after screenshots."""
        before_shot = await self.screenshot() if verify else ""
        errors      = []

        for step in steps:
            if step.action == "navigate":
                r = await self.navigate(step.target)
            elif step.action == "click":
                r = await self.click(step.target, step.timeout)
            elif step.action == "fill":
                r = await self.fill(step.target, step.value)
            elif step.action == "wait":
                await asyncio.sleep(step.timeout / 1000)
                r = BrowserResult(success=True, action="wait")
            else:
                r = BrowserResult(success=False, action=step.action,
                                   error=f"Unknown action: {step.action}")
            if not r.success:
                errors.append(f"{step.action}: {r.error}")

        after_shot = await self.screenshot() if verify else ""
        page_text  = await self.get_text()

        return BrowserResult(
            success    = len(errors) == 0,
            action     = "run_steps",
            screenshots = [s for s in [before_shot, after_shot] if s],
            page_text  = page_text[:2000],
            page_url   = self._page.url,
            error      = "; ".join(errors),
            evidence   = {
                "steps_run":      len(steps),
                "steps_failed":   len(errors),
                "before_screenshot": bool(before_shot),
                "after_screenshot":  bool(after_shot),
            },
        )


async def verify_page(
    agent,
    expected_text: str = "",
    expected_url_contains: str = "",
) -> dict:
    """Post-action DOM verification — check text or URL matches expectation."""
    page_text = await agent.get_text()
    page_url  = agent._page.url if agent._page else ""

    text_ok = (not expected_text) or (expected_text.lower() in page_text.lower())
    url_ok   = (not expected_url_contains) or (expected_url_contains in page_url)

    return {
        "verified":   text_ok and url_ok,
        "text_match": text_ok,
        "url_match":  url_ok,
        "page_url":   page_url,
        "text_snippet": page_text[:200],
    }


async def fill_form(url: str, form_data: Dict[str, str],
                     submit_selector: Optional[str] = None) -> BrowserResult:
    """
    High-level: navigate to URL, fill form fields, optionally submit.

    form_data: {css_selector: value_to_type}
    """
    steps = [BrowserStep(action="navigate", target=url)]
    for selector, value in form_data.items():
        steps.append(BrowserStep(action="fill", target=selector, value=value))
    if submit_selector:
        steps.append(BrowserStep(action="click", target=submit_selector))

    async with BrowserAgent() as agent:
        return await agent.run_steps(steps)
