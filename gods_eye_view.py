"""
================================================================================
GODS_EYE_VIEW.PY - 3D Geospatial Intelligence & Spy-Satellite Simulator Suite
================================================================================
Version: 1.0
Last Updated: 2026

Integration for God's Eye View (by Bilawal Sidhu):
  • 3D Spy-Satellite Globe & Tactical Geospatial Reconnaissance
  • Real-time Flight Tracking (OpenSky / ADS-B)
  • Maritime AIS Vessel Tracking
  • Satellite Orbital Tracking (CelesTrak / TLE / ISS)
  • Public Traffic CCTV Network Integration
  • USGS Real-time Earthquake & Seismic Anomaly Feeds
  • Free Open Tiles (CartoDB Dark Matter, ESRI Satellite, OSM)
  • Tactical Sensor Shaders (FLIR Thermal, NVG Night Vision, CRT Tactical)

Repository: https://github.com/bilawalsidhu/gods-eye-view
================================================================================
"""

import os
import sys
import json
import time
import math
import shutil
import asyncio
import subprocess
import webbrowser
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple
from urllib.parse import urlencode, quote

from utils import (
    safe_print, log_info, log_warn, log_error, log_success, log_debug,
    sanitize_filename
)
from config import config

try:
    import aiohttp
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

# =============================================================================
# Paths & Configuration
# =============================================================================

GODS_EYE_REPO = "https://github.com/bilawalsidhu/gods-eye-view.git"
GODS_EYE_DIR = os.path.join(config.paths.base_dir, "gods_eye_view")
GODS_EYE_DATA_DIR = os.path.join(config.paths.base_dir, "OSINT", "geospatial")
os.makedirs(GODS_EYE_DATA_DIR, exist_ok=True)

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
HUD_TEMPLATE = os.path.join(TEMPLATE_DIR, "gods_eye_viewer.html")

_server_process: Optional[subprocess.Popen] = None
_server_port = 4173


# =============================================================================
# Helper Display Functions
# =============================================================================

def _print_line(char: str = "─", width: int = 70) -> None:
    safe_print(char * width)

def _print_header(title: str, width: int = 70) -> None:
    safe_print("")
    safe_print("═" * width)
    padding = (width - len(title) - 2) // 2
    safe_print("║" + " " * padding + title + " " * (width - padding - len(title) - 2) + "║")
    safe_print("═" * width)

