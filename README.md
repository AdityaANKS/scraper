# Scraper, OSINT & Keon AI Intelligence Suite

Welcome to the **Scraper, OSINT & Keon AI Intelligence Suite**—a unified, professional platform for web scraping, media downloading, Open Source Intelligence (OSINT) gathering, 3D geospatial satellite simulation (**God's Eye View**), and AI-powered research. 

This repository coordinates several command-line tools and web-based applications to help you retrieve, analyze, and document information from anywhere on the web.

---

## 🏗️ Project Architecture

Here is how the repository is structured, including all core modules and files:

| File | Description |
| :--- | :--- |
| **[`mempalace_engine.py`](file:///c:/scraper/mempalace_engine.py)** | **MemPalace Continuous Memory Engine**—Method of Loci hierarchical memory (Wings, Rooms, Drawers). Local ChromaDB vector search & SQLite FTS5 for recalling past research, user habits, and old chat memories. |
| **[`dynamic_registry.py`](file:///c:/scraper/dynamic_registry.py)** | **Dynamic Tool Registry**—Reduces system prompt token consumption by 85%+ by dynamically delivering only relevant tool schemas based on user intent. |
| **[`browser_agent.py`](file:///c:/scraper/browser_agent.py)** | **Browser-Use & Chrome DevTools Protocol (CDP)**—Autonomous human-like Chromium browser controller. Navigates pages, clicks interactive elements, fills forms, captures screenshots, and solves multi-step web tasks. |
| **[`proactive_researcher.py`](file:///c:/scraper/proactive_researcher.py)** | **Proactive Startup Auto-Researcher**—Asynchronous background worker that scans trending tech news, security alerts, and new AI tools on startup, indexing findings directly into MemPalace. |
| **[`gods_eye_view.py`](file:///c:/scraper/gods_eye_view.py)** | **God's Eye View & Geospatial Intelligence Suite**—3D spy-satellite simulator integration (by Bilawal Sidhu). Real-time OpenSky flight telemetry, CelesTrak satellite orbits & ISS tracking, public CCTV camera feeds, and USGS earthquake anomaly feeds. |
| **[`keon_ai.py`](file:///c:/scraper/keon_ai.py)** | **Keon AI Research Agent**—Self-aware, token-optimized reasoning assistant with MemPalace continuous memory, Browser-Use CDP, OSINT, and geospatial intelligence. |
| **[`keon_ui.py`](file:///c:/scraper/keon_ui.py)** | A local, dark-themed **Web Chat UI** for interacting with Keon AI, including MemPalace memory search, Browser-Use task launcher, file uploads, and OpenCode free models selector. |
| **[`keon_api.py`](file:///c:/scraper/keon_api.py)** | A **FastAPI REST Server** that exposes time, news, and geospatial telemetry endpoints with a live clock search widget. |
| **[`scraper.py`](file:///c:/scraper/scraper.py)** | Core media downloader and advanced web scraper using Scrapling (quick scrape, stealth anti-bot bypass, dynamic session browser, custom spider crawl). |
| **[`osint_cli.py`](file:///c:/scraper/osint_cli.py)** & **[`osint.py`](file:///c:/scraper/osint.py)** | The **OSINT Intelligence Center** CLI and engine. Handles domain, IP, email, phone (via NumVerify), username recon (Sherlock search), Google dorks, SpiderFoot scans, and God's Eye View orbital intel. |
| **[`SIAI.md`](file:///c:/scraper/SIAI.md)** | Sandboxed **Self-Improvement AI** log, tracking how Keon AI optimizes and patches its own codebase. |
| **[`spiderfoot_tool.py`](file:///c:/scraper/spiderfoot_tool.py)** | Core connector for running SpiderFoot scans and retrieving 200+ module details. |
| **[`image.py`](file:///c:/scraper/image.py)** | Dedicated bulk image scraper, downloader, and format corrector (e.g., WebP/HEIC conversion). |
| **[`exif_tool.py`](file:///c:/scraper/exif_tool.py)** | Tool to inspect and extract EXIF metadata from local files or URL-based media. |
| **[`windows_tools.py`](file:///c:/scraper/windows_tools.py)** | Sandboxed Windows OS automation commands (open files, launch applications, browse folders). |
| **[`config.py`](file:///c:/scraper/config.py)** | Central configuration management defining media quality, network settings, and save directories. |
| **[`database.py`](file:///c:/scraper/database.py)** | SQLite database module (`scraper.db`) for logging and tracking downloads, scrape sessions, and media history. |

---

## ⚡ Main Modules & Features

### 1. God's Eye View & Geospatial Intelligence ([`gods_eye_view.py`](file:///c:/scraper/gods_eye_view.py))
Tactical 3D satellite simulator and live geospatial intelligence:
* **Tactical Orbital HUD**: Browser-based tactical dashboard with 100% free open tiles (CartoDB Dark Matter, ESRI Satellite, OpenStreetMap) and sensor overlays (FLIR Thermal, NVG Night Vision, CRT Tactical).
* **Live Aircraft Radar**: Real-time ADS-B / OpenSky Network aircraft positions, altitude, ground speed, callsigns, and heading.
* **Satellite & ISS Tracking**: Live CelesTrak orbital elements, sub-satellite ground footprints, and pass calculations.
* **Public CCTV Streams**: Live traffic camera feeds for major cities (Austin, Caltrans, London TfL, NYC DOT).
* **Seismic & Natural Events**: USGS real-time earthquake feeds.

### 2. Keon AI Research Agent ([`keon_ai.py`](file:///c:/scraper/keon_ai.py))
A Perplexity-like research agent that acts on your command:
* **Tool Chaining**: Converts natural language requests into step-by-step tool actions across 70+ integrated tools.
* **Dual-Model & OpenCode Free Models Support**: Automatically loads credentials from OpenCode terminal (`~/.local/share/opencode/auth.json`) and routes tasks to **NVIDIA GLM-4.7 (Reasoning)** or free models like **Nemotron 3 Ultra**, **Nemotron 3.5 Lightning**, **Llama 3.3 70B**, and **Big Pickle**.
* **HTML Reports**: Generates premium dark-themed intelligence dossiers with stat grids, galleries, geospatial maps, and interactive code sections.
* **Self-Improvement AI (SIAI)**: Under strict sandboxing rules defined in **[`SIAI.md`](file:///c:/scraper/SIAI.md)**, Keon AI can outline, search, patch, and hot-reload its own files for performance tuning.

### 3. Web Scraper & Media Downloader ([`scraper.py`](file:///c:/scraper/scraper.py))
* **Audio Downloader**: Powered by `yt-dlp`. Downloads audio streams (MP3/M4A), processes playlists, embeds cover thumbnails and ID3 metadata.
* **Scrapling Engine**: Quick scrape, Stealth anti-bot bypass with Cloudflare solver, Dynamic JS rendering, and Spider crawl.

### 4. OSINT Intelligence Center ([`osint_cli.py`](file:///c:/scraper/osint_cli.py))
* **Target Recon**: Domain analysis, IP geolocation, EmailRep intelligence, NumVerify phone validation, Sherlock username recon (400+ platforms), and God's Eye View geospatial dossiers.
* **Automated Scanners**: Multi-vector target dossier creation and SpiderFoot 200+ module scanning.

---

## 🚀 How to Run the Tools

### 🌐 God's Eye View & Geospatial HUD
Launch the interactive geospatial satellite HUD:
```bash
python gods_eye_view.py
```

### 🧠 Keon AI Chat Bot (Terminal Mode)
Converse directly with the reasoning assistant in your shell:
```bash
python keon_ai.py
```
*(Backwards-compatible: `python namu_ai.py` also works)*

*Useful chat commands:*
* `/tools` — Prints all available 70+ tools categorized.
* `/siai` — Details the status and health of the Self-Improvement files.
* `/status` — Displays current model routing, uptime, and request statistics.
* `/clear` — Wipes current session history.

### 🖥️ Keon AI Web UI Server
Launch the local web server to chat in a modern dashboard interface:
```bash
python keon_ui.py
```
* Serves the local UI at **`http://localhost:7860`**.
* Features model selector with OpenCode free models, file uploads, interactive tool execution steps, and God's Eye View quick launch.

### 🕒 Clock & News API (FastAPI)
Run the FastAPI backend with live clock and geospatial telemetry:
```bash
python keon_api.py
```
* Starts a server at **`http://localhost:8000`**.

### 🔎 OSINT Intelligence Center
Launch the terminal-based OSINT panel with 42 modular operations:
```bash
python osint_cli.py
```

### 🌐 Web Scraper & Downloader CLI
```bash
python scraper.py
```

---

## 📂 Output & Save Directories

All outputs are saved cleanly inside a centralized folder (`~/scraper` or `C:\Users\<username>\scraper` by default):

* **`/OSINT/geospatial`** — God's Eye View tactical dossiers, satellite passes, and saved orbital HUDs.
* **`/OSINT`** — Geolocation, domain reports, usernames, and full recon dossiers.
* **`/ai_reports`** — Cited research files and styled HTML dossiers generated by Keon AI.
* **`/ai_data/uploads`** — Files uploaded through the Keon Web UI.
* **`/audio`** — Processed audio tracks (MP3/M4A).
* **`/images`** & **`/thumbnails`** — Scraped web images and audio thumbnail cards.
* **`/scraped_data`** — HTML, JSON, or CSV records generated by scraping.
* **`scraper.db`** — SQLite database containing all tracking indices.
* **`scraper.log`** — System execution logs.

---

Enjoy scraping, geospatial reconnaissance, and AI research! Always ensure you scrape responsibly and comply with target websites' terms of service.
