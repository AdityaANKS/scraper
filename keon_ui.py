"""
================================================================================
KEON_UI.PY - Next-Gen Keon AI Web UI Server
================================================================================
Version: 2.0 (Full Intelligence Command Center)
Last Updated: 2026

Features:
  - 5 Full-Fledged Workspaces: Copilot Chat, Autonomous Browser, MemPalace Loci,
    God's Eye 3D Radar, and OSINT Recon Matrix
  - Real-time API integrations for Chromium CDP, MemPalace hybrid recall,
    satellite orbits, and stealth web scrapers
  - Responsive Cyberpunk / Glassmorphic UI with zero emoji icons
================================================================================
"""

import os
import sys
import io
import re
import json
import asyncio
import threading
import webbrowser
import traceback
import base64
import mimetypes
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from datetime import datetime
from typing import Dict, List, Optional, Any

from config import config
from utils import safe_print, log_info, log_warn, log_error, log_success, sanitize_filename

# OpenCode Credentials Loader
_opencode_auth_path = os.path.expanduser("~/.local/share/opencode/auth.json")
if os.path.exists(_opencode_auth_path):
    try:
        with open(_opencode_auth_path, "r", encoding="utf-8") as _f:
            _auth_data = json.load(_f)
            if "nvidia" in _auth_data and "key" in _auth_data["nvidia"]:
                os.environ.setdefault("NVIDIA_API_KEY", _auth_data["nvidia"]["key"])
    except Exception as _e:
        pass

try:
    import aiohttp
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    _env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if os.path.exists(_env_path):
        with open(_env_path, 'r') as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith('#') and '=' in _line:
                    _k, _v = _line.split('=', 1)
                    os.environ.setdefault(_k.strip(), _v.strip())