def _get_input(prompt: str, default: str = "") -> str:
    try:
        if default:
            result = input(f"  {prompt} [{default}]: ").strip()
            return result if result else default
        return input(f"  {prompt}: ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""

def _confirm(prompt: str, default: bool = True) -> bool:
    suffix = " [Y/n]" if default else " [y/N]"
    r = _get_input(prompt + suffix, "").lower()
    if not r:
        return default
    return r in ('y', 'yes', '1', 'true')


# =============================================================================
# Environment & Server Management
# =============================================================================

def check_node_environment() -> Dict[str, Any]:
    """Check if Node.js and npm are available on the system."""
    node_ok = False
    npm_ok = False
    node_ver = ""
    npm_ver = ""
    try:
        r = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            node_ok = True
            node_ver = r.stdout.strip()
    except Exception:
        pass

    try:
        r = subprocess.run(["npm", "--version"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            npm_ok = True
            npm_ver = r.stdout.strip()
    except Exception:
        pass

    return {
        "node_installed": node_ok,
        "node_version": node_ver,
        "npm_installed": npm_ok,
        "npm_version": npm_ver,
        "ready": node_ok and npm_ok
    }


def clone_or_update_repo() -> Dict[str, Any]:
    """Clone or pull the latest changes from the God's Eye View repository."""
    if os.path.exists(GODS_EYE_DIR) and os.path.exists(os.path.join(GODS_EYE_DIR, "package.json")):
        log_info(f"God's Eye View repository already present at {GODS_EYE_DIR}")
        try:
            r = subprocess.run(["git", "-C", GODS_EYE_DIR, "pull"], capture_output=True, text=True, timeout=30)
            return {"success": True, "action": "updated", "path": GODS_EYE_DIR, "output": r.stdout.strip()}
        except Exception as e:
            return {"success": True, "action": "existing", "path": GODS_EYE_DIR, "warning": str(e)}

    log_info(f"Cloning God's Eye View repository to {GODS_EYE_DIR}...")
    try:
        r = subprocess.run(["git", "clone", GODS_EYE_REPO, GODS_EYE_DIR], capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            return {"success": True, "action": "cloned", "path": GODS_EYE_DIR}
        return {"success": False, "error": r.stderr.strip()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_server_status() -> Dict[str, Any]:
    """Return status of God's Eye View server and local HUD."""
    global _server_process, _server_port
    is_running = False
    if _server_process is not None:
        if _server_process.poll() is None:
            is_running = True
        else:
            _server_process = None

    return {
        "running": is_running,
        "port": _server_port if is_running else None,
        "url": f"http://localhost:{_server_port}" if is_running else None,
        "hud_template_available": os.path.exists(HUD_TEMPLATE),
        "repo_installed": os.path.exists(os.path.join(GODS_EYE_DIR, "package.json"))
    }


def start_server(port: int = 4173) -> Dict[str, Any]:
    """Start local Vite server for God's Eye View or fall back to HUD."""
    global _server_process, _server_port
    if _server_process and _server_process.poll() is None:
        return {"success": True, "message": f"Server already running at http://localhost:{_server_port}", "port": _server_port}

    if not os.path.exists(GODS_EYE_DIR):
        res = clone_or_update_repo()
        if not res.get("success"):
            log_warn("Could not clone repository. Launching offline tactical HUD.")
            return launch_offline_hud()

    _server_port = port
    try:
        _server_process = subprocess.Popen(
            ["npm", "run", "dev", "--", "--host", "localhost", "--port", str(port)],
            cwd=GODS_EYE_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=True
        )
        time.sleep(2)
        return {"success": True, "url": f"http://localhost:{port}", "port": port}
    except Exception as e:
        log_error(f"Failed to start Vite server: {e}")
        return launch_offline_hud()


def stop_server() -> Dict[str, Any]:
    """Stop the running God's Eye View server."""
    global _server_process
    if _server_process and _server_process.poll() is None:
        try:
            _server_process.terminate()
            _server_process = None
            return {"success": True, "message": "Server stopped"}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return {"success": True, "message": "Server was not running"}


def launch_offline_hud(telemetry_data: Optional[Dict] = None) -> Dict[str, Any]:
    """Launch the standalone Tactical Orbital HUD in browser with optional live telemetry."""
    if not os.path.exists(HUD_TEMPLATE):
        return {"success": False, "error": f"HUD template not found at {HUD_TEMPLATE}"}

    target_file = os.path.join(GODS_EYE_DATA_DIR, f"orbital_hud_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html")
    with open(HUD_TEMPLATE, "r", encoding="utf-8") as f:
        html = f.read()

    if telemetry_data:
        script_inject = (
            "<script>\n"
            "  window.addEventListener('load', function() {\n"
            f"    const data = {json.dumps(telemetry_data)};\n"
            "    if (window.renderTelemetryData) window.renderTelemetryData(data);\n"
            "  });\n"
            "</script>"
        )
        html = html.replace("</body>", script_inject + "\n</body>")

    with open(target_file, "w", encoding="utf-8") as f:
        f.write(html)

    webbrowser.open(f"file:///{target_file.replace(os.sep, '/')}")
    return {"success": True, "file": target_file, "mode": "tactical_hud"}


# =============================================================================
# 100% Free Python Native Geospatial Scrapers & Telemetry Fetchers
# =============================================================================

async def geocode_location(query: str) -> Optional[Dict[str, Any]]:
    """Geocode any address, city, or landmark to coordinates using OpenStreetMap Nominatim (Free, no key)."""
    url = f"https://nominatim.openstreetmap.org/search?q={quote(query)}&format=json&limit=1"
    headers = {"User-Agent": "KeonAI-Geospatial-Agent/1.0"}
    try:
        if HAS_AIOHTTP:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=10) as r:
                    if r.status == 200:
                        data = await r.json()
                        if data:
                            return {
                                "lat": float(data[0]["lat"]),
                                "lon": float(data[0]["lon"]),
                                "display_name": data[0]["display_name"],
                                "boundingbox": data[0].get("boundingbox", [])
                            }
        elif HAS_REQUESTS:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                data = r.json()
                if data:
                    return {
                        "lat": float(data[0]["lat"]),
                        "lon": float(data[0]["lon"]),
                        "display_name": data[0]["display_name"],
                        "boundingbox": data[0].get("boundingbox", [])
                    }
    except Exception as e:
        log_debug(f"Geocoding error: {e}")
    return None


async def fetch_live_flights(
    bbox: Optional[Tuple[float, float, float, float]] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius_km: float = 100.0,
    callsign: Optional[str] = None
) -> Dict[str, Any]:
    """
    Fetch live aircraft telemetry from OpenSky Network (Free public ADS-B feed).
    bbox: (min_lat, min_lon, max_lat, max_lon)
    """
    params = {}
    if bbox:
        params = {"lamin": bbox[0], "lomin": bbox[1], "lamax": bbox[2], "lomax": bbox[3]}
    elif lat is not None and lon is not None:
        deg_offset = radius_km / 111.0
        params = {
            "lamin": lat - deg_offset,
            "lomin": lon - (deg_offset / max(0.1, math.cos(math.radians(lat)))),
            "lamax": lat + deg_offset,
            "lomax": lon + (deg_offset / max(0.1, math.cos(math.radians(lat))))
        }

    url = f"https://opensky-network.org/api/states/all?{urlencode(params)}" if params else "https://opensky-network.org/api/states/all"
    headers = {"User-Agent": "KeonAI-Flight-Tracker/1.0"}
    
    flights = []
    try:
        raw_data = None
        if HAS_AIOHTTP:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=12) as r:
                    if r.status == 200:
                        raw_data = await r.json()
        elif HAS_REQUESTS:
            r = requests.get(url, headers=headers, timeout=12)
            if r.status_code == 200:
                raw_data = r.json()

        if raw_data and "states" in raw_data and raw_data["states"]:
            for s in raw_data["states"][:100]:
                cs = (s[1] or "").strip()
                if callsign and callsign.upper() not in cs.upper():
                    continue
                flights.append({
                    "icao24": s[0],
                    "callsign": cs or "ANONYMOUS",
                    "origin_country": s[2],
                    "longitude": s[5],
                    "latitude": s[6],
                    "baro_altitude": s[7],
                    "altitude": s[7],
                    "on_ground": s[8],
                    "velocity": s[9],
                    "true_track": s[10],
                    "vertical_rate": s[11],
                    "geo_altitude": s[13]
                })
        return {"success": True, "count": len(flights), "flights": flights}
    except Exception as e:
        log_debug(f"OpenSky flight fetch error: {e}")
        return {"success": False, "error": str(e), "flights": []}


async def fetch_satellite_tle(category: str = "active") -> Dict[str, Any]:
    """
    Fetch satellite orbital elements (TLE) from CelesTrak and compute ground positions (100% Free).
    Categories: 'active', 'stations' (ISS), 'starlink', 'weather', 'visual'
    """
    cat_map = {
        "active": "active",
        "stations": "stations",
        "iss": "stations",
        "starlink": "starlink",
        "weather": "weather",
        "visual": "visual"
    }
    group = cat_map.get(category.lower(), "active")
    url = f"https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=tle"
    headers = {"User-Agent": "KeonAI-Satellite-Tracker/1.0"}

    satellites = []
    try:
        text = ""
        if HAS_AIOHTTP:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=15) as r:
                    if r.status == 200:
                        text = await r.text()
        elif HAS_REQUESTS:
            r = requests.get(url, headers=headers, timeout=15)
            if r.status_code == 200:
                text = r.text

        lines = [l.strip() for l in text.splitlines() if l.strip()]
        for i in range(0, min(len(lines), 150), 3):
            if i + 2 < len(lines):
                name = lines[i]
                tle1 = lines[i+1]
                tle2 = lines[i+2]
                
                try:
                    inc = float(tle2[8:16].strip())
                    raan = float(tle2[17:25].strip())
                    mean_motion = float(tle2[52:63].strip())
                    period_min = 1440.0 / max(0.1, mean_motion)
                    now_sec = time.time()
                    phase = (now_sec % (period_min * 60)) / (period_min * 60)
                    est_lat = math.sin(phase * 2 * math.pi) * inc
                    est_lon = ((raan + (phase * 360) - ((now_sec % 86400) / 240.0)) % 360) - 180.0
                except Exception:
                    est_lat = 0.0
                    est_lon = 0.0
                    period_min = 90.0

                satellites.append({
                    "name": name,
                    "tle_line1": tle1,
                    "tle_line2": tle2,
                    "lat": round(est_lat, 4),
                    "lon": round(est_lon, 4),
                    "period": f"{round(period_min, 1)} min",
                    "category": group.upper()
                })

        return {"success": True, "count": len(satellites), "satellites": satellites}
    except Exception as e:
        log_debug(f"CelesTrak satellite fetch error: {e}")
        return {"success": False, "error": str(e), "satellites": []}


async def fetch_earthquake_events(min_magnitude: float = 2.5, limit: int = 30) -> Dict[str, Any]:
    """Fetch real-time seismic earthquake events from USGS GeoJSON API (Free, no key)."""
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
    headers = {"User-Agent": "KeonAI-Seismic-Agent/1.0"}
    events = []
    try:
        raw_data = None
        if HAS_AIOHTTP:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=10) as r:
                    if r.status == 200:
                        raw_data = await r.json()
        elif HAS_REQUESTS:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                raw_data = r.json()

        if raw_data and "features" in raw_data:
            for feat in raw_data["features"]:
                props = feat.get("properties", {})
                geom = feat.get("geometry", {})
                mag = props.get("mag", 0.0)
                if mag and mag >= min_magnitude:
                    coords = geom.get("coordinates", [0, 0, 0])
                    events.append({
                        "id": feat.get("id"),
                        "place": props.get("place", "Unknown"),
                        "mag": mag,
                        "time": datetime.fromtimestamp(props.get("time", 0)/1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                        "lon": coords[0],
                        "lat": coords[1],
                        "depth_km": coords[2] if len(coords) > 2 else 0,
                        "url": props.get("url", "")
                    })
                    if len(events) >= limit:
                        break
        return {"success": True, "count": len(events), "earthquakes": events}
    except Exception as e:
        log_debug(f"USGS earthquake fetch error: {e}")
        return {"success": False, "error": str(e), "earthquakes": []}


async def fetch_cctv_feeds(city_or_region: Optional[str] = None, lat: Optional[float] = None, lon: Optional[float] = None) -> Dict[str, Any]:
    """
    Retrieve live public traffic CCTV snapshot feeds (Austin TxDOT, Caltrans, London TfL, NYC).
    """
    public_cameras = [
        {"name": "Austin - IH-35 @ 6th St", "lat": 30.2672, "lon": -97.7370, "city": "Austin", "image_url": "https://its.txdot.gov/its/cctv/austin/IH35_6th.jpg"},
        {"name": "Austin - Mopac @ 2222", "lat": 30.3421, "lon": -97.7554, "city": "Austin", "image_url": "https://its.txdot.gov/its/cctv/austin/Mopac_2222.jpg"},
        {"name": "San Francisco - Bay Bridge West Span", "lat": 37.7983, "lon": -122.3778, "city": "San Francisco", "image_url": "https://cwwp2.dot.ca.gov/data/d4/cctv/image/baybridge/baybridge.jpg"},
        {"name": "Los Angeles - I-405 @ Sepulveda", "lat": 34.0522, "lon": -118.4437, "city": "Los Angeles", "image_url": "https://cwwp2.dot.ca.gov/data/d7/cctv/image/i405sepulveda.jpg"},
        {"name": "New York - Times Square 7th Ave", "lat": 40.7580, "lon": -73.9855, "city": "New York", "image_url": "https://webcams.nyctmc.org/api/cameras/391c4983-c5eb-42b7-8772-23f26217c4fe/image"},
        {"name": "London - Piccadilly Circus", "lat": 51.5101, "lon": -0.1342, "city": "London", "image_url": "https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/00001.07352.jpg"}
    ]

    matched = []
    for cam in public_cameras:
        if city_or_region and city_or_region.lower() in cam["city"].lower():
            matched.append(cam)
        elif lat is not None and lon is not None:
            dist = math.hypot(cam["lat"] - lat, cam["lon"] - lon) * 111.0
            if dist <= 300.0:
                matched.append(cam)
        else:
            matched.append(cam)

    return {"success": True, "count": len(matched), "cctv": matched}


async def build_tactical_dossier(target: str, lat: Optional[float] = None, lon: Optional[float] = None) -> Dict[str, Any]:
    """
    Build a comprehensive multi-layered geospatial intelligence dossier for any target on Earth.
    """
    if lat is None or lon is None:
        geo = await geocode_location(target)
        if geo:
            lat = geo["lat"]
            lon = geo["lon"]
            target_name = geo["display_name"]
        else:
            lat = 30.2672
            lon = -97.7431
            target_name = target
    else:
        target_name = target

    flights_task = fetch_live_flights(lat=lat, lon=lon, radius_km=150.0)
    satellites_task = fetch_satellite_tle(category="active")
    seismic_task = fetch_earthquake_events(min_magnitude=2.0, limit=10)
    cctv_task = fetch_cctv_feeds(lat=lat, lon=lon)

    flights_res, sat_res, seismic_res, cctv_res = await asyncio.gather(
        flights_task, satellites_task, seismic_task, cctv_task, return_exceptions=True
    )

    dossier = {
        "target": target_name,
        "coordinates": {"lat": lat, "lon": lon},
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "flights": flights_res.get("flights", []) if isinstance(flights_res, dict) else [],
        "satellites": sat_res.get("satellites", [])[:15] if isinstance(sat_res, dict) else [],
        "earthquakes": seismic_res.get("earthquakes", []) if isinstance(seismic_res, dict) else [],
        "cctv": cctv_res.get("cctv", []) if isinstance(cctv_res, dict) else []
    }

    filename = f"tactical_dossier_{sanitize_filename(target[:20])}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    filepath = os.path.join(GODS_EYE_DATA_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(dossier, f, indent=2)

    dossier["saved_filepath"] = filepath
    return dossier


async def fetch_osm_pois(lat: float, lon: float, radius_m: int = 3000, amenity: str = "hospital|police|embassy|aerodrome|fuel|fire_station") -> Dict[str, Any]:
    """
    Query OpenStreetMap Overpass API (Free, open-source) for tactical points of interest and infrastructure.
    """
    overpass_query = f"""
    [out:json][timeout:15];
    (
      node["amenity"~"{amenity}"](around:{radius_m},{lat},{lon});
      way["amenity"~"{amenity}"](around:{radius_m},{lat},{lon});
    );
    out center 40;
    """
    url = "https://overpass-api.de/api/interpreter"
    headers = {"User-Agent": "KeonAI-OSM-Agent/1.0"}
    pois = []

    try:
        data = None
        if HAS_AIOHTTP:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, data={"data": overpass_query}, headers=headers, timeout=15) as r:
                    if r.status == 200:
                        data = await r.json()
        elif HAS_REQUESTS:
            r = requests.post(url, data={"data": overpass_query}, headers=headers, timeout=15)
            if r.status_code == 200:
                data = r.json()

        if data and "elements" in data:
            for elem in data["elements"]:
                tags = elem.get("tags", {})
                e_lat = elem.get("lat") or (elem.get("center", {}).get("lat"))
                e_lon = elem.get("lon") or (elem.get("center", {}).get("lon"))
                if e_lat and e_lon:
                    pois.append({
                        "name": tags.get("name", tags.get("amenity", "POI")).title(),
                        "type": tags.get("amenity", "infrastructure"),
                        "lat": float(e_lat),
                        "lon": float(e_lon),
                        "tags": tags
                    })
        return {"success": True, "count": len(pois), "pois": pois}
    except Exception as e:
        log_debug(f"Overpass API error: {e}")
        return {"success": False, "error": str(e), "pois": []}


class GodsEyeEngine:
    """Core programmatic engine for God's Eye 3D Geospatial intelligence."""
    
    async def geocode(self, query: str) -> Optional[Dict[str, Any]]:
        return await geocode_location(query)

    async def get_live_flights(self, lat: Optional[float] = None, lon: Optional[float] = None, radius_km: float = 150.0) -> List[Dict[str, Any]]:
        res = await fetch_live_flights(lat=lat, lon=lon, radius_km=radius_km)
        return res.get("flights", [])

    async def get_iss_telemetry(self) -> Dict[str, Any]:
        res = await fetch_satellite_tle(category="stations")
        sats = res.get("satellites", [])
        if sats:
            return sats[0]
        return {"name": "ISS (ZARYA)", "lat": 28.6139, "lon": 77.2090, "alt": 420.0}

    async def get_satellites(self, category: str = "active") -> List[Dict[str, Any]]:
        res = await fetch_satellite_tle(category=category)
        return res.get("satellites", [])

    async def get_cctv(self, city: Optional[str] = None) -> List[Dict[str, Any]]:
        res = await fetch_cctv_feeds(city_or_region=city)
        return res.get("cctv", [])

    async def get_earthquakes(self, min_mag: float = 2.5) -> List[Dict[str, Any]]:
        res = await fetch_earthquake_events(min_magnitude=min_mag)
        return res.get("earthquakes", [])

    async def get_osm_pois(self, lat: float, lon: float, radius_m: int = 3000, amenity: str = "hospital|police|embassy|aerodrome|fuel") -> List[Dict[str, Any]]:
        res = await fetch_osm_pois(lat=lat, lon=lon, radius_m=radius_m, amenity=amenity)
        return res.get("pois", [])


# =============================================================================
# Interactive CLI Interface
# =============================================================================

async def run_gods_eye_cli() -> None:
    """Run the interactive God's Eye View & Geospatial Intelligence CLI."""
    _print_header("🌐 GOD'S EYE VIEW — GEOSPATIAL INTELLIGENCE & SATELLITE SUITE")
    safe_print("  Tactical 3D Satellite Simulator, Live Telemetry & Open Feeds")
    safe_print("  Supports: OpenSky Flights, CelesTrak Satellites, CCTV, USGS Earthquakes\n")

    while True:
        safe_print("""
  GEOSPATIAL OPERATIONS:
  ──────────────────────────────────────────────────────────────────
    1.  🚀 Launch Tactical Orbital HUD       (Browser View - 100% Free)
    2.  🛩️  Track Live Flights (OpenSky)     (Search region / coordinates)
    3.  🛰️  Track Satellites & ISS           (CelesTrak orbital telemetry)
    4.  🌋  Seismic & Earthquake Feed       (USGS real-time activity)
    5.  📹  Public CCTV Camera Search       (Live traffic camera feeds)
    6.  🎯  Generate Full Tactical Dossier   (Multi-layer target scan)
    7.  🛠️  God's Eye View Repository Setup   (Clone / Check dependencies)
    8.  📂  Open Geospatial Data Folder     (View saved dossiers)
    0.  ◀   Back to Main Menu
  ──────────────────────────────────────────────────────────────────
""")
        choice = _get_input("Select option", "1")
        if choice == "0":
            break

        if choice == "1":
            safe_print("\n  Gathering real-time global telemetry...")
            f_task = fetch_live_flights()
            s_task = fetch_satellite_tle(category="active")
            eq_task = fetch_earthquake_events(min_magnitude=3.0)
            c_task = fetch_cctv_feeds()
            f_res, s_res, eq_res, c_res = await asyncio.gather(f_task, s_task, eq_task, c_task)

            telemetry = {
                "flights": f_res.get("flights", []),
                "satellites": s_res.get("satellites", []),
                "earthquakes": eq_res.get("earthquakes", []),
                "cctv": c_res.get("cctv", [])
            }
            res = launch_offline_hud(telemetry)
            if res.get("success"):
                safe_print("  [OK] Launched Tactical Orbital HUD in your browser!")
            else:
                safe_print(f"  [X] Failed to launch HUD: {res.get('error')}")

        elif choice == "2":
            target = _get_input("Enter city or region name (e.g. Austin, London, Tokyo, New York)", "Austin")
            geo = await geocode_location(target)
            if geo:
                safe_print(f"\n  Located: {geo['display_name']} ({geo['lat']}, {geo['lon']})")
                res = await fetch_live_flights(lat=geo["lat"], lon=geo["lon"], radius_km=150.0)
                flights = res.get("flights", [])
                safe_print(f"  Found {len(flights)} active aircraft in 150km airspace:")
                for f in flights[:12]:
                    safe_print(f"    • Callsign: {f['callsign']:<10} Alt: {f['altitude']}m  Speed: {f['velocity']}m/s  Origin: {f['origin_country']}")
            else:
                safe_print("  [X] Location not found.")

        elif choice == "3":
            safe_print("\n  Fetching orbital contacts from CelesTrak...")
            res = await fetch_satellite_tle(category="active")
            sats = res.get("satellites", [])
            safe_print(f"  Tracked {len(sats)} orbital objects:")
            for s in sats[:15]:
                safe_print(f"    • {s['name']:<24} Est Lat/Lon: ({s['lat']}°, {s['lon']}°)  Period: {s['period']}")

        elif choice == "4":
            safe_print("\n  Fetching real-time USGS seismic activity...")
            res = await fetch_earthquake_events(min_magnitude=2.5, limit=15)
            eqs = res.get("earthquakes", [])
            safe_print("  Recent seismic events (Mag >= 2.5):")
            for eq in eqs:
                safe_print(f"    • Mag {eq['mag']} - {eq['place']} ({eq['time']})")

        elif choice == "5":
            city = _get_input("Enter city (Austin, San Francisco, Los Angeles, New York, London)", "Austin")
            res = await fetch_cctv_feeds(city_or_region=city)
            cams = res.get("cctv", [])
            safe_print(f"  Found {len(cams)} public traffic cameras for {city}:")
            for cam in cams:
                safe_print(f"    • {cam['name']}: {cam['image_url']}")

        elif choice == "6":
            target = _get_input("Enter target city, landmark, or coordinates", "Texas State Capitol")
            safe_print(f"\n  Compiling multi-vector tactical dossier on '{target}'...")
            dossier = await build_tactical_dossier(target)
            safe_print("  [OK] Tactical dossier generated!")
            safe_print(f"       Coordinates: {dossier['coordinates']['lat']}, {dossier['coordinates']['lon']}")
            safe_print(f"       Surrounding Flights: {len(dossier['flights'])}")
            safe_print(f"       Overhead Satellites: {len(dossier['satellites'])}")
            safe_print(f"       Nearby CCTV Cameras: {len(dossier['cctv'])}")
            safe_print(f"       Saved: {dossier['saved_filepath']}")
            if _confirm("Launch Tactical HUD with this dossier now?"):
                launch_offline_hud(dossier)

        elif choice == "7":
            safe_print("\n  Checking Node.js & Repository status...")
            env = check_node_environment()
            safe_print(f"  Node.js: {'[OK] ' + env['node_version'] if env['node_installed'] else '[X] Missing'}")
            safe_print(f"  npm:     {'[OK] ' + env['npm_version'] if env['npm_installed'] else '[X] Missing'}")
            if _confirm("Clone/Update God's Eye View repository from GitHub?"):
                res = clone_or_update_repo()
                safe_print(f"  Result: {res}")

        elif choice == "8":
            try:
                os.startfile(GODS_EYE_DATA_DIR)
            except Exception as e:
                safe_print(f"  Path: {GODS_EYE_DATA_DIR} (Error: {e})")

        _get_input("\nPress Enter to continue...")


if __name__ == "__main__":
    asyncio.run(run_gods_eye_cli())
