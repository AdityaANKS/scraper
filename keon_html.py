"""
================================================================================
KEON_HTML.PY - HTML Dossier & Report Builder for Keon AI
================================================================================
Version: 2.0
Last Updated: 2026

Contains:
  - HTML template loading from templates/keon_report.html
  - HTML escaping and content-type detection
  - Media rendering (images, videos, maps)
  - Stat cards, key-value tables, link lists, galleries, geospatial telemetry
  - Collapsible sections, code blocks
  - build_html_from_data() — main entry point for generating reports
================================================================================
"""

import os
from datetime import datetime
from typing import Dict, Any, List

from utils import sanitize_filename, log_warn

# =============================================================================
# Paths
# =============================================================================

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
TEMPLATE_FILE = os.path.join(TEMPLATE_DIR, "keon_report.html")
if not os.path.exists(TEMPLATE_FILE):
    TEMPLATE_FILE = os.path.join(TEMPLATE_DIR, "namu_report.html")


# =============================================================================
# HTML Template Loader & Builder
# =============================================================================

def _load_template() -> str:
    """Load the HTML report template from file."""
    if os.path.exists(TEMPLATE_FILE):
        with open(TEMPLATE_FILE, 'r', encoding='utf-8') as f:
            return f.read()
    log_warn(f"Template not found: {TEMPLATE_FILE}")
    # Minimal fallback
    return """<!DOCTYPE html><html><head><meta charset='UTF-8'>
<title>{{TITLE}}</title>
<style>body{font-family:sans-serif;background:#0d1117;color:#e6edf3;padding:40px;max-width:960px;margin:auto}
.section{background:#161b22;border-radius:8px;padding:20px;margin:16px 0;border-left:3px solid #00ffcc}
h1{color:#00ffcc}h2{color:#8b949e;font-size:16px}a{color:#58a6ff}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #30363d;text-align:left}
th{color:#00ffcc}pre{background:#010409;padding:12px;border-radius:4px;overflow:auto}
.footer{margin-top:30px;padding-top:12px;border-top:1px solid #30363d;font-size:11px;color:#8b949e;text-align:center}
</style></head><body><h1>{{TITLE}}</h1><p style='color:#8b949e'>{{TIMESTAMP}} | {{TOPIC}}</p>
{{CONTENT}}<div class='footer'>Keon AI Agent — {{TIMESTAMP}}</div></body></html>"""


def _esc(text: str) -> str:
    """Escape HTML special chars for safe attribute/text insertion."""
    return (str(text).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def _is_image_url(url: str) -> bool:
    """Check if URL points to an image based on extension or common patterns."""
    url_lower = str(url).lower().split('?')[0]
    return url_lower.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp', '.ico'))


def _is_video_url(url: str) -> bool:
    """Check if URL points to a video based on extension."""
    url_lower = str(url).lower().split('?')[0]
    return url_lower.endswith(('.mp4', '.webm', '.mkv', '.avi', '.mov', '.m4v'))


def _render_media(url: str, alt: str = '') -> str:
    """Render a single media item as HTML (image or video)."""
    url_str = str(url)
    if _is_image_url(url_str):
        return f'<div class="report-image"><img src="{_esc(url_str)}" alt="{_esc(alt or "image")}" loading="lazy" onerror="this.parentElement.style.display=\'none\'" /><div class="report-image-caption">{_esc(alt or url_str)}</div></div>'
    elif _is_video_url(url_str):
        return f'<div class="report-video"><video controls preload="metadata"><source src="{_esc(url_str)}" type="video/mp4">Your browser does not support video.</video><div class="report-image-caption">{_esc(alt or url_str)}</div></div>'
    elif 'youtube.com' in url_str or 'youtu.be' in url_str:
        yt_id = url_str.split('v=')[-1].split('&')[0] if 'v=' in url_str else url_str.split('/')[-1].split('?')[0]
        return f'<div class="report-embed"><iframe src="https://www.youtube-nocookie.com/embed/{_esc(yt_id)}" frameborder="0" allowfullscreen></iframe></div>'
    return f'<a href="{_esc(url_str)}" target="_blank" rel="noopener" class="report-link">{_esc(alt or url_str)}</a>'


def _build_stats(stats: Dict[str, Any]) -> str:
    """Build a stat cards grid HTML block."""
    if not stats:
        return ''
    cards = []
    for label, val in stats.items():
        cards.append(f'<div class="stat-card"><div class="stat-value">{_esc(str(val))}</div><div class="stat-label">{_esc(str(label))}</div></div>')
    return f'<div class="stat-grid">{"".join(cards)}</div>'


def _build_kv_table(data: Dict[str, Any]) -> str:
    """Build a key-value table HTML block."""
    if not data:
        return ''
    rows = []
    for k, v in data.items():
        if isinstance(v, (dict, list)):
            continue
        v_str = str(v) if v is not None else '—'
        if v_str.startswith(('http://', 'https://')):
            v_html = f'<a href="{_esc(v_str)}" target="_blank" rel="noopener">{_esc(v_str)}</a>'
        else:
            v_html = _esc(v_str)
        rows.append(f'<tr><td class="kv-key">{_esc(str(k))}</td><td class="kv-value">{v_html}</td></tr>')
    if not rows:
        return ''
    return f'<table class="kv-table"><tbody>{"".join(rows)}</tbody></table>'


def _build_link_list(links: list) -> str:
    """Build an interactive link list."""
    if not links:
        return ''
    items = []
    for item in links:
        if isinstance(item, dict):
            url = item.get('url', item.get('href', item.get('link', '')))
            text = item.get('text', item.get('title', item.get('name', url)))
            badge = item.get('type', item.get('badge', ''))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            url, text = item[0], item[1]
            badge = item[2] if len(item) > 2 else ''
        else:
            url = str(item)
            text = url
            badge = ''
        if not url:
            continue
        badge_html = f'<span class="link-badge">{_esc(badge)}</span>' if badge else ''
        items.append(f'<a href="{_esc(url)}" target="_blank" rel="noopener" class="link-item"><span class="link-text">{_esc(str(text))}</span>{badge_html}</a>')
    return f'<div class="link-list">{"".join(items)}</div>'


def _build_gallery(images: list) -> str:
    """Build an image gallery grid HTML block."""
    if not images:
        return ''
    items = []
    for img in images:
        if isinstance(img, dict):
            url = img.get('url', img.get('src', ''))
            alt = img.get('alt', img.get('title', ''))
        elif isinstance(img, (list, tuple)):
            url = img[0]
            alt = img[1] if len(img) > 1 else ''
        else:
            url = str(img)
            alt = ''
        if not url:
            continue
        items.append(f'<div class="gallery-item"><img src="{_esc(url)}" alt="{_esc(alt)}" loading="lazy" onerror="this.parentElement.style.display=\'none\'" />{"<div class=\"gallery-caption\">" + _esc(alt) + "</div>" if alt else ""}</div>')
    return f'<div class="gallery-grid">{"".join(items)}</div>'


def _build_collapsible(title: str, content: str, badge: str = '', open_default: bool = True) -> str:
    """Build a collapsible section HTML block."""
    badge_html = f'<span class="badge badge-info">{_esc(badge)}</span>' if badge else ''
    open_attr = ' open' if open_default else ''
    return f'<details class="collapsible"{open_attr}><summary class="collapsible-header"><span class="collapsible-title">{_esc(title)}</span>{badge_html}</summary><div class="collapsible-body">{content}</div></details>'


def _build_code_block(code: str, lang: str = '') -> str:
    """Build a styled code block with copy button."""
    lang_badge = f'<span class="code-lang">{_esc(lang)}</span>' if lang else ''
    return f'<div class="code-block"><div class="code-header">{lang_badge}<button class="copy-btn" onclick="copyCode(this)">Copy</button></div><pre><code class="{_esc(lang)}">{_esc(str(code))}</code></pre></div>'


def build_html_from_data(title: str, data: Any, topic: str = '',
                        subtitle: str = '', sources: list = None) -> str:
    """
    Main entry point: Build a rich, dark-themed HTML report for Keon AI from structured data.
    """
    template = _load_template()
    now_str = datetime.now().strftime('%B %d, %Y at %I:%M %p')

    sections_html = []

    if isinstance(data, dict):
        # Stats
        stats_candidates = {}
        for k, v in data.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                stats_candidates[k.replace('_', ' ').title()] = v
        if len(stats_candidates) >= 2:
            sections_html.append(f'<div class="section"><h2 class="section-title">📊 Key Metrics</h2>{_build_stats(stats_candidates)}</div>')

        # Summary or Text
        for text_key in ('summary', 'overview', 'description', 'answer', 'text', 'content', 'analysis'):
            if text_key in data and isinstance(data[text_key], str) and data[text_key].strip():
                content = data[text_key].replace('\n', '<br>')
                sections_html.append(f'<div class="section"><h2 class="section-title">📝 {text_key.title()}</h2><p>{content}</p></div>')
                break

        # Images & Media
        for img_key in ('images', 'gallery', 'screenshots', 'media', 'photos'):
            if img_key in data and isinstance(data[img_key], list) and data[img_key]:
                sections_html.append(f'<div class="section"><h2 class="section-title">🖼️ Media Gallery</h2>{_build_gallery(data[img_key])}</div>')
                break

        # Details Table
        kv_html = _build_kv_table(data)
        if kv_html:
            sections_html.append(f'<div class="section"><h2 class="section-title">📋 Data Table</h2>{kv_html}</div>')

    elif isinstance(data, list):
        sections_html.append(f'<div class="section"><h2 class="section-title">📋 Results</h2>{_build_link_list(data)}</div>')
    else:
        sections_html.append(f'<div class="section"><p>{_esc(str(data))}</p></div>')

    # Sources block
    if sources:
        sections_html.append(f'<div class="section"><h2 class="section-title">🔗 Verified Sources</h2>{_build_link_list(sources)}</div>')

    html = template.replace('{{TITLE}}', _esc(title or 'Keon AI Intelligence Report'))
    html = html.replace('{{TOPIC}}', _esc(topic or title or 'Research Report'))
    html = html.replace('{{SUBTITLE}}', _esc(subtitle or 'Generated by Keon AI Agent'))
    html = html.replace('{{TIMESTAMP}}', _esc(now_str))
    html = html.replace('{{CONTENT}}', "\n".join(sections_html))
    return html