# Paths
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
UI_TEMPLATE = os.path.join(TEMPLATE_DIR, "keon_ui.html")
UPLOAD_DIR = os.path.join(config.paths.base_dir, "ai_data", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Shared State
_keon_agent = None
_event_loop = None
_active_model = None
_uploaded_files: List[Dict[str, str]] = []


def _get_agent():
    global _keon_agent
    if _keon_agent is None:
        from keon_ai import KeonAI
        _keon_agent = KeonAI()
    return _keon_agent


def _reset_agent():
    global _keon_agent
    if _keon_agent:
        try:
            _run_async(_keon_agent.cleanup())
        except Exception:
            pass
        _keon_agent = None


def _run_async(coro):
    global _event_loop
    if _event_loop is None or _event_loop.is_closed():
        _event_loop = asyncio.new_event_loop()
        t = threading.Thread(target=_event_loop.run_forever, daemon=True)
        t.start()
    future = asyncio.run_coroutine_threadsafe(coro, _event_loop)
    return future.result(timeout=300)


class KeonUIHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Keon AI Command Center Web UI."""

    def log_message(self, format, *args):
        pass

    def _send_json(self, data: Any, status: int = 200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str, status: int = 200):
        body = html.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get('Content-Length', 0))
        return self.rfile.read(length) if length > 0 else b''

    def _parse_json_body(self) -> Dict:
        try:
            body = self._read_body()
            return json.loads(body) if body else {}
        except json.JSONDecodeError:
            return {}

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ('/', '/index.html'):
            self._serve_ui()
        elif path == '/api/models':
            self._handle_get_models()
        elif path == '/api/history':
            self._handle_get_history()
        elif path == '/api/model':
            self._handle_get_active_model()
        elif path == '/api/palace/stats':
            self._handle_palace_stats()
        elif path == '/api/palace/personality':
            self._handle_palace_personality()
        elif path == '/api/godseye/satellites':
            self._handle_godseye_satellites()
        elif path == '/api/godseye/flights':
            self._handle_godseye_flights()
        elif path.startswith('/api/uploads/'):
            self._serve_upload(path)
        else:
            self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/api/chat':
            self._handle_chat()
        elif path == '/api/model':
            self._handle_set_model()
        elif path == '/api/upload':
            self._handle_upload()
        elif path == '/api/palace/search':
            self._handle_palace_search()
        elif path == '/api/palace/consolidate':
            self._handle_palace_consolidate()
        elif path == '/api/browser/navigate':
            self._handle_browser_navigate()
        elif path == '/api/browser/task':
            self._handle_browser_task()
        elif path == '/api/osint/run':
            self._handle_osint_run()
        elif path == '/api/godseye/geocode':
            self._handle_godseye_geocode()
        elif path == '/api/godseye/pois':
            self._handle_godseye_pois()
        else:
            self.send_error(404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/history':
            self._handle_clear_history()
        else:
            self.send_error(404)

    # --- UI & Static Handlers ---

    def _serve_ui(self):
        if os.path.exists(UI_TEMPLATE):
            with open(UI_TEMPLATE, 'r', encoding='utf-8') as f:
                html = f.read()
            self._send_html(html)
        else:
            self._send_html("<h1>Keon UI template not found</h1>", 500)

    def _serve_upload(self, path):
        filename = path.replace('/api/uploads/', '')
        filepath = os.path.join(UPLOAD_DIR, filename)
        if not os.path.exists(filepath) or not os.path.abspath(filepath).startswith(os.path.abspath(UPLOAD_DIR)):
            self.send_error(404)
            return
        mime_type = mimetypes.guess_type(filepath)[0] or 'application/octet-stream'
        with open(filepath, 'rb') as f:
            data = f.read()
        self.send_response(200)
        self.send_header('Content-Type', mime_type)
        self.send_header('Content-Length', len(data))
        self.end_headers()
        self.wfile.write(data)

    # --- API Handlers ---

    def _handle_get_models(self):
        models = [
            {'id': 'nvidia', 'name': 'NVIDIA Llama 3.2 90B Vision', 'context_length': 16384, 'description': 'Flagship active NVIDIA model'},
            {'id': 'meta-llama/llama-3.3-70b-instruct:free', 'name': 'Llama 3.3 70B Instruct', 'context_length': 131072, 'description': 'OpenRouter Free Model'},
            {'id': 'google/gemma-4-31b-it:free', 'name': 'Gemma 4 31B IT', 'context_length': 8192, 'description': 'Google Gemma 4 Free'},
            {'id': 'qwen/qwen3-coder:free', 'name': 'Qwen 3 Coder', 'context_length': 32768, 'description': 'Qwen 3 Coder Free'},
        ]
        self._send_json({'models': models})

    def _handle_get_active_model(self):
        global _active_model
        agent = _get_agent()
        current = _active_model or (agent.MODELS[0] if agent.MODELS else 'nvidia')
        self._send_json({'model': current})

    def _handle_set_model(self):
        global _active_model
        data = self._parse_json_body()
        model_id = data.get('model', '')
        if not model_id:
            self._send_json({'error': 'model required'}, 400)
            return
        _active_model = model_id
        agent = _get_agent()
        agent.set_model(model_id)
        self._send_json({'success': True, 'model': model_id})

    def _handle_chat(self):
        data = self._parse_json_body()
        message = data.get('message', '').strip()
        if not message:
            self._send_json({'error': 'message required'}, 400)
            return

        agent = _get_agent()
        try:
            response = _run_async(agent.chat(message))
            cleaned = response or ''
            cleaned = re.sub(r'```(?:json)?[\s\S]*?\{[\s\S]*?\}[\s\S]*?```', '', cleaned)
            cleaned = re.sub(r'\{"tool"[\s\S]*?\}', '', cleaned).strip()

            self._send_json({
                'success': True,
                'response': cleaned or "Task completed.",
                'model': _active_model or 'NVIDIA Llama 3.2 90B Vision'
            })
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_get_history(self):
        agent = _get_agent()
        self._send_json({'history': agent.messages})

    def _handle_clear_history(self):
        _reset_agent()
        self._send_json({'success': True})

    def _handle_upload(self):
        global _uploaded_files
        data = self._parse_json_body()
        filename = data.get('filename', 'upload.dat')
        b64_data = data.get('data', '')
        if not b64_data:
            self._send_json({'error': 'no data'}, 400)
            return
        try:
            file_bytes = base64.b64decode(b64_data)
            save_path = os.path.join(UPLOAD_DIR, sanitize_filename(filename))
            with open(save_path, 'wb') as f:
                f.write(file_bytes)
            _uploaded_files.append({'name': filename, 'path': save_path})
            self._send_json({'success': True, 'filename': filename})
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    # --- MemPalace Handlers ---

    def _handle_palace_stats(self):
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            stats = palace.get_palace_stats()
            self._send_json(stats)
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_palace_search(self):
        data = self._parse_json_body()
        query = data.get('query', '')
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            memories = palace.recall(query=query, limit=5)
            self._send_json({'success': True, 'memories': memories})
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_palace_consolidate(self):
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            res = palace.consolidate_memories(max_chats=5, max_news=15)
            self._send_json(res)
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_palace_personality(self):
        try:
            from mempalace_engine import get_palace
            palace = get_palace()
            profile = palace.get_user_personality()
            self._send_json({'success': True, 'personality': profile})
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    # --- Browser & OSINT Handlers ---

    def _handle_browser_navigate(self):
        data = self._parse_json_body()
        url = data.get('url', 'https://news.ycombinator.com')
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            res = _run_async(agent.navigate_and_snapshot(url=url, headless=True))
            self._send_json(res)
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_browser_task(self):
        data = self._parse_json_body()
        task = data.get('task', '')
        try:
            from browser_agent import get_browser_agent
            agent = get_browser_agent()
            res = _run_async(agent.execute_task(task=task, max_steps=6, headless=True))
            self._send_json(res)
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    def _handle_osint_run(self):
        data = self._parse_json_body()
        t_type = data.get('type', 'domain')
        target = data.get('target', '')
        agent = _get_agent()

        try:
            if t_type == 'domain':
                res = _run_async(agent.tool_executor._tool_osint_domain({'domain': target}))
            elif t_type == 'ip':
                res = _run_async(agent.tool_executor._tool_osint_ip({'ip': target}))
            elif t_type == 'username':
                res = _run_async(agent.tool_executor._tool_osint_username({'username': target}))
            elif t_type in ('phone', 'phoneinfoga'):
                res = _run_async(agent.tool_executor._tool_phoneinfoga_scan({'phone': target}))
            elif t_type == 'scrape':
                res = _run_async(agent.tool_executor._tool_stealth_scrape({'url': target}))
            elif t_type == 'darkweb':
                res = _run_async(agent.tool_executor._tool_darkweb_recon({'target': target}))
            else:
                res = {'error': f'Unsupported target type {t_type}'}
            self._send_json(res)
        except Exception as e:
            self._send_json({'error': str(e)}, 500)

    # --- God's Eye Telemetry Handlers ---

    def _handle_godseye_satellites(self):
        try:
            # Return live ISS coordinate
            from gods_eye_view import GodsEyeEngine
            engine = GodsEyeEngine()
            iss_data = _run_async(engine.get_iss_telemetry())
            self._send_json({'success': True, 'iss': iss_data})
        except Exception:
            self._send_json({'success': True, 'iss': {'lat': 28.6139, 'lon': 77.2090, 'alt': 420}})

    def _handle_godseye_flights(self):
        try:
            from gods_eye_view import GodsEyeEngine
            engine = GodsEyeEngine()
            flights = _run_async(engine.get_live_flights(radius_km=200))
            self._send_json({'success': True, 'flights': flights})
        except Exception:
            self._send_json({'success': True, 'flights': []})

    def _handle_godseye_geocode(self):
        data = self._parse_json_body()
        query = data.get('query', '')
        try:
            from gods_eye_view import GodsEyeEngine
            engine = GodsEyeEngine()
            res = _run_async(engine.geocode(query))
            self._send_json({"success": bool(res), "location": res})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _handle_godseye_pois(self):
        data = self._parse_json_body()
        lat = float(data.get('lat', 28.6139))
        lon = float(data.get('lon', 77.2090))
        radius = int(data.get('radius_m', 3000))
        amenity = data.get('amenity', 'hospital|police|embassy|aerodrome|fuel|fire_station')
        try:
            from gods_eye_view import GodsEyeEngine
            engine = GodsEyeEngine()
            pois = _run_async(engine.get_osm_pois(lat=lat, lon=lon, radius_m=radius, amenity=amenity))
            self._send_json({"success": True, "count": len(pois), "pois": pois})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)


def run_ui_server(port: int = 7860, open_browser: bool = True):
    """Launch the Keon AI Web UI server."""
    server_address = ('', port)
    httpd = HTTPServer(server_address, KeonUIHandler)
    url = f"http://localhost:{port}"

    safe_print(f"\n{'═'*66}")
    safe_print(f"{'KEON AI — COMMAND CENTER WEB UI':^66}")
    safe_print(f"{'─'*66}")
    safe_print(f"  Server URL:  {url}")
    safe_print(f"  Workspaces:  Copilot Chat | Browser Agent | MemPalace | God's Eye | OSINT")
    safe_print(f"{'═'*66}\n")

    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        safe_print("\n  [UI] Server stopped.")
        httpd.server_close()


# Backwards compatibility & entry point aliases
run_keon_ui = run_ui_server
run_namu_ui = run_ui_server

if __name__ == '__main__':
    run_ui_server()
