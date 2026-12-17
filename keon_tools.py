"""
================================================================================
KEON_TOOLS.PY - Tool Executor for Keon AI
================================================================================
Extracted from namu_ai.py for modularity.

Contains:
  - ToolExecutor class with 65+ tool handler methods
  - SIAI (Self-Improvement AI) sandboxed read/write system
  - Path configuration for AI data and reports
  - NVIDIA GLM4.7 client initialization
  - Optional import guards (aiohttp, windows_tools, openai)
================================================================================
"""

import os
import sys
import json
import re
import asyncio
import traceback
from datetime import datetime
from typing import Dict, List, Optional, Any
from urllib.parse import urlparse, urljoin

from config import config
from utils import (
    safe_print, log_info, log_warn, log_error, log_success, log_debug,
    sanitize_filename, format_size, detect_platform
)
from keon_html import build_html_from_data

# =============================================================================
# Optional Imports (graceful degradation)
# =============================================================================


# ---------------------------------------------------------------------------
# OpenCode Credentials Loader (Auto-reads ~/.local/share/opencode/auth.json)
# ---------------------------------------------------------------------------
_opencode_auth_path = os.path.expanduser("~/.local/share/opencode/auth.json")
if os.path.exists(_opencode_auth_path):
    try:
        with open(_opencode_auth_path, "r", encoding="utf-8") as _f:
            _auth_data = json.load(_f)
            if "nvidia" in _auth_data and "key" in _auth_data["nvidia"]:
                os.environ.setdefault("NVIDIA_API_KEY", _auth_data["nvidia"]["key"])
                os.environ.setdefault("NVIDIA_API_kEY", _auth_data["nvidia"]["key"])
    except Exception as _e:
        log_debug(f"OpenCode auth load warning: {_e}")

try:
    import aiohttp
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # Manual .env loader fallback
    _env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if os.path.exists(_env_path):
        with open(_env_path, 'r') as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith('#') and '=' in _line:
                    _k, _v = _line.split('=', 1)
                    os.environ.setdefault(_k.strip(), _v.strip())

try:
    import windows_tools
    HAS_WINDOWS_TOOLS = True
except ImportError:
    HAS_WINDOWS_TOOLS = False

try:
    from openai import OpenAI as _OpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

# ---------------------------------------------------------------------------
# NVIDIA GLM4.7 Client (OpenAI-compatible)
# ---------------------------------------------------------------------------
_USE_COLOR = sys.stdout.isatty() and os.getenv("NO_COLOR") is None
_REASONING_COLOR = "\033[90m" if _USE_COLOR else ""
_RESET_COLOR = "\033[0m" if _USE_COLOR else ""

_nvidia_client = None
if HAS_OPENAI:
    _nvidia_api_key = os.environ.get("NVIDIA_API_KEY", "") or os.environ.get("NVIDIA_API_kEY", "")
    if _nvidia_api_key:
        _nvidia_client = _OpenAI(
            base_url="https://integrate.api.nvidia.com/v1",
            api_key=_nvidia_api_key,
        )

# NVIDIA model constant — used for routing
NVIDIA_GLM_MODEL_ID = "nvidia/glm4.7"

# =============================================================================
# Paths
# =============================================================================

AI_DATA_DIR = os.path.join(config.paths.base_dir, "ai_data")
AI_REPORTS_DIR = os.path.join(config.paths.base_dir, "ai_reports")
os.makedirs(AI_DATA_DIR, exist_ok=True)
os.makedirs(AI_REPORTS_DIR, exist_ok=True)

# =============================================================================
# SIAI — Self-Improvement AI System (Sandboxed)
# =============================================================================

_SCRAPER_ROOT = os.path.dirname(os.path.abspath(__file__))

SIAI_ALLOWED_FILES: Dict[str, str] = {
    "keon_ai.py":        os.path.join(_SCRAPER_ROOT, "keon_ai.py"),
    "gods_eye_view.py":  os.path.join(_SCRAPER_ROOT, "gods_eye_view.py"),
    "keon_report.html":  os.path.join(_SCRAPER_ROOT, "templates", "keon_report.html"),
    "keon_ui.html":      os.path.join(_SCRAPER_ROOT, "templates", "keon_ui.html"),
    "namu_ai.py":        os.path.join(_SCRAPER_ROOT, "namu_ai.py"),
    "namu_tools.py":     os.path.join(_SCRAPER_ROOT, "namu_tools.py"),
    "namu_prompts.py":   os.path.join(_SCRAPER_ROOT, "namu_prompts.py"),
    "namu_html.py":      os.path.join(_SCRAPER_ROOT, "namu_html.py"),
    "namu_report.html":  os.path.join(_SCRAPER_ROOT, "templates", "namu_report.html"),
    "namu_ui.html":      os.path.join(_SCRAPER_ROOT, "templates", "namu_ui.html"),
    "SIAI.md":           os.path.join(_SCRAPER_ROOT, "SIAI.md"),
}

SIAI_LOG_FILE  = SIAI_ALLOWED_FILES["SIAI.md"]
SIAI_BACKUP_DIR = os.path.join(_SCRAPER_ROOT, "siai_backups")
SIAI_MAX_FILE_SIZE = 512_000          # 500 KB per write
SIAI_MAX_PATCH_SIZE = 8_000           # 8 KB per patch find/replace block
SIAI_PY_ONLY_PATCH = True             # .py files: patch-only, no full rewrite
os.makedirs(SIAI_BACKUP_DIR, exist_ok=True)


# =============================================================================
# Tool Executor
# =============================================================================

