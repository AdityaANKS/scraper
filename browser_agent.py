"""
================================================================================
BROWSER_AGENT.PY - Autonomous Human-like Browser Agent (browser-use & CDP)
================================================================================
Version: 1.0
Last Updated: 2026

Enables Keon AI to spin up local Chromium instances, navigate the web like a human,
click interactive elements, fill forms, execute Chrome DevTools Protocol (CDP)
commands, and solve multi-step website tasks autonomously.
================================================================================
"""

import os
import sys
import asyncio
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime

logger = logging.getLogger("browser_agent")

# Path for saving browser screenshots and logs
SCREENSHOTS_DIR = os.path.join(os.path.expanduser("~"), "scraper", "screenshots")
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)


class BrowserAgent:
    """
    Autonomous Chromium browser controller using Playwright & Chrome DevTools Protocol (CDP).
    Optionally bridges to `browser_use.Agent` for end-to-end multi-step web workflows.
    """

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.cdp_session = None
        self._is_initialized = False

    async def _ensure_browser(self, headless: bool = True):
        """Start Chromium browser session if not already running."""
        if self._is_initialized and self.page and not self.page.is_closed():
            return

        try:
            from playwright.async_api import async_playwright
            self.playwright = await async_playwright().start()
            
            # Launch Chromium with anti-bot and stealth flags
            self.browser = await self.playwright.chromium.launch(
                headless=headless,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--window-size=1280,800"
                ]
            )
            self.context = await self.browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
            )
            self.page = await self.context.new_page()
            
            # Attach Chrome DevTools Protocol (CDP) session
            self.cdp_session = await self.context.new_cdp_session(self.page)
            self._is_initialized = True
        except Exception as e:
            logger.warning(f"Browser launch note: {e}")
            raise

    async def navigate(self, url: str, headless: bool = True) -> Dict[str, Any]:
        """
        Open a URL in Chromium, wait for load, and return page title, status, and interactive elements.
        """
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url

        await self._ensure_browser(headless=headless)
        
        response = await self.page.goto(url, wait_until="domcontentloaded", timeout=25000)
        title = await self.page.title()
        status = response.status if response else 200

        # Extract interactive elements summary via DOM evaluation
        interactive_summary = await self.page.evaluate("""() => {
            const items = [];
            const elements = document.querySelectorAll('button, a, input, select, textarea, [role="button"]');
            for (let i = 0; i < Math.min(elements.length, 30); i++) {
                const el = elements[i];
                const rect = el.getBoundingClientRect();
                if (rect.width > 0 && rect.height > 0) {
                    items.push({
                        tag: el.tagName.toLowerCase(),
                        text: (el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').trim().substring(0, 50),
                        id: el.id || '',
                        name: el.getAttribute('name') || '',
                        type: el.getAttribute('type') || ''
                    });
                }
            }
            return items;
        }""")

        return {
            "success": True,
            "url": url,
            "title": title,
            "status": status,
            "interactive_elements_count": len(interactive_summary),
            "interactive_elements": interactive_summary[:15],
            "message": f"Navigated to '{title}' ({url})"
        }

    async def click(self, selector_or_text: str) -> Dict[str, Any]:
        """Click element by CSS selector or inner text."""
        if not self.page or self.page.is_closed():
            return {"success": False, "error": "No active browser page. Navigate to a URL first."}

        try:
            # Try as CSS selector first
            if selector_or_text.startswith(('#', '.', '[', 'button', 'a', 'input')):
                await self.page.click(selector_or_text, timeout=5000)
            else:
                # Click by text
                await self.page.get_by_text(selector_or_text).first.click(timeout=5000)
            
            await self.page.wait_for_timeout(1000)
            return {"success": True, "message": f"Clicked element: '{selector_or_text}'", "url": self.page.url}
        except Exception as e:
            return {"success": False, "error": f"Failed to click '{selector_or_text}': {str(e)}"}

    async def type_text(self, selector: str, text: str) -> Dict[str, Any]:
        """Type text into an input field or textarea."""
        if not self.page or self.page.is_closed():
            return {"success": False, "error": "No active browser page. Navigate to a URL first."}

        try:
            await self.page.fill(selector, text, timeout=5000)
            return {"success": True, "message": f"Typed text into '{selector}'"}
        except Exception as e:
            return {"success": False, "error": f"Failed to type into '{selector}': {str(e)}"}

    async def screenshot(self, url: Optional[str] = None, output_path: Optional[str] = None) -> Dict[str, Any]:
        """Capture screenshot of the active page or navigate to URL and capture."""
        if url:
            await self.navigate(url)

        if not self.page or self.page.is_closed():
            return {"success": False, "error": "No active browser page."}

        if not output_path:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = os.path.join(SCREENSHOTS_DIR, f"shot_{timestamp}.png")

        await self.page.screenshot(path=output_path, full_page=False)
        return {
            "success": True,
            "filepath": output_path,
            "url": self.page.url,
            "message": f"Screenshot saved to: {output_path}"
        }

    async def evaluate_cdp(self, script: str) -> Dict[str, Any]:
        """Evaluate arbitrary JavaScript via Chrome DevTools Protocol (CDP)."""
        if not self.cdp_session:
            await self._ensure_browser()

        try:
            res = await self.cdp_session.send("Runtime.evaluate", {
                "expression": script,
                "returnByValue": True,
                "awaitPromise": True
            })
            return {"success": True, "result": res.get("result", {}).get("value")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def run_autonomous_task(self, task: str, max_steps: int = 10, headless: bool = True) -> Dict[str, Any]:
        """
        Execute an autonomous multi-step web goal using `browser_use.Agent` or native CDP agent loop.
        """
        # Try browser_use library first
        try:
            from browser_use import Agent as BUAgent
            
            # Check for API key in env
            api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("NVIDIA_API_KEY")
            
            if api_key:
                from langchain_openai import ChatOpenAI
                base_url = "https://integrate.api.nvidia.com/v1" if "nvapi-" in api_key else None
                model_name = "meta/llama-3.3-70b-instruct" if "nvapi-" in api_key else "gpt-4o"
                
                llm = ChatOpenAI(
                    model=model_name,
                    api_key=api_key,
                    base_url=base_url
                )
                
                agent = BUAgent(task=task, llm=llm, max_steps=max_steps)
                history = await agent.run()
                return {
                    "success": True,
                    "task": task,
                    "result": str(history.final_result() if hasattr(history, 'final_result') else history),
                    "steps_taken": len(history.history) if hasattr(history, 'history') else 1,
                    "engine": "browser_use.Agent"
                }
        except Exception as e:
            logger.info(f"browser-use advanced LLM runner fallback to native CDP controller: {e}")

        # Native CDP Task Controller fallback
        await self._ensure_browser(headless=headless)
        
        # Simple intelligent search and extract workflow
        search_url = f"https://html.duckduckgo.com/html/?q={task.replace(' ', '+')}"
        nav_res = await self.navigate(search_url, headless=headless)
        
        # Extract results text
        text_content = await self.page.evaluate("() => document.body.innerText.substring(0, 3000)")
        
        return {
            "success": True,
            "task": task,
            "engine": "native_cdp_playwright",
            "page_title": nav_res.get("title"),
            "extracted_preview": text_content[:1000],
            "message": f"Autonomous browser navigated to search results for '{task}' and extracted DOM content."
        }

    async def close(self):
        """Close browser instance and clean up resources."""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        self._is_initialized = False


# Global singleton instance
_browser_agent: Optional[BrowserAgent] = None

def get_browser_agent() -> BrowserAgent:
    global _browser_agent
    if _browser_agent is None:
        _browser_agent = BrowserAgent()
    return _browser_agent
