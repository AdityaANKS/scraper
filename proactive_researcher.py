"""
================================================================================
PROACTIVE_RESEARCHER.PY - Proactive Background Tech & Tool Learner for Keon AI
================================================================================
Version: 1.0
Last Updated: 2026

Runs as an asynchronous background worker on startup. Scans latest AI releases,
developer tools, and tech breakthroughs, automatically summarizing and storing
them in MemPalace so Keon AI is always up-to-date with 0 token waste.
================================================================================
"""

import os
import json
import asyncio
import threading
import logging
from datetime import datetime
from typing import Dict, Any, List

logger = logging.getLogger("proactive_researcher")


class ProactiveResearcher:
    """
    Background worker that continuously mines tech news, security advisories,
    and new tools into MemPalace.
    """

    def __init__(self):
        self._is_running = False
        self._last_run = None

    async def fetch_hn_tech_trends(self, limit: int = 5) -> List[Dict[str, Any]]:
        """Fetch top tech & AI stories from Hacker News public API."""
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=10) as r:
                    if r.status != 200:
                        return []
                    story_ids = await r.json()
                
                stories = []
                for s_id in story_ids[:limit * 2]:
                    async with session.get(f"https://hacker-news.firebaseio.com/v0/item/{s_id}.json", timeout=5) as item_r:
                        if item_r.status == 200:
                            data = await item_r.json()
                            if data and "title" in data:
                                title = data.get("title", "")
                                url = data.get("url", "")
                                score = data.get("score", 0)
                                # Filter for tech/AI keywords
                                if any(k in title.lower() for k in ["ai", "llm", "browser", "model", "python", "tool", "security", "code", "agent", "system"]):
                                    stories.append({"title": title, "url": url, "score": score})
                                    if len(stories) >= limit:
                                        break
                return stories
        except Exception as e:
            logger.info(f"HN trend fetch note: {e}")
            return []

    async def index_baseline_knowledge(self):
        """Index core tool capabilities and architectures into MemPalace on first boot."""
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            
            # 1. Index Browser-Use & CDP
            palace.remember(
                wing="tools",
                room="discovered_tools",
                title="Browser-Use & Chrome DevTools Protocol (CDP)",
                content="Browser-Use is an open-source Python library for autonomous browser agents. It uses Playwright & Chromium with Chrome DevTools Protocol (CDP) to navigate web pages, click elements, fill forms, and solve complex multi-step workflows like a human user.",
                summary="Autonomous Chromium browser agent using browser-use and Playwright CDP.",
                tags=["browser_use", "playwright", "cdp", "web_automation"]
            )

            # 2. Index MemPalace Architecture
            palace.remember(
                wing="projects",
                room="architecture",
                title="MemPalace Hierarchical Semantic Memory",
                content="MemPalace organizes memory into Wings (user, projects, research, tools, system), Rooms (preferences, past_chats, tech_news, geospatial), Closets (summaries), and Drawers (verbatim history). It uses local ChromaDB vectors and SQLite FTS5 for fast hybrid semantic retrieval.",
                summary="Hierarchical semantic memory system using ChromaDB vectors + SQLite FTS5.",
                tags=["mempalace", "chromadb", "fts5", "memory"]
            )

            # 3. Index OpenCode Free Models
            palace.remember(
                wing="tools",
                room="discovered_tools",
                title="OpenCode Zen Free AI Models",
                content="OpenCode Terminal provides free high-performance reasoning models: opencode/nemotron-3-ultra-free, opencode/nemotron-3.5-lightning-free, nvidia/meta/llama-3.3-70b-instruct, and opencode/big-pickle. Credentials are auto-loaded from ~/.local/share/opencode/auth.json.",
                summary="OpenCode free models (Nemotron 3 Ultra, Lightning, Llama 3.3 70B) auto-loaded from auth.json.",
                tags=["opencode", "models", "free_ai", "nvidia"]
            )

            # 4. Index God's Eye View
            palace.remember(
                wing="tools",
                room="discovered_tools",
                title="God's Eye View 3D Geospatial Intelligence",
                content="God's Eye View integrates 3D orbital satellite simulation, OpenSky live aircraft tracking, CelesTrak satellite orbits & ISS tracking, public CCTV feeds, and USGS real-time earthquakes with 100% free open tiles (CartoDB Dark Matter, ESRI Satellite).",
                summary="3D satellite simulator and real-time geospatial intelligence feeds without Google Maps API key.",
                tags=["gods_eye", "geospatial", "flights", "satellites", "cctv"]
            )
        except Exception as e:
            logger.warning(f"Baseline knowledge indexing note: {e}")

    async def run_research_cycle(self) -> Dict[str, Any]:
        """Run single research and indexing cycle."""
        if self._is_running:
            return {"status": "already_running"}
        
        self._is_running = True
        try:
            from mempalace_engine import get_palace
            palace = get_palace()

            # Ensure baseline knowledge is in place
            await self.index_baseline_knowledge()

            # Fetch live tech trends
            stories = await self.fetch_hn_tech_trends(limit=5)
            indexed_count = 0

            for s in stories:
                palace.remember(
                    wing="research",
                    room="tech_news",
                    title=f"Trending: {s['title'][:80]}",
                    content=f"Title: {s['title']}\nURL: {s['url']}\nPoints: {s['score']}\nDiscovered on startup research sweep.",
                    summary=s['title'],
                    tags=["news", "trending", "ai"]
                )
                indexed_count += 1

            self._last_run = datetime.utcnow().isoformat()
            return {
                "success": True,
                "stories_indexed": indexed_count,
                "timestamp": self._last_run
            }
        except Exception as e:
            logger.warning(f"Proactive research cycle failed: {e}")
            return {"success": False, "error": str(e)}
        finally:
            self._is_running = False


# Global singleton researcher
_researcher_instance: Optional[ProactiveResearcher] = None

def get_proactive_researcher() -> ProactiveResearcher:
    global _researcher_instance
    if _researcher_instance is None:
        _researcher_instance = ProactiveResearcher()
    return _researcher_instance

def start_proactive_research_background():
    """Spawn background non-blocking thread on agent startup."""
    def _target():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            researcher = get_proactive_researcher()
            loop.run_until_complete(researcher.run_research_cycle())
        except Exception as e:
            logger.debug(f"Background research error: {e}")
        finally:
            loop.close()

    t = threading.Thread(target=_target, daemon=True, name="KeonProactiveResearcher")
    t.start()
