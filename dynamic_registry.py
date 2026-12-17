"""
================================================================================
DYNAMIC_REGISTRY.PY - Dynamic Tool & Knowledge Registry for Keon AI
================================================================================
Version: 1.0
Last Updated: 2026

Eliminates massive hardcoded prompt bloat by loading only relevant tool schemas
dynamically based on query intent. Reduces prompt token consumption by 85%.
================================================================================
"""

import re
from typing import Dict, Any, List, Optional, Set

# All tool schemas categorized into modular packages
TOOL_PACKAGES = {
    "memory_palace": {
        "mempalace_remember": {
            "name": "mempalace_remember",
            "desc": "Store knowledge, user preferences, research findings, or recipes in MemPalace.",
            "params": {"wing": "str (user/projects/research/tools/system)", "room": "str", "title": "str", "content": "str", "tags": "list[str] (optional)"}
        },
        "mempalace_recall": {
            "name": "mempalace_recall",
            "desc": "Search and retrieve past research, user habits, and old chat memories from MemPalace.",
            "params": {"query": "str", "wing": "str (optional)", "room": "str (optional)", "limit": "int (default 3)"}
        },
        "mempalace_stats": {
            "name": "mempalace_stats",
            "desc": "Get total memories and breakdown of wings and rooms in MemPalace.",
            "params": {}
        },
        "mempalace_mine": {
            "name": "mempalace_mine",
            "desc": "Mine conversation transcripts, logs, or project notes into MemPalace drawers.",
            "params": {"target_path": "str"}
        },
        "mempalace_consolidate": {
            "name": "mempalace_consolidate",
            "desc": "Consolidate old conversation dialogues into high-density summaries without losing facts, and prune stale scrapes.",
            "params": {"max_chats": "int (default 12)", "max_news": "int (default 20)"}
        },
        "mempalace_personality": {
            "name": "mempalace_personality",
            "desc": "View or update the permanent protected user personality profile and interaction habits.",
            "params": {"action": "str ('view' or 'distill')"}
        },
        "mempalace_suggest": {
            "name": "mempalace_suggest",
            "desc": "Get proactive, high-value suggestions on what Keon AI can do next for the user.",
            "params": {}
        }
    },
    "browser_automation": {
        "browser_use_task": {
            "name": "browser_use_task",
            "desc": "Autonomous Chromium browser agent via browser-use/Playwright. Navigates, clicks, fills forms, solves dynamic flows.",
            "params": {"task": "str (detailed goal description)", "max_steps": "int (default 10)", "headless": "bool (default true)"}
        },
        "browser_navigate": {
            "name": "browser_navigate",
            "desc": "Open URL in Chromium browser and capture interactive DOM snapshot.",
            "params": {"url": "str", "headless": "bool (default true)"}
        },
        "browser_click": {
            "name": "browser_click",
            "desc": "Click element on the active Chromium browser page using CSS selector or text.",
            "params": {"selector_or_text": "str"}
        },
        "browser_type": {
            "name": "browser_type",
            "desc": "Type text into an input field on the active browser page.",
            "params": {"selector": "str", "text": "str"}
        },
        "browser_screenshot": {
            "name": "browser_screenshot",
            "desc": "Capture screenshot of the active browser page or specific URL.",
            "params": {"url": "str (optional)", "output_path": "str (optional)"}
        },
        "browser_cdp_eval": {
            "name": "browser_cdp_eval",
            "desc": "Evaluate arbitrary JavaScript on the page using Chrome DevTools Protocol (CDP).",
            "params": {"script": "str"}
        }
    },
    "web_scraping": {
        "web_scrape": {
            "name": "web_scrape",
            "desc": "Fast HTTP fetch of a webpage (HTML, markdown, links, media).",
            "params": {"url": "str"}
        },
        "stealth_scrape": {
            "name": "stealth_scrape",
            "desc": "Bypass anti-bot protections (Cloudflare, bot guards) using Scrapling stealth engine.",
            "params": {"url": "str"}
        },
        "dynamic_scrape": {
            "name": "dynamic_scrape",
            "desc": "Scrape JavaScript-rendered single-page applications.",
            "params": {"url": "str", "wait_for": "str (optional CSS selector)"}
        },
        "extract_links": {
            "name": "extract_links",
            "desc": "Extract and categorize all hyperlinks from a web page.",
            "params": {"url": "str"}
        },
        "extract_images": {
            "name": "extract_images",
            "desc": "Extract all image URLs with dimensions and formats.",
            "params": {"url": "str"}
        },
        "web_search": {
            "name": "web_search",
            "desc": "Search the web via Serper Google API or SearXNG engine.",
            "params": {"query": "str", "num_results": "int (default 5)"}
        }
    },
    "geospatial_godseye": {
        "gods_eye_status": {
            "name": "gods_eye_status",
            "desc": "Check status of God's Eye View telemetry server and node environment.",
            "params": {}
        },
        "gods_eye_launch": {
            "name": "gods_eye_launch",
            "desc": "Launch God's Eye View 3D Orbital HUD in default browser with live flights, satellites, earthquakes.",
            "params": {"target": "str (optional target landmark)"}
        },
        "gods_eye_track_flight": {
            "name": "gods_eye_track_flight",
            "desc": "Track live aircraft radar via OpenSky ADS-B telemetry.",
            "params": {"city": "str (optional)", "callsign": "str (optional)", "radius_km": "float (default 150)"}
        },
        "gods_eye_track_satellite": {
            "name": "gods_eye_track_satellite",
            "desc": "Track overhead satellites and ISS from CelesTrak TLE database.",
            "params": {"category": "str (default 'active' or 'stations')"}
        },
        "gods_eye_cctv_lookup": {
            "name": "gods_eye_cctv_lookup",
            "desc": "Lookup public traffic CCTV camera feeds by city (Austin, London, Caltrans, NYC).",
            "params": {"city": "str"}
        },
        "gods_eye_events": {
            "name": "gods_eye_events",
            "desc": "Fetch real-time seismic earthquake events from USGS GeoJSON feed.",
            "params": {"min_magnitude": "float (default 2.5)", "limit": "int (default 10)"}
        },
        "gods_eye_tactical_dossier": {
            "name": "gods_eye_tactical_dossier",
            "desc": "Build multi-layer 3D geospatial intelligence dossier on target.",
            "params": {"target": "str"}
        },
        "gods_eye_geocode": {
            "name": "gods_eye_geocode",
            "desc": "Geocode address, city, or landmark coordinates using OpenStreetMap Nominatim (Free, no key).",
            "params": {"query": "str"}
        },
        "gods_eye_osm_pois": {
            "name": "gods_eye_osm_pois",
            "desc": "Query OpenStreetMap Overpass API for tactical infrastructure and POIs (hospitals, police, airports, fuel, embassies).",
            "params": {"lat": "float", "lon": "float", "radius_m": "int (default 3000)", "amenity": "str (optional)"}
        }
    },
    "osint_recon": {
        "osint_domain": {
            "name": "osint_domain",
            "desc": "Domain recon: DNS records, WHOIS, SSL certs, tech stack.",
            "params": {"domain": "str"}
        },
        "osint_ip": {
            "name": "osint_ip",
            "desc": "IP lookup: Geolocation, ASN, ISP, open ports, threat reputation.",
            "params": {"ip": "str"}
        },
        "osint_email": {
            "name": "osint_email",
            "desc": "Email intelligence: Deliverability, breaches, domain reputation via EmailRep.",
            "params": {"email": "str"}
        },
        "osint_username": {
            "name": "osint_username",
            "desc": "Username search across 400+ social and developer platforms (Sherlock engine).",
            "params": {"username": "str"}
        },
        "osint_phone": {
            "name": "osint_phone",
            "desc": "PhoneInfoga v3 + NumVerify phone intelligence: validation, carrier, line type, OVH zone, timezones, dorks, live web footprints, and risk score.",
            "params": {"phone": "str", "live_search": "bool (default true)"}
        },
        "phoneinfoga_scan": {
            "name": "phoneinfoga_scan",
            "desc": "Run full PhoneInfoga v3 scan (single number or list via phones) with libphonenumber, NumVerify, OVH, dorks, and live footprinting.",
            "params": {"phone": "str (or phones: list[str])", "live_search": "bool (default true)", "disable": "list[str] (optional)"}
        },
        "spiderfoot_scan": {
            "name": "spiderfoot_scan",
            "desc": "Run automated 200+ module SpiderFoot OSINT footprinting scan on target.",
            "params": {"target": "str", "target_type": "str (optional)"}
        },
        "darkweb_search": {
            "name": "darkweb_search",
            "desc": "Robin Engine: Multi-engine dark web search (Ahmia, Haystak, DarkSearch) with threat level scoring.",
            "params": {"query": "str", "max_results": "int (default 10)"}
        },
        "darkweb_recon": {
            "name": "darkweb_recon",
            "desc": "Robin Engine: Full automated Dark Web OSINT sweep on domain/breach target with AI dork expansion and MemPalace ingestion.",
            "params": {"target": "str", "max_results": "int (default 15)"}
        }
    },
    "media_download": {
        "download_audio": {
            "name": "download_audio",
            "desc": "Download audio stream (MP3/M4A) via yt-dlp with ID3 tags & thumbnail.",
            "params": {"url": "str"}
        },
        "download_image": {
            "name": "download_image",
            "desc": "Download image file to local images directory.",
            "params": {"url": "str"}
        },
        "download_thumbnail": {
            "name": "download_thumbnail",
            "desc": "Download best thumbnail image from video/audio URL.",
            "params": {"url": "str"}
        }
    },
    "system_ops": {
        "youtube_play": {
            "name": "youtube_play",
            "desc": "Open and play YouTube videos, music, or search in desktop Brave/Chrome browser with automatic ad-blocking.",
            "params": {"query": "str (video or song name)", "browser": "str (default 'brave')", "video_url": "str (optional)"}
        },
        "open_brave": {
            "name": "open_brave",
            "desc": "Open Brave browser on Windows desktop with target URL.",
            "params": {"url": "str (default 'https://www.youtube.com')"}
        },
        "run_terminal_command": {
            "name": "run_terminal_command",
            "desc": "Execute shell/terminal command or script on Windows (cmd/PowerShell) and return terminal output.",
            "params": {"command": "str", "timeout": "int (default 15)"}
        },
        "open_file": {
            "name": "open_file",
            "desc": "Open a local file in default or specified desktop application.",
            "params": {"filepath": "str"}
        },
        "open_folder": {
            "name": "open_folder",
            "desc": "Open directory in Windows File Explorer.",
            "params": {"folderpath": "str"}
        },
        "open_url": {
            "name": "open_url",
            "desc": "Open URL in default or specified web browser (Brave, Chrome, Edge).",
            "params": {"url": "str", "browser": "str (optional)"}
        },
        "open_settings": {
            "name": "open_settings",
            "desc": "Open Windows Settings pages directly (bluetooth, wifi, network, apps, update, display, sound, storage).",
            "params": {"page": "str (optional page name)"}
        },
        "launch_app": {
            "name": "launch_app",
            "desc": "Launch desktop applications on Windows (calc, notepad, taskmgr, control, code, wt, mspaint).",
            "params": {"app": "str (application name)"}
        },
        "run_kali_command": {
            "name": "run_kali_command",
            "desc": "Execute bash commands inside WSL2 Kali Linux (nmap, whois, dig, curl, traceroute, etc.).",
            "params": {"command": "str", "timeout": "int (default 30)"}
        },
        "kali_system_info": {
            "name": "kali_system_info",
            "desc": "Get system information, IP addresses, memory, and installed security tools from Kali Linux WSL.",
            "params": {}
        },
        "wifi_scan": {
            "name": "wifi_scan",
            "desc": "Scan host Wi-Fi adapters, connected Wi-Fi profile, signal strength, and IP configuration from Windows.",
            "params": {}
        },
        "create_html": {
            "name": "create_html",
            "desc": "Generate and open a styled Keon AI HTML intelligence report.",
            "params": {"title": "str", "data": "dict", "topic": "str (optional)"}
        }
    }
}