class ToolExecutor:
    """Executes tools by name with given arguments."""

    def __init__(self):
        self._scraper = None
        self._osint_engine = None
        self._exif = None
        self._last_result = None

    async def _get_scraper(self):
        if self._scraper is None:
            try:
                from scraper import Scraper
                self._scraper = Scraper()
                await self._scraper.__aenter__()
            except Exception as e:
                log_debug(f"Scraper init error: {e}")
                self._scraper = None
        return self._scraper

    async def _get_osint(self):
        if self._osint_engine is None:
            try:
                from osint import OSINTEngine
                self._osint_engine = OSINTEngine()
            except Exception as e:
                log_debug(f"OSINT init error: {e}")
                self._osint_engine = None
        return self._osint_engine

    async def cleanup(self):
        if self._scraper:
            try:
                await self._scraper.__aexit__(None, None, None)
            except Exception:
                pass
            self._scraper = None
        if self._osint_engine:
            try:
                await self._osint_engine.close()
            except Exception:
                pass
            self._osint_engine = None

    # Smart Tool Aliases Mapping (Handles common LLM naming variations & synonyms)
    TOOL_ALIASES = {
        # Dark Web & Robin
        'darkweb_osint': 'darkweb_recon',
        'dark_web_osint': 'darkweb_recon',
        'darkweb': 'darkweb_recon',
        'dark_web': 'darkweb_recon',
        'dark_web_search': 'darkweb_search',
        'onion_search': 'darkweb_search',
        'onion_recon': 'darkweb_recon',
        'tor_search': 'darkweb_search',
        'tor_recon': 'darkweb_recon',
        'ahmia_search': 'darkweb_search',
        'deepweb_search': 'darkweb_search',
        'darknet_search': 'darkweb_search',
        'darknet': 'darkweb_recon',
        'robin_darkweb': 'darkweb_recon',
        'robin_search': 'darkweb_search',

        # MemPalace Memory
        'mempalace_store': 'mempalace_remember',
        'save_memory': 'mempalace_remember',
        'remember': 'mempalace_remember',
        'store_memory': 'mempalace_remember',
        'mempalace_search': 'mempalace_recall',
        'recall_memory': 'mempalace_recall',
        'search_memory': 'mempalace_recall',
        'get_memory': 'mempalace_recall',
        'memory_recall': 'mempalace_recall',
        'memory_store': 'mempalace_remember',

        # Browser Automation
        'browser': 'browser_task',
        'browser_use': 'browser_task',
        'chromium': 'browser_task',
        'web_browser': 'browser_task',
        'browse': 'browser_task',
        'navigate_browser': 'browser_navigate',
        'browser_click': 'browser_task',

        # Geospatial & God's Eye
        'gods_eye': 'gods_eye_tactical_dossier',
        'godseye': 'gods_eye_tactical_dossier',
        'godseye_view': 'gods_eye_tactical_dossier',
        'gods_eye_view': 'gods_eye_tactical_dossier',
        'osm_geocode': 'gods_eye_geocode',
        'osm_pois': 'gods_eye_osm_pois',
        'overpass_pois': 'gods_eye_osm_pois',
        'satellite_tracker': 'gods_eye_track_satellite',
        'flight_tracker': 'gods_eye_track_flight',

        # Search & Scraping
        'google_search': 'serper_search',
        'web_search': 'serper_search',
        'search': 'serper_search',
        'internet_search': 'serper_search',
        'searxng': 'searxng_search',
        'scrape': 'stealth_scrape',
        'scraper': 'stealth_scrape',
        'web_scraper': 'stealth_scrape',
        'fetch_url': 'stealth_scrape',
        'read_url': 'stealth_scrape',
        
        # OSINT
        'spiderfoot': 'spiderfoot_scan',
        'spiderfoot_recon': 'spiderfoot_scan',
        'phoneinfoga': 'phoneinfoga_scan',
        'phone_infoga': 'phoneinfoga_scan',
        'phone_scan': 'phoneinfoga_scan',
        'phone_osint': 'osint_phone',
        'full_recon': 'osint_full_recon',
        'osint': 'osint_full_recon',

        # Desktop Apps, YouTube, Brave & Terminal
        'open_youtube': 'youtube_play',
        'youtube': 'youtube_play',
        'play_youtube': 'youtube_play',
        'yt': 'youtube_play',
        'play_video': 'youtube_play',
        'play_song': 'youtube_play',
        'open_yt': 'youtube_play',
        'open_brave': 'open_brave',
        'brave': 'open_brave',
        'open_in_browser': 'open_url',
        'open_chrome': 'open_url',
        'open_settings': 'open_settings',
        'settings': 'open_settings',
        'windows_settings': 'open_settings',
        'run_cmd': 'run_terminal_command',
        'run_command': 'run_terminal_command',
        'terminal_command': 'run_terminal_command',
        'terminal': 'run_terminal_command',
        'exec_cmd': 'run_terminal_command',
        'shell': 'run_terminal_command',
        'write_and_open_note': 'write_and_open_note',
        'write_note': 'write_and_open_note',
        'notepad_write': 'write_and_open_note',
        'create_note': 'write_and_open_note',
        'cmd': 'run_terminal_command',
    }

    async def execute(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a tool and return results with alias resolution and argument normalization."""
        cleaned_name = tool_name.lower().strip()
        resolved_name = self.TOOL_ALIASES.get(cleaned_name, cleaned_name)

        handler = getattr(self, f'_tool_{resolved_name}', None)
        if not handler:
            # Try fuzzy search over available _tool_* methods
            available = [m[6:] for m in dir(self) if m.startswith('_tool_')]
            for avail in available:
                if cleaned_name in avail or avail in cleaned_name:
                    handler = getattr(self, f'_tool_{avail}', None)
                    resolved_name = avail
                    break

        if not handler:
            return {"success": False, "error": f"Unknown tool: {tool_name}"}

        # Normalize common argument aliases
        normalized_args = dict(args or {})
        if "query" in normalized_args and "target" not in normalized_args:
            normalized_args["target"] = normalized_args["query"]
        if "target" in normalized_args and "query" not in normalized_args:
            normalized_args["query"] = normalized_args["target"]
        if "num_pages" in normalized_args and "max_results" not in normalized_args:
            normalized_args["max_results"] = normalized_args["num_pages"]
        if "limit" in normalized_args and "max_results" not in normalized_args:
            normalized_args["max_results"] = normalized_args["limit"]

        try:
            result = await handler(normalized_args)
            self._last_result = result
            return result
        except Exception as e:
            log_debug(f"Tool {resolved_name} error: {traceback.format_exc()}")
            return {"success": False, "error": str(e)}

    # ---- Scraping Tools ----

    async def _tool_web_scrape(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}

        # Try scrapling first
        try:
            from scraper import Fetcher, HAS_SCRAPLING_FETCHERS
            if HAS_SCRAPLING_FETCHERS:
                page = Fetcher.get(url, stealthy_headers=True)
                title = page.css('title::text').get() or ''
                body_text = page.css('body').css('::text').getall() if page.css('body') else []
                text = ' '.join(t.strip() for t in body_text if t.strip())
                links = page.css('a::attr(href)').getall()
                abs_links = list(dict.fromkeys(
                    urljoin(url, l) for l in links
                    if l and not l.startswith(('#', 'javascript:', 'mailto:'))
                ))
                images = [urljoin(url, i) for i in page.css('img::attr(src)').getall() if i]
                return {
                    "success": True, "url": url, "title": title,
                    "word_count": len(text.split()), "text_preview": text[:1000],
                    "links_count": len(abs_links), "links": abs_links[:30],
                    "images_count": len(images), "images": images[:20],
                    "message": f"Scraped '{title[:50]}' — {len(text.split())} words, {len(abs_links)} links, {len(images)} images",
                }
        except Exception as scrapling_err:
            safe_print(f"  [WARN] Scrapling failed: {scrapling_err}, falling back to aiohttp...")

        # Fallback: use aiohttp with SSL disabled
        try:
            import aiohttp, ssl as ssl_mod
            from html.parser import HTMLParser

            class SimpleHTMLParser(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.title = ''
                    self.text_parts = []
                    self.links = []
                    self.images = []
                    self._in_title = False
                    self._skip_tags = {'script', 'style', 'noscript'}
                    self._skip_depth = 0

                def handle_starttag(self, tag, attrs):
                    attrs_dict = dict(attrs)
                    if tag == 'title': self._in_title = True
                    if tag in self._skip_tags: self._skip_depth += 1
                    if tag == 'a' and 'href' in attrs_dict: self.links.append(attrs_dict['href'])
                    if tag == 'img' and 'src' in attrs_dict: self.images.append(attrs_dict['src'])

                def handle_endtag(self, tag):
                    if tag == 'title': self._in_title = False
                    if tag in self._skip_tags: self._skip_depth = max(0, self._skip_depth - 1)

                def handle_data(self, data):
                    if self._in_title: self.title += data
                    elif self._skip_depth == 0:
                        stripped = data.strip()
                        if stripped: self.text_parts.append(stripped)

            ssl_ctx = ssl_mod.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl_mod.CERT_NONE

            connector = aiohttp.TCPConnector(ssl=ssl_ctx)
            async with aiohttp.ClientSession(connector=connector) as session:
                headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
                async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                    html = await resp.text()

            parser = SimpleHTMLParser()
            parser.feed(html)
            text = ' '.join(parser.text_parts)
            abs_links = list(dict.fromkeys(
                urljoin(url, l) for l in parser.links
                if l and not l.startswith(('#', 'javascript:', 'mailto:'))
            ))
            images = [urljoin(url, i) for i in parser.images if i]

            t = parser.title.strip()
            return {
                "success": True, "url": url, "title": t,
                "word_count": len(text.split()), "text_preview": text[:1500],
                "links_count": len(abs_links), "links": abs_links[:30],
                "images_count": len(images), "images": images[:20],
                "note": "Fetched via aiohttp (SSL bypass)",
                "message": f"Scraped '{t[:50]}' — {len(text.split())} words, {len(abs_links)} links",
            }
        except Exception as e:
            return {"success": False, "error": f"All fetch methods failed: {e}"}

    async def _tool_stealth_scrape(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import StealthyFetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = StealthyFetcher.fetch(url, headless=True, network_idle=True, solve_cloudflare=True)
            title = page.css('title::text').get() or ''
            body_text = page.css('body').css('::text').getall() if page.css('body') else []
            text = ' '.join(t.strip() for t in body_text if t.strip())
            links = [urljoin(url, l) for l in page.css('a::attr(href)').getall() if l]

            return {
                "success": True, "url": url, "title": title,
                "word_count": len(text.split()),
                "text_preview": text[:1000],
                "links_count": len(links),
                "links": links[:30],
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_dynamic_scrape(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import DynamicFetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = DynamicFetcher.fetch(url, headless=True, network_idle=True)
            title = page.css('title::text').get() or ''
            body_text = page.css('body').css('::text').getall() if page.css('body') else []
            text = ' '.join(t.strip() for t in body_text if t.strip())

            return {
                "success": True, "url": url, "title": title,
                "word_count": len(text.split()),
                "text_preview": text[:1000],
                "links_count": len(page.css('a::attr(href)').getall()),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_extract_links(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import Fetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = Fetcher.get(url, stealthy_headers=True)
            links = page.css('a')
            result_links = []
            for a in links:
                href = a.attrib.get('href', '')
                if href and not href.startswith(('#', 'javascript:')):
                    text = a.css('::text').get() or ''
                    result_links.append({
                        "url": urljoin(url, href),
                        "text": text.strip()[:80]
                    })

            # Deduplicate
            seen = set()
            unique = []
            for l in result_links:
                if l['url'] not in seen:
                    seen.add(l['url'])
                    unique.append(l)

            return {"success": True, "url": url, "total": len(unique), "links": unique[:50]}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_extract_images(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import Fetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = Fetcher.get(url, stealthy_headers=True)
            images = []
            for img in page.css('img'):
                src = img.attrib.get('src', '')
                if src:
                    images.append({
                        "url": urljoin(url, src),
                        "alt": img.attrib.get('alt', '')[:80],
                    })

            return {"success": True, "url": url, "total": len(images), "images": images[:50]}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_page_to_text(self, args: Dict) -> Dict:
        url = args.get('url', '')
        fmt = args.get('format', 'txt')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import Fetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = Fetcher.get(url, stealthy_headers=True)
            body = page.css('body')
            if not body:
                return {"success": False, "error": "No body content"}

            all_text = body.css('::text').getall()
            clean_text = '\n'.join(t.strip() for t in all_text if t.strip())

            if fmt == 'md':
                title = page.css('title::text').get() or 'Untitled'
                content = f"# {title}\n\n**Source:** {url}\n\n---\n\n"
                for p in page.css('p'):
                    p_text = ' '.join(t.strip() for t in p.css('::text').getall() if t.strip())
                    if p_text:
                        content += f"{p_text}\n\n"
            else:
                content = clean_text

            return {
                "success": True, "url": url, "format": fmt,
                "char_count": len(content),
                "content": content[:3000],
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_css_extract(self, args: Dict) -> Dict:
        url = args.get('url', '')
        selector = args.get('selector', '')
        if not url or not selector:
            return {"success": False, "error": "URL and selector required"}
        try:
            from scraper import Fetcher, HAS_SCRAPLING_FETCHERS
            if not HAS_SCRAPLING_FETCHERS:
                return {"success": False, "error": "Scrapling not installed"}

            page = Fetcher.get(url, stealthy_headers=True)
            results = page.css(selector).getall()
            return {
                "success": True, "url": url, "selector": selector,
                "count": len(results),
                "results": [str(r)[:200] for r in results[:30]]
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_spider_crawl(self, args: Dict) -> Dict:
        url = args.get('url', '')
        selector = args.get('selector', '*')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from scraper import Spider, Request, Response, HAS_SCRAPLING_SPIDERS
            if not HAS_SCRAPLING_SPIDERS:
                return {"success": False, "error": "Scrapling spiders not installed"}

            max_pages = min(int(args.get('max_pages', 5)), 10)
            _sel = selector
            _crawl_dir = os.path.join(AI_DATA_DIR, f"crawl_{datetime.now().strftime('%Y%m%d_%H%M%S')}")

            class AgentSpider(Spider):
                name = "keon_spider"
                start_urls = [url]
                concurrent_requests = 3

                async def parse(self, response: Response):
                    for el in response.css(_sel):
                        text = el.css('::text').getall()
                        item = {'text': ' '.join(t.strip() for t in text if t.strip())}
                        links = el.css('a::attr(href)').getall()
                        if links:
                            item['links'] = links
                        if item.get('text'):
                            yield item

            result = AgentSpider(crawldir=_crawl_dir).start()
            items = list(result.items)[:50] if result and hasattr(result, 'items') else []
            return {"success": True, "url": url, "items_found": len(items), "items": items[:20]}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_batch_scrape(self, args: Dict) -> Dict:
        urls = args.get('urls', [])
        if not urls:
            return {"success": False, "error": "URLs list required"}

        results = []
        for url in urls[:10]:  # Max 10
            r = await self._tool_web_scrape({"url": url})
            results.append({"url": url, "success": r.get("success", False),
                          "title": r.get("title", ""), "word_count": r.get("word_count", 0)})
        return {"success": True, "total": len(results), "results": results}

    # ---- Download Tools ----

    async def _tool_download_video(self, args: Dict) -> Dict:
        return {"success": False, "error": "Video download feature has been removed/disabled."}

    async def _tool_download_audio(self, args: Dict) -> Dict:
        url = args.get('url', '')
        fmt = args.get('format', 'mp3')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            scraper = await self._get_scraper()
            if not scraper:
                return {"success": False, "error": "Scraper not available"}
            result = await scraper.download_audio(url, format=fmt)
            fsize = format_size(result.filesize) if result.filesize else "N/A"
            return {
                "success": result.success,
                "title": result.title, "filepath": result.filepath,
                "filesize": fsize,
                "error": result.error,
                "message": f"Downloaded audio '{result.title[:50]}' ({fsize}) → {result.filepath}" if result.success else result.error,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_download_image(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            scraper = await self._get_scraper()
            if not scraper:
                return {"success": False, "error": "Scraper not available"}
            result = await scraper.download_image(url)
            if result.get('success') and not result.get('message'):
                result['message'] = f"Image saved: {result.get('filepath', '?')} ({result.get('size', '?')})"
            return result
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_download_playlist(self, args: Dict) -> Dict:
        url = args.get('url', '')
        audio_only = args.get('audio_only', False)
        if not url:
            return {"success": False, "error": "URL required"}
        if not audio_only:
            return {"success": False, "error": "Video download feature has been removed/disabled. Only audio playlist downloads are supported."}
        try:
            scraper = await self._get_scraper()
            if not scraper:
                return {"success": False, "error": "Scraper not available"}
            result = await scraper.download_playlist(url, audio_only=audio_only)
            return result
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- OSINT Tools ----

    async def _tool_osint_domain(self, args: Dict) -> Dict:
        domain = args.get('domain', '')
        if not domain:
            return {"success": False, "error": "Domain required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.domain_recon(domain)
        d = result.data
        parts = [f"Domain: {domain}"]
        if d.get('dns_a'): parts.append(f"IPs: {', '.join(d['dns_a'][:3])}")
        if d.get('server'): parts.append(f"Server: {d['server']}")
        if d.get('subdomain_count'): parts.append(f"Subdomains: {d['subdomain_count']}")
        if d.get('technologies'): parts.append(f"Tech: {', '.join(d['technologies'][:5])}")
        return {"success": result.success, "error": result.error, "data": d, "message": ' | '.join(parts), "summary": result.summary()[:2000]}

    async def _tool_osint_ip(self, args: Dict) -> Dict:
        ip = args.get('ip', '')
        if not ip:
            return {"success": False, "error": "IP required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.ip_osint(ip)
        d = result.data
        parts = [f"IP: {ip}"]
        geo = d.get('geolocation', {})
        if geo: parts.append(f"{geo.get('city', '?')}, {geo.get('country', '?')} | ISP: {geo.get('isp', '?')}")
        if d.get('reverse_dns'): parts.append(f"rDNS: {d['reverse_dns']}")
        return {"success": result.success, "error": result.error, "data": d, "message": ' | '.join(parts), "summary": result.summary()[:2000]}

    async def _tool_osint_email(self, args: Dict) -> Dict:
        email = args.get('email', '')
        if not email:
            return {"success": False, "error": "Email required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.email_osint(email)
        d = result.data
        parts = [f"Email: {email}", f"Provider: {d.get('email_provider', '?')}"]
        profiles = d.get('verified_profiles', {})
        if profiles:
            parts.append(f"Found on {len(profiles)} platforms: {', '.join(list(profiles.keys())[:8])}")
        else:
            parts.append(f"Checked {d.get('platforms_checked', 0)} platforms, none found")
        if d.get('has_gravatar'): parts.append("Has Gravatar")
        rep = d.get('email_reputation', {})
        if rep: parts.append(f"Reputation: {rep.get('reputation', '?')}")
        gh = d.get('github_profile', {})
        if gh: parts.append(f"GitHub: {gh.get('username', '?')} ({gh.get('public_repos', 0)} repos, {gh.get('followers', 0)} followers)")
        return {"success": result.success, "error": result.error, "data": d, "message": ' | '.join(parts), "summary": result.summary()[:2000]}

    async def _tool_osint_username(self, args: Dict) -> Dict:
        username = args.get('username', '')
        if not username:
            return {"success": False, "error": "Username required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.username_osint(username, check_live=True)
        d = result.data
        found = d.get('found_profiles', {})
        checked = d.get('checked_count', 0)
        parts = [f"Username: {username}"]
        if found:
            parts.append(f"Found on {len(found)}/{checked} platforms: {', '.join(list(found.keys())[:10])}")
        else:
            parts.append(f"Not found on any of {checked} platforms checked")
        # Include diagnostics if available
        diag = d.get('check_diagnostics', {})
        if diag:
            timeouts = diag.get('timeouts', 0)
            blocked = diag.get('blocked', 0)
            if timeouts: parts.append(f"{timeouts} timed out")
            if blocked: parts.append(f"{blocked} blocked/rate-limited")
        return {"success": result.success, "error": result.error, "data": d, "message": ' | '.join(parts), "summary": result.summary()[:2000]}

    async def _tool_osint_phone(self, args: Dict) -> Dict:
        phone = args.get('phone') or args.get('target') or args.get('query') or ''
        if not phone:
            return {"success": False, "error": "Phone required"}
        live_search = bool(args.get('live_search', True))
        disable = args.get('disable')
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.phone_osint(phone, run_live_search=live_search, disabled_scanners=disable)
        d = result.data
        parts = [f"Phone: {d.get('e164') or phone}"]
        if d.get('country'): parts.append(f"Country: {d['country']}")
        if d.get('country_code'): parts.append(f"Code: {d['country_code']}")
        if d.get('carrier'): parts.append(f"Carrier: {d['carrier']}")
        if d.get('line_type'): parts.append(f"Type: {d['line_type']}")
        risk = d.get('risk_assessment') or {}
        if risk: parts.append(f"Risk: {risk.get('risk_score', 0)}/100 ({risk.get('risk_level', 'LOW')})")
        return {"success": result.success, "error": result.error, "data": d, "message": ' | '.join(parts), "summary": result.summary()[:2500]}

    async def _tool_phoneinfoga_scan(self, args: Dict) -> Dict:
        """Run modernized PhoneInfoga v3 scan (single number or batch list)."""
        phones = args.get('phones')
        disable = args.get('disable')
        live_search = bool(args.get('live_search', True))
        if isinstance(phones, list) and phones:
            from phoneinfoga_engine import get_phoneinfoga_engine, ScannerOptions
            engine = get_phoneinfoga_engine()
            res = await engine.scan_batch(
                phones,
                options=ScannerOptions(run_live_search=live_search),
                disabled_scanners=disable,
            )
            return {"success": True, "batch": res, "message": f"PhoneInfoga v3 batch: {res['succeeded']}/{res['total']} succeeded"}

        phone = args.get('phone') or args.get('number') or args.get('target') or args.get('query') or ''
        if not phone:
            return {"success": False, "error": "Phone number required (e.g. +14158586273)"}
        return await self._tool_osint_phone({"phone": phone, "live_search": live_search, "disable": disable})

    async def _tool_numverify_lookup(self, args: Dict) -> Dict:
        """Direct NumVerify API lookup for phone validation, carrier, location, line type."""
        phone = args.get('phone', '')
        if not phone:
            return {"success": False, "error": "Phone number required. Use international format e.g. +14158586273"}

        import re
        clean = re.sub(r'[^\d+]', '', phone)
        if len(clean) < 7:
            return {"success": False, "error": "Phone number too short. Use international format e.g. +14158586273"}

        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}

        nv = await engine._api_numverify(clean)
        if not nv:
            api_key = os.environ.get('NUMVERIFY_API_KEY', '')
            if not api_key:
                return {"success": False, "error": "NumVerify API key not configured. Set NUMVERIFY_API_KEY in .env"}
            return {"success": False, "error": "NumVerify API returned no data. Check API key or quota."}

        # Build rich response
        valid = nv.get('valid', False)
        parts = [f"Phone: {phone}"]
        parts.append(f"Valid: {'Yes' if valid else 'No'}")
        if nv.get('carrier'): parts.append(f"Carrier: {nv['carrier']}")
        if nv.get('line_type'): parts.append(f"Type: {nv['line_type']}")
        if nv.get('country_name'): parts.append(f"Country: {nv['country_name']}")
        if nv.get('location'): parts.append(f"Location: {nv['location']}")

        return {
            "success": True,
            "phone": phone,
            "valid": valid,
            "international_format": nv.get('international_format', ''),
            "local_format": nv.get('local_format', ''),
            "country": nv.get('country_name', ''),
            "country_code": nv.get('country_code', ''),
            "country_prefix": nv.get('country_prefix', ''),
            "location": nv.get('location', ''),
            "carrier": nv.get('carrier', ''),
            "line_type": nv.get('line_type', ''),
            "message": ' | '.join(parts),
        }

    async def _tool_osint_full_recon(self, args: Dict) -> Dict:
        target = args.get('target', '')
        if not target:
            return {"success": False, "error": "Target required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        results = await engine.full_recon(target)
        combined = {}
        summaries = []
        for name, result in results.items():
            combined[name] = result.data  # Pass ACTUAL data, not just keys
            if result.success:
                summaries.append(f"{name}: {len(result.data)} fields")
            else:
                summaries.append(f"{name}: FAILED - {result.error}")
        msg = f"Full recon on '{target}' — {len(results)} modules: {', '.join(summaries)}"
        return {"success": True, "modules_run": len(results), "data": combined, "message": msg}

    async def _tool_google_dorks(self, args: Dict) -> Dict:
        domain = args.get('domain', '')
        if not domain:
            return {"success": False, "error": "Domain required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = engine.google_dorks(domain)
        return {"success": result.success, "data": result.data}

    async def _tool_darkweb_search(self, args: Dict) -> Dict:
        """Robin Engine: Multi-engine dark web search."""
        try:
            from robin_darkweb_engine import get_robin_engine
            engine = get_robin_engine()
            query = args.get("query", "")
            max_results = int(args.get("max_results", 10))
            results = await engine.search_ahmia(query, max_results=max_results)
            return {"success": True, "count": len(results), "results": results}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_darkweb_recon(self, args: Dict) -> Dict:
        """Robin Engine: Full automated Dark Web OSINT sweep on domain/breach target."""
        try:
            from robin_darkweb_engine import get_robin_engine
            engine = get_robin_engine()
            target = args.get("target", "")
            max_results = int(args.get("max_results", 15))
            dossier = await engine.execute_darkweb_recon(target, max_results=max_results)
            return {"success": True, "dossier": dossier}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_ai_dork_search(self, args: Dict) -> Dict:
        target = args.get('target', '')
        dork_type = args.get('type', 'all')
        if not target:
            return {"success": False, "error": "Target required"}
        engine = await self._get_osint()
        if not engine:
            return {"success": False, "error": "OSINT engine not available"}
        result = await engine.ai_dork_search(target, dork_type=dork_type)
        return {"success": result.success, "data": result.data, "summary": result.summary()[:2000]}

    # ---- SpiderFoot Tools ----

    async def _tool_spiderfoot_scan(self, args: Dict) -> Dict:
        target = args.get('target', '')
        scan_type = args.get('scan_type', 'PASSIVE')
        if not target:
            return {"success": False, "error": "Target required"}
        try:
            from spiderfoot_tool import spiderfoot_scan
            return await spiderfoot_scan(target, scan_type=scan_type)
        except ImportError:
            return {"success": False, "error": "SpiderFoot tool not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_spiderfoot_results(self, args: Dict) -> Dict:
        scan_id = args.get('scan_id', '')
        if not scan_id:
            return {"success": False, "error": "scan_id required"}
        try:
            from spiderfoot_tool import spiderfoot_results
            return await spiderfoot_results(scan_id)
        except ImportError:
            return {"success": False, "error": "SpiderFoot tool not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_spiderfoot_status(self, args: Dict) -> Dict:
        try:
            from spiderfoot_tool import spiderfoot_status
            return await spiderfoot_status()
        except ImportError:
            return {"success": False, "error": "SpiderFoot tool not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_spiderfoot_modules(self, args: Dict) -> Dict:
        try:
            from spiderfoot_tool import spiderfoot_modules
            return await spiderfoot_modules()
        except ImportError:
            return {"success": False, "error": "SpiderFoot tool not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_web_search(self, args: Dict) -> Dict:
        query = args.get('query', '')
        if not query:
            return {"success": False, "error": "Query required"}

        # Custom search year override
        target_year = os.environ.get('NAMU_SEARCH_YEAR', '')
        if target_year:
            ty_str = str(target_year).strip()
            if ty_str and ty_str not in query:
                query = f"{query} {ty_str}"

        # Include current date context in the query info for better results
        search_date = datetime.now().strftime('%Y-%m-%d %H:%M')

        # --- Method 1: Direct Serper API (primary, most reliable) ---
        serper_key = os.environ.get('SERPER_API_KEY', '')
        if serper_key and serper_key != 'your-serper-key-here':
            try:
                import aiohttp, ssl as ssl_mod
                ssl_ctx = ssl_mod.create_default_context()
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl_mod.CERT_NONE
                connector = aiohttp.TCPConnector(ssl=ssl_ctx)
                async with aiohttp.ClientSession(connector=connector) as session:
                    async with session.post(
                        'https://google.serper.dev/search',
                        json={'q': query, 'num': 10},
                        headers={'X-API-KEY': serper_key, 'Content-Type': 'application/json'},
                        timeout=aiohttp.ClientTimeout(total=20)
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            results = []
                            for item in data.get('organic', [])[:10]:
                                results.append({
                                    'title': item.get('title', ''),
                                    'link': item.get('link', ''),
                                    'snippet': item.get('snippet', ''),
                                    'date': item.get('date', ''),
                                    'position': item.get('position', 0),
                                })
                            answer_box = data.get('answerBox', {})
                            knowledge = data.get('knowledgeGraph', {})
                            news_results = []
                            for item in data.get('news', [])[:5]:
                                news_results.append({
                                    'title': item.get('title', ''),
                                    'link': item.get('link', ''),
                                    'snippet': item.get('snippet', ''),
                                    'date': item.get('date', ''),
                                    'source': item.get('source', ''),
                                })

                            return {
                                "success": True,
                                "search_engine": "Serper (Google)",
                                "query": query,
                                "searched_at": search_date,
                                "answer_box": {
                                    "title": answer_box.get('title', ''),
                                    "answer": answer_box.get('answer', answer_box.get('snippet', '')),
                                } if answer_box else None,
                                "knowledge_graph": {
                                    "title": knowledge.get('title', ''),
                                    "type": knowledge.get('type', ''),
                                    "description": knowledge.get('description', ''),
                                } if knowledge else None,
                                "results": results,
                                "news": news_results if news_results else None,
                                "total_results": len(results),
                            }
                        else:
                            safe_print(f"  [WARN] Serper HTTP {resp.status}: {await resp.text()}")
            except Exception as e:
                safe_print(f"  [WARN] Serper search failed: {e}")

        # --- Method 2: SearXNG fallback (self-hosted) ---
        searxng_url = os.environ.get('SEARXNG_URL', '')
        if searxng_url:
            try:
                import aiohttp, ssl as ssl_mod
                ssl_ctx = ssl_mod.create_default_context()
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl_mod.CERT_NONE
                connector = aiohttp.TCPConnector(ssl=ssl_ctx)
                async with aiohttp.ClientSession(connector=connector) as session:
                    params = {'q': query, 'format': 'json', 'engines': 'google,duckduckgo,bing'}
                    async with session.get(
                        f'{searxng_url.rstrip("/")}/search',
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=15)
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            results = []
                            for item in data.get('results', [])[:10]:
                                results.append({
                                    'title': item.get('title', ''),
                                    'link': item.get('url', ''),
                                    'snippet': item.get('content', ''),
                                })
                            if results:
                                return {
                                    "success": True,
                                    "search_engine": "SearXNG",
                                    "query": query,
                                    "searched_at": search_date,
                                    "results": results,
                                    "total_results": len(results),
                                }
            except Exception as e:
                safe_print(f"  [WARN] SearXNG search failed: {e}")

        return {"success": False, "error": "No search results. Check SERPER_API_KEY in .env or set up SearXNG."}

    async def _tool_encode_decode(self, args: Dict) -> Dict:
        text = args.get('text', '')
        if not text:
            return {"success": False, "error": "Text required"}
        from osint import OSINTEngine
        results = OSINTEngine.encode_decode(text)
        return {"success": True, "results": results}

    # ---- EXIF Tools ----

    async def _tool_exif_extract(self, args: Dict) -> Dict:
        path = args.get('path', '')
        if not path or not os.path.exists(path):
            return {"success": False, "error": "Valid file path required"}
        try:
            from exif_tool import EXIFExtractor
            exif = EXIFExtractor()
            result = exif.extract(path)
            field_count = len(result) if isinstance(result, dict) else 0
            return {"success": True, "data": result, "message": f"Extracted {field_count} EXIF fields from {os.path.basename(path)}"}
        except ImportError:
            return {"success": False, "error": "EXIF tool not installed (pip install Pillow)"}

    async def _tool_exif_from_url(self, args: Dict) -> Dict:
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from exif_tool import EXIFExtractor
            exif = EXIFExtractor()
            result = await exif.extract_from_url(url, os.path.join(AI_DATA_DIR, "exif_downloads"))
            field_count = len(result) if isinstance(result, dict) else 0
            return {"success": True, "data": result, "message": f"Extracted {field_count} EXIF fields from URL"}
        except ImportError:
            return {"success": False, "error": "EXIF tool not installed"}

    # ---- File Reading Tool (User Files) ----

    async def _tool_read_user_file(self, args: Dict) -> Dict:
        """Read any file from the user's filesystem. Supports JSON, TXT, CSV, MD, LOG, and other text files."""
        path = args.get('path', args.get('file', ''))
        if not path:
            return {"success": False, "error": "File path required. Args: {\"path\": \"C:/path/to/file.json\"}"}

        # Normalize path
        path = os.path.normpath(os.path.abspath(path))

        if not os.path.exists(path):
            return {"success": False, "error": f"File not found: {path}"}

        if not os.path.isfile(path):
            return {"success": False, "error": f"Not a file: {path}"}

        # Size guard (max 5 MB)
        file_size = os.path.getsize(path)
        if file_size > 5_000_000:
            return {"success": False, "error": f"File too large ({format_size(file_size)}). Max: 5 MB"}

        try:
            ext = os.path.splitext(path)[1].lower()

            if ext == '.json':
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    data = json.load(f)
                # For very large JSON, provide a summary structure
                data_str = json.dumps(data, indent=2, ensure_ascii=False, default=str)
                truncated = len(data_str) > 15000
                return {
                    "success": True,
                    "path": path,
                    "filename": os.path.basename(path),
                    "type": "json",
                    "size": format_size(file_size),
                    "data": data,
                    "truncated": truncated,
                    "message": f"Read JSON file: {os.path.basename(path)} ({format_size(file_size)})"
                }
            else:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                truncated = len(content) > 15000
                line_count = content.count('\n') + 1
                return {
                    "success": True,
                    "path": path,
                    "filename": os.path.basename(path),
                    "type": ext.lstrip('.') or "text",
                    "size": format_size(file_size),
                    "lines": line_count,
                    "content": content[:15000],
                    "truncated": truncated,
                    "message": f"Read file: {os.path.basename(path)} ({format_size(file_size)}, {line_count} lines)"
                }
        except json.JSONDecodeError as e:
            return {"success": False, "error": f"Invalid JSON in {os.path.basename(path)}: {e}"}
        except UnicodeDecodeError:
            return {"success": False, "error": f"Cannot read {os.path.basename(path)} — binary file, not text."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- Data / Save Tools ----

    async def _tool_create_html(self, args: Dict) -> Dict:
        """Create a rich HTML report using the external template."""
        title = args.get('title', 'Keon AI Report')
        data = args.get('data', {})
        topic = sanitize_filename(args.get('topic', title))[:50]
        subtitle = args.get('subtitle', '')
        tags = args.get('tags', [])
        content = args.get('content', '')  # Allow raw HTML content from AI

        # If AI passed raw HTML content string instead of data dict, wrap it
        if content and not data:
            data = content

        # If the AI sent the last tool result, use that
        if not data and self._last_result:
            data = self._last_result

        html = build_html_from_data(
            title=title, data=data, topic=topic,
            subtitle=subtitle, tags=tags
        )

        # Save
        topic_dir = os.path.join(AI_REPORTS_DIR, topic)
        os.makedirs(topic_dir, exist_ok=True)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        filepath = os.path.join(topic_dir, f"{sanitize_filename(title)}_{ts}.html")
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(html)

        # Always tell the user where the file was saved
        print(f"\n  📄 HTML saved: {filepath}")

        from keon_html import TEMPLATE_FILE
        return {"success": True, "filepath": filepath, "size": len(html),
                "template": TEMPLATE_FILE,
                "message": f"HTML report saved to: {filepath}"}

    async def _tool_save_html(self, args: Dict) -> Dict:
        """Alias for create_html (backward compat)."""
        return await self._tool_create_html(args)

    async def _tool_save_json(self, args: Dict) -> Dict:
        filename = args.get('filename', 'data')
        data = args.get('data', {})
        topic = sanitize_filename(args.get('topic', filename))[:50]

        # If no data passed, use last tool result
        if not data and self._last_result:
            data = self._last_result

        topic_dir = os.path.join(AI_DATA_DIR, topic)
        os.makedirs(topic_dir, exist_ok=True)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        filepath = os.path.join(topic_dir, f"{sanitize_filename(filename)}_{ts}.json")

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)

        # Always tell the user where the file was saved
        print(f"\n  💾 JSON saved: {filepath}")

        return {"success": True, "filepath": filepath,
                "message": f"JSON data saved to: {filepath}"}

    # ---- Windows / OS Tools ----

    async def _tool_open_file(self, args: Dict) -> Dict:
        """Open a file with default or specified application."""
        path = args.get('path', args.get('filepath', ''))
        app = args.get('app', '')
        if not path:
            # Try to open last saved file
            if self._last_result and isinstance(self._last_result, dict):
                path = self._last_result.get('filepath', '')
            if not path:
                return {"success": False, "error": "No file path provided"}
        if not HAS_WINDOWS_TOOLS:
            return {"success": False, "error": "windows_tools module not available"}
        result = windows_tools.open_file(path, app=app)
        if result.get('success'):
            print(f"\n  📂 Opened: {path}" + (f" in {app}" if app else ""))
        return result

    async def _tool_open_folder(self, args: Dict) -> Dict:
        """Open a folder in Windows Explorer."""
        path = args.get('path', args.get('directory', ''))
        if not path:
            # Default to ai_reports or ai_data
            path = AI_REPORTS_DIR
        if not HAS_WINDOWS_TOOLS:
            return {"success": False, "error": "windows_tools module not available"}
        result = windows_tools.open_folder(path)
        if result.get('success'):
            print(f"\n  📁 Opened folder: {path}")
        return result

    async def _tool_open_url(self, args: Dict) -> Dict:
        """Open a URL in the browser."""
        url = args.get('url', '')
        browser = args.get('browser', '')
        if not url:
            return {"success": False, "error": "URL required"}
        if not HAS_WINDOWS_TOOLS:
            import webbrowser
            webbrowser.open(url if url.startswith('http') else f'https://{url}')
            return {"success": True, "url": url, "message": f"Opened {url} in browser"}
        result = windows_tools.open_url(url, browser=browser)
        if result.get('success'):
            print(f"\n  🌐 Opened URL: {url}")
        return result

    async def _tool_launch_app(self, args: Dict) -> Dict:
        """Launch an application."""
        app = args.get('app', args.get('name', ''))
        app_args = args.get('args', [])
        if not app:
            return {"success": False, "error": "App name required"}
        if not HAS_WINDOWS_TOOLS:
            return {"success": False, "error": "windows_tools module not available"}
        result = windows_tools.launch_app(app, args=app_args)
        if result.get('success'):
            print(f"\n  🚀 Launched: {app}")
        return result

    async def _tool_youtube_play(self, args: Dict) -> Dict:
        """Search and play YouTube video in desktop browser (Brave/Chrome) with auto ad-block."""
        query = args.get('query', args.get('search', args.get('target', '')))
        video_url = args.get('url', args.get('video_url', ''))
        browser = args.get('browser', 'brave')
        if HAS_WINDOWS_TOOLS:
            res = windows_tools.youtube_play(query=query, video_url=video_url, browser=browser)
            if res.get('success'):
                safe_print(f"\n  ▶️  {res.get('message')}")
            return res
        else:
            import webbrowser
            from urllib.parse import quote
            target = video_url if video_url else (f"https://www.youtube.com/results?search_query={quote(query)}" if query else "https://www.youtube.com")
            webbrowser.open(target)
            return {"success": True, "url": target, "message": f"Opened YouTube: {target}"}

    async def _tool_open_brave(self, args: Dict) -> Dict:
        """Launch Brave browser directly with target URL."""
        url = args.get('url', args.get('link', 'https://www.youtube.com'))
        if HAS_WINDOWS_TOOLS:
            res = windows_tools.open_brave(url)
            if res.get('success'):
                safe_print(f"\n  🦁 {res.get('message')}")
            return res
        else:
            import webbrowser
            webbrowser.open(url)
            return {"success": True, "url": url, "message": f"Opened {url} in browser"}

    async def _tool_run_terminal_command(self, args: Dict) -> Dict:
        """Execute a Windows shell command or script and capture output."""
        cmd = args.get('command', args.get('cmd', ''))
        timeout = args.get('timeout', 15)
        if not cmd:
            return {"success": False, "error": "Command string required"}
        if HAS_WINDOWS_TOOLS:
            res = windows_tools.run_terminal_command(cmd, timeout=timeout)
            if res.get('success'):
                safe_print(f"\n  💻 Command output:\n{res.get('output', '')[:300]}")
            return res
        else:
            import subprocess
            proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
            return {"success": proc.returncode == 0, "output": proc.stdout or proc.stderr, "exit_code": proc.returncode}

    async def _tool_open_settings(self, args: Dict) -> Dict:
        """Open Windows Settings directly via ms-settings URI scheme."""
        page = args.get('page', args.get('target', args.get('query', '')))
        if HAS_WINDOWS_TOOLS:
            res = windows_tools.open_windows_settings(page)
            if res.get('success'):
                safe_print(f"\n  ⚙️  {res.get('message')}")
            return res
        else:
            import os
            uri = f"ms-settings:{page}" if page else "ms-settings:"
            os.startfile(uri)
            return {"success": True, "action": "open_settings", "page": page or "Home", "message": f"Opened Windows Settings ({page or 'Home'})"}

    async def _tool_write_and_open_note(self, args: Dict) -> Dict:
        """Write text to a note file and open in Notepad."""
        content = args.get('content', args.get('text', ''))
        title = args.get('title', args.get('name', 'quick_note'))
        if HAS_WINDOWS_TOOLS:
            res = windows_tools.write_and_open_note(content=content, title=title)
            if res.get('success'):
                safe_print(f"\n  📝 {res.get('message')}")
            return res
        else:
            return {"success": False, "error": "windows_tools not available"}

    async def _tool_open_recent(self, args: Dict) -> Dict:
        """Get most recent file(s) from a directory, optionally open it."""
        directory = args.get('directory', 'ai_reports')
        extension = args.get('extension', '')
        should_open = args.get('open', False)
        app = args.get('app', '')
        count = args.get('count', 1)

        # Map shorthand names to full paths
        dir_map = {
            'ai_reports': AI_REPORTS_DIR,
            'ai_data': AI_DATA_DIR,
            'reports': AI_REPORTS_DIR,
            'data': AI_DATA_DIR,
        }
        directory = dir_map.get(directory.lower(), directory)

        if not HAS_WINDOWS_TOOLS:
            return {"success": False, "error": "windows_tools module not available"}

        result = windows_tools.get_recent_files(directory, extension=extension, count=count)

        if result.get('success') and result.get('files') and should_open:
            recent_file = result['files'][0]['path']
            open_result = windows_tools.open_file(recent_file, app=app)
            result['opened'] = open_result
            print(f"\n  📂 Opened recent: {recent_file}")

        return result

    async def _tool_search_files(self, args: Dict) -> Dict:
        """Search for files by name in a directory."""
        directory = args.get('directory', AI_REPORTS_DIR)
        query = args.get('query', '')
        extensions = args.get('extensions', None)

        if not query:
            return {"success": False, "error": "Search query required"}

        # Map shorthand names
        dir_map = {
            'ai_reports': AI_REPORTS_DIR,
            'ai_data': AI_DATA_DIR,
            'reports': AI_REPORTS_DIR,
            'data': AI_DATA_DIR,
        }
        directory = dir_map.get(directory.lower(), directory)

        if not HAS_WINDOWS_TOOLS:
            return {"success": False, "error": "windows_tools module not available"}

        return windows_tools.search_files(directory, query, extensions=extensions)

    # ---- Download Extras ----

    async def _tool_download_thumbnail(self, args: Dict) -> Dict:
        """Download thumbnail from a video URL."""
        url = args.get('url', '')
        if not url:
            return {"success": False, "error": "URL required"}
        try:
            from extractors import extract_metadata
            metadata = await extract_metadata(url)
            if not metadata or not metadata.best_thumbnail:
                return {"success": False, "error": "Could not find thumbnail for this URL"}
            thumb_url = metadata.best_thumbnail.url
            scraper = await self._get_scraper()
            if not scraper:
                return {"success": False, "error": "Scraper not available"}
            result = await scraper.download_image(
                thumb_url,
                output_dir=os.path.join(config.paths.base_dir, "thumbnails")
            )
            if result.get('success'):
                result['message'] = f"Thumbnail saved: {result.get('filepath', '?')} ({result.get('size', '?')})"
                result['video_title'] = getattr(metadata, 'title', '')
            return result
        except ImportError:
            return {"success": False, "error": "Extractors module not available"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- History / Stats Tools ----

    async def _tool_download_history(self, args: Dict) -> Dict:
        """View download history."""
        limit = min(int(args.get('limit', 20)), 50)
        try:
            from database import DownloadDatabase
            db = DownloadDatabase()
            history = db.list_media(limit=limit)
            if not history:
                return {"success": True, "data": [], "message": "No downloads found in history"}
            items = []
            for item in history:
                items.append({
                    "title": item.get('title') or item.get('filename', 'Unknown'),
                    "size": format_size(item.get('filesize', 0)),
                    "type": item.get('media_type', 'unknown'),
                    "has_audio": item.get('has_audio', False),
                    "filepath": item.get('filepath', ''),
                })
            return {
                "success": True, "total": len(items), "downloads": items,
                "message": f"Found {len(items)} downloads in history"
            }
        except ImportError:
            return {"success": False, "error": "Database module not available"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_search_downloads(self, args: Dict) -> Dict:
        """Search download history."""
        query = args.get('query', '')
        if not query:
            return {"success": False, "error": "Search query required"}
        try:
            from database import DownloadDatabase
            db = DownloadDatabase()
            results = db.search(query)
            media = results.get('media', [])
            items = [{"title": m.get('title', 'Unknown'), "type": m.get('media_type', '?'),
                       "filepath": m.get('filepath', '')} for m in media[:20]]
            return {
                "success": True, "query": query, "total": len(media),
                "results": items,
                "message": f"Found {len(media)} results for '{query}'"
            }
        except ImportError:
            return {"success": False, "error": "Database module not available"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_view_statistics(self, args: Dict) -> Dict:
        """View download statistics."""
        try:
            from database import DownloadDatabase
            db = DownloadDatabase()
            stats = db.get_stats()
            msg_parts = []
            if stats.get('total_downloads'): msg_parts.append(f"{stats['total_downloads']} total downloads")
            if stats.get('videos'): msg_parts.append(f"{stats['videos']} videos")
            if stats.get('audio_files'): msg_parts.append(f"{stats['audio_files']} audio")
            if stats.get('total_size_gb'): msg_parts.append(f"{stats['total_size_gb']:.2f} GB total")
            return {
                "success": True, "data": stats,
                "message": "Stats: " + " | ".join(msg_parts) if msg_parts else "No statistics available"
            }
        except ImportError:
            return {"success": False, "error": "Database module not available"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_resume_failed(self, args: Dict) -> Dict:
        """Resume failed downloads."""
        try:
            from database import DownloadDatabase
            db = DownloadDatabase()
            failed = db.list_media(status='failed', limit=20)
            if not failed:
                return {"success": True, "data": [], "message": "No failed downloads to resume"}
            items = [{"title": f.get('title', 'Unknown'), "url": f.get('url', ''),
                       "error": f.get('error', '')} for f in failed]
            return {
                "success": True, "total": len(items), "failed_downloads": items,
                "message": f"Found {len(items)} failed downloads that can be retried"
            }
        except ImportError:
            return {"success": False, "error": "Database module not available"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- System Tools ----

    async def _tool_check_dependencies(self, args: Dict) -> Dict:
        """Check system dependencies."""
        from utils import run_command
        deps = {}
        # Check ffmpeg
        ok, out, _ = run_command(['ffmpeg', '-version'], timeout=10)
        ver = out.split('\n')[0][:60] if ok and out else 'Not found'
        deps['ffmpeg'] = {"installed": ok, "version": ver}
        # Check ffprobe
        ok2, _, _ = run_command(['ffprobe', '-version'], timeout=10)
        deps['ffprobe'] = {"installed": ok2}
        # Check yt-dlp
        ok3, out3, _ = run_command(['yt-dlp', '--version'], timeout=10)
        deps['yt-dlp'] = {"installed": ok3, "version": out3.strip()[:30] if ok3 and out3 else 'Not found'}
        # Python packages
        for pkg in ['aiohttp', 'aiofiles', 'bs4', 'PIL', 'scrapling']:
            try:
                __import__(pkg if pkg != 'PIL' else 'PIL')
                deps[pkg] = {"installed": True}
            except ImportError:
                deps[pkg] = {"installed": False}
        installed = sum(1 for v in deps.values() if v.get('installed'))
        return {
            "success": True, "data": deps,
            "message": f"Dependencies: {installed}/{len(deps)} installed"
        }

    async def _tool_verify_directories(self, args: Dict) -> Dict:
        """Verify and create storage directories."""
        config.paths.init_all()
        dirs = {
            "videos": config.paths.videos,
            "audio": config.paths.audio,
            "images": config.paths.images,
            "osint": config.paths.osint,
        }
        if hasattr(config.paths, 'thumbnails'):
            dirs["thumbnails"] = config.paths.thumbnails
        status = {}
        for name, path in dirs.items():
            exists = os.path.isdir(path)
            status[name] = {"path": path, "exists": exists}
        return {
            "success": True, "data": status,
            "message": f"All {len(dirs)} directories verified and ready"
        }

    async def _tool_clear_temp(self, args: Dict) -> Dict:
        """Clear temporary files."""
        try:
            from utils import cleanup_temp_files
            count = cleanup_temp_files(max_age_hours=1)
            return {
                "success": True, "removed": count,
                "message": f"Removed {count} temporary files" if count else "No temporary files to remove"
            }
        except ImportError:
            return {"success": False, "error": "cleanup_temp_files not available in utils"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_update_ytdlp(self, args: Dict) -> Dict:
        """Update yt-dlp to latest version."""
        from utils import run_command
        # Get current version
        ok_old, old_ver, _ = run_command(['yt-dlp', '--version'], timeout=10)
        old_ver = old_ver.strip() if ok_old and old_ver else 'unknown'
        # Update
        ok, out, err = run_command(['pip', 'install', '-U', 'yt-dlp'], timeout=120)
        if not ok:
            return {"success": False, "error": f"Update failed: {err[:150] if err else 'Unknown error'}"}
        # Get new version
        ok_new, new_ver, _ = run_command(['yt-dlp', '--version'], timeout=10)
        new_ver = new_ver.strip() if ok_new and new_ver else 'unknown'
        if old_ver == new_ver:
            msg = f"yt-dlp is already up to date (v{new_ver})"
        else:
            msg = f"yt-dlp updated: v{old_ver} → v{new_ver}"
        return {"success": True, "old_version": old_ver, "new_version": new_ver, "message": msg}

    # =========================================================================
    # SIAI — Self-Improvement AI Tools (Sandboxed)
    # =========================================================================

    def _siai_resolve(self, shortname: str) -> Optional[str]:
        """Resolve a short filename to its allowed absolute path. Returns None if not allowed."""
        # Accept both shortnames and full paths
        if shortname in SIAI_ALLOWED_FILES:
            return SIAI_ALLOWED_FILES[shortname]
        # Check if user passed the full path
        norm = os.path.normpath(os.path.abspath(shortname))
        for allowed_path in SIAI_ALLOWED_FILES.values():
            if os.path.normpath(allowed_path) == norm:
                return allowed_path
        return None

    def _siai_backup(self, filepath: str) -> str:
        """Create a timestamped backup of a file. Returns the backup path."""
        if not os.path.exists(filepath):
            return ""
        basename = os.path.basename(filepath)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = os.path.join(SIAI_BACKUP_DIR, f"{basename}.{ts}.bak")
        import shutil
        shutil.copy2(filepath, backup_path)
        log_info(f"SIAI backup: {backup_path}")
        return backup_path

    def _siai_latest_backup(self, filepath: str) -> Optional[str]:
        """Find the most recent backup file for a given source file."""
        basename = os.path.basename(filepath)
        prefix = f"{basename}."
        backups = sorted(
            [f for f in os.listdir(SIAI_BACKUP_DIR) if f.startswith(prefix) and f.endswith('.bak')],
            reverse=True
        )
        if backups:
            return os.path.join(SIAI_BACKUP_DIR, backups[0])
        return None

    def _siai_validate_py(self, content: str, filepath: str) -> Optional[str]:
        """Validate Python syntax. Returns error message or None if OK."""
        try:
            compile(content, filepath, 'exec')
            return None
        except SyntaxError as e:
            return f"SyntaxError at line {e.lineno}: {e.msg}"

    
    # ---- God's Eye View & Geospatial Intelligence Tools ----

    async def _tool_gods_eye_status(self, args: Dict) -> Dict:
        """Check status of God's Eye View server and live geospatial feeds."""
        try:
            import gods_eye_view
            status = gods_eye_view.get_server_status()
            env = gods_eye_view.check_node_environment()
            return {"success": True, "server_status": status, "node_environment": env}
        except ImportError:
            return {"success": False, "error": "gods_eye_view module not found"}

    async def _tool_gods_eye_launch(self, args: Dict) -> Dict:
        """Launch God's Eye View Tactical Orbital HUD in browser with real-time telemetry."""
        try:
            import gods_eye_view
            target = args.get("target", "")
            telemetry = None
            if target:
                telemetry = await gods_eye_view.build_tactical_dossier(target)
            else:
                f_task = gods_eye_view.fetch_live_flights()
                s_task = gods_eye_view.fetch_satellite_tle(category="active")
                eq_task = gods_eye_view.fetch_earthquake_events(min_magnitude=3.0)
                c_task = gods_eye_view.fetch_cctv_feeds()
                f_res, s_res, eq_res, c_res = await asyncio.gather(f_task, s_task, eq_task, c_task)
                telemetry = {
                    "flights": f_res.get("flights", []),
                    "satellites": s_res.get("satellites", []),
                    "earthquakes": eq_res.get("earthquakes", []),
                    "cctv": c_res.get("cctv", [])
                }
            res = gods_eye_view.launch_offline_hud(telemetry)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_track_flight(self, args: Dict) -> Dict:
        """Track live aircraft in airspace or search callsign using OpenSky."""
        try:
            import gods_eye_view
            city = args.get("city", "")
            callsign = args.get("callsign", "")
            radius_km = float(args.get("radius_km", 150.0))
            lat = args.get("lat")
            lon = args.get("lon")
            if city and (lat is None or lon is None):
                geo = await gods_eye_view.geocode_location(city)
                if geo:
                    lat, lon = geo["lat"], geo["lon"]
            res = await gods_eye_view.fetch_live_flights(lat=lat, lon=lon, radius_km=radius_km, callsign=callsign)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_track_satellite(self, args: Dict) -> Dict:
        """Track overhead satellites and ISS from CelesTrak."""
        try:
            import gods_eye_view
            category = args.get("category", "active")
            res = await gods_eye_view.fetch_satellite_tle(category=category)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_cctv_lookup(self, args: Dict) -> Dict:
        """Lookup public traffic CCTV camera feeds."""
        try:
            import gods_eye_view
            city = args.get("city", "")
            lat = args.get("lat")
            lon = args.get("lon")
            res = await gods_eye_view.fetch_cctv_feeds(city_or_region=city, lat=lat, lon=lon)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_events(self, args: Dict) -> Dict:
        """Fetch real-time seismic earthquake events from USGS."""
        try:
            import gods_eye_view
            min_mag = float(args.get("min_magnitude", 2.5))
            limit = int(args.get("limit", 20))
            res = await gods_eye_view.fetch_earthquake_events(min_magnitude=min_mag, limit=limit)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_tactical_dossier(self, args: Dict) -> Dict:
        """Build multi-vector 3D geospatial intelligence dossier on target."""
        try:
            import gods_eye_view
            target = args.get("target", "Texas State Capitol")
            res = await gods_eye_view.build_tactical_dossier(target)
            return {"success": True, "dossier": res}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_geocode(self, args: Dict) -> Dict:
        """Geocode address, city, or landmark coordinates using OpenStreetMap Nominatim (Free, no key)."""
        try:
            import gods_eye_view
            query = args.get("query", "")
            res = await gods_eye_view.geocode_location(query)
            return {"success": bool(res), "location": res}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_gods_eye_osm_pois(self, args: Dict) -> Dict:
        """Query OpenStreetMap Overpass API for tactical infrastructure and POIs."""
        try:
            import gods_eye_view
            lat = float(args.get("lat", 28.6139))
            lon = float(args.get("lon", 77.2090))
            radius_m = int(args.get("radius_m", 3000))
            amenity = args.get("amenity", "hospital|police|embassy|aerodrome|fuel|fire_station")
            res = await gods_eye_view.fetch_osm_pois(lat=lat, lon=lon, radius_m=radius_m, amenity=amenity)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- MemPalace Continuous Memory Tools ----

    async def _tool_mempalace_remember(self, args: Dict) -> Dict:
        """Store knowledge, preferences, or findings in MemPalace."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            res = palace.remember(
                wing=args.get("wing", "user"),
                room=args.get("room", "general"),
                title=args.get("title", "Untitled Memory"),
                content=args.get("content", ""),
                tags=args.get("tags", []),
                metadata=args.get("metadata", {})
            )
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_recall(self, args: Dict) -> Dict:
        """Retrieve relevant memories from MemPalace using semantic hybrid search."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            query = args.get("query", "")
            wing = args.get("wing")
            room = args.get("room")
            limit = int(args.get("limit", 3))
            memories = palace.recall(query=query, wing=wing, room=room, limit=limit)
            return {"success": True, "count": len(memories), "memories": memories}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_stats(self, args: Dict) -> Dict:
        """Get MemPalace storage statistics across wings and rooms."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            return palace.get_palace_stats()
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_mine(self, args: Dict) -> Dict:
        """Mine documents or conversation transcripts into MemPalace."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            path = args.get("target_path", "C:/scraper")
            return palace.mine_conversations(path)
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_consolidate(self, args: Dict) -> Dict:
        """Consolidate old memories into compact summaries and prune stale entries."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            max_chats = int(args.get("max_chats", 12))
            max_news = int(args.get("max_news", 20))
            return palace.consolidate_memories(max_chats=max_chats, max_news=max_news)
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_personality(self, args: Dict) -> Dict:
        """View or distill user personality traits, habits, and preferences."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            action = args.get("action", "view")
            if action == "distill":
                return palace.distill_user_personality()
            return {"success": True, "personality": palace.get_user_personality()}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_mempalace_suggest(self, args: Dict) -> Dict:
        """Get proactive, high-value suggestions on what Keon AI can do next for the user."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            suggestions = palace.suggest_useful_actions()
            return {"success": True, "suggestions": suggestions}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ---- Browser-Use & Chrome DevTools Protocol (CDP) Tools ----

    async def _tool_browser_use_task(self, args: Dict) -> Dict:
        """Execute autonomous multi-step web task using Chromium browser agent."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            task = args.get("task", "")
            max_steps = int(args.get("max_steps", 10))
            headless = bool(args.get("headless", True))
            res = await agent.run_autonomous_task(task=task, max_steps=max_steps, headless=headless)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_browser_navigate(self, args: Dict) -> Dict:
        """Navigate to URL in Chromium browser and inspect interactive DOM."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            url = args.get("url", "")
            headless = bool(args.get("headless", True))
            res = await agent.navigate(url=url, headless=headless)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_browser_click(self, args: Dict) -> Dict:
        """Click element by selector or text in Chromium browser."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            target = args.get("selector_or_text", "")
            res = await agent.click(target)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_browser_type(self, args: Dict) -> Dict:
        """Type text into input field in Chromium browser."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            selector = args.get("selector", "input")
            text = args.get("text", "")
            res = await agent.type_text(selector, text)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_browser_screenshot(self, args: Dict) -> Dict:
        """Capture screenshot of active page in Chromium browser."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            url = args.get("url")
            out_p = args.get("output_path")
            res = await agent.screenshot(url=url, output_path=out_p)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_browser_cdp_eval(self, args: Dict) -> Dict:
        """Evaluate JavaScript via Chrome DevTools Protocol (CDP)."""
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            script = args.get("script", "")
            res = await agent.evaluate_cdp(script)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}


    # ---- SIAI Tool: List Files ----

    async def _tool_siai_list_files(self, args: Dict) -> Dict:
        """List all SIAI-allowed files with metadata."""
        files_info = []
        for shortname, fullpath in SIAI_ALLOWED_FILES.items():
            info = {"name": shortname, "path": fullpath, "exists": os.path.exists(fullpath)}
            if info["exists"]:
                stat = os.stat(fullpath)
                info["size_bytes"] = stat.st_size
                info["size"] = format_size(stat.st_size)
                info["last_modified"] = datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
                # Count lines for text files
                try:
                    with open(fullpath, 'r', encoding='utf-8', errors='replace') as f:
                        info["lines"] = sum(1 for _ in f)
                except Exception:
                    info["lines"] = "?"
            files_info.append(info)

        # Count backups
        backup_count = len([f for f in os.listdir(SIAI_BACKUP_DIR) if f.endswith('.bak')])

        return {
            "success": True,
            "files": files_info,
            "backup_count": backup_count,
            "backup_dir": SIAI_BACKUP_DIR,
            "message": f"SIAI access: {len(files_info)} files, {backup_count} backups"
        }

    