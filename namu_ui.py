"""
NAMU_UI.PY - Backwards compatibility bridge for Keon AI Web UI
Redirects to keon_ui.py
"""
from keon_ui import *
import keon_ui

if __name__ == "__main__":
    keon_ui.run_keon_ui()