class DynamicToolRegistry:
    """
    Manages dynamic tool schema delivery to LLMs.
    Only provides tools needed for the user's current intent.
    """

    INTENT_KEYWORDS = {
        "browser_automation": ["browser", "navigate", "click", "form", "fill", "login", "button", "cdp", "devtools", "page interaction", "chromium"],
        "web_scraping": ["scrape", "extract", "html", "links", "images", "text from url", "crawl", "search", "google", "web", "news"],
        "geospatial_godseye": ["flight", "aircraft", "satellite", "orbit", "iss", "cctv", "camera", "earthquake", "god's eye", "godseye", "radar", "hud", "osm", "openstreetmap", "poi", "infrastructure", "nominatim", "overpass", "coordinates", "city", "map"],
        "osint_recon": ["domain", "ip", "email", "username", "sherlock", "phone", "phoneinfoga", "numverify", "caller", "voip", "whois", "spiderfoot", "recon", "dork", "osint", "dark web", "darkweb", "onion", "tor", "zero day", "zero-day", "0day", "exploit", "breach", "leak", "robin", "threat intel"],
        "media_download": ["download", "audio", "mp3", "music", "song", "thumbnail", "playlist", "yt-dlp", "video"],
        "memory_palace": ["remember", "palace", "recall", "memory", "past chat", "what did we", "my preference", "learn", "history", "suggest", "personality", "consolidate"],
        "system_ops": ["open file", "open folder", "explorer", "report", "create html", "launch", "yt", "youtube", "play", "video", "brave", "chrome", "browser", "cmd", "terminal", "powershell", "command", "run", "open", "kali", "wsl", "wifi", "wi-fi", "wlan", "linux", "nmap", "network scan"]
    }

    @classmethod
    def detect_active_packages(cls, query: str) -> Set[str]:
        """Detect which tool packages match the query intent."""
        query_lower = query.lower()
        active = {"memory_palace"}  # Always keep memory active for recall

        for pkg, keywords in cls.INTENT_KEYWORDS.items():
            for kw in keywords:
                if kw in query_lower:
                    active.add(pkg)
                    break

        # If general query or no specific match, provide core web & system tools
        if len(active) <= 1:
            active.update(["web_scraping", "system_ops", "browser_automation"])

        return active

    @classmethod
    def get_tool_definitions(cls, query: str = "", include_packages: Optional[List[str]] = None) -> str:
        """
        Build a compact, token-efficient tool definitions string (~200-400 tokens)
        containing ONLY relevant tools for the query.
        """
        if include_packages:
            active_pkgs = set(include_packages)
        elif query:
            active_pkgs = cls.detect_active_packages(query)
        else:
            active_pkgs = {"memory_palace", "web_scraping", "browser_automation", "system_ops"}

        lines = ["[AVAILABLE TOOLS (Dynamic Active Subset)]"]
        for pkg in active_pkgs:
            if pkg in TOOL_PACKAGES:
                for tool_name, info in TOOL_PACKAGES[pkg].items():
                    param_str = ", ".join([f"{k}: {v}" for k, v in info["params"].items()])
                    lines.append(f"- {tool_name}({param_str}): {info['desc']}")

        return "\n".join(lines)

    @classmethod
    def get_all_tool_names(cls) -> List[str]:
        """List all tool names across all packages."""
        names = []
        for pkg, tools in TOOL_PACKAGES.items():
            names.extend(tools.keys())
        return names
