"""
NAMU_API.PY - Backwards compatibility bridge for Keon AI API
Redirects to keon_api.py
"""
from keon_api import *
import keon_api

if __name__ == "__main__":
    keon_api.run_server()
