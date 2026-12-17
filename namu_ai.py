"""
NAMU_AI.PY - Backwards compatibility bridge for Keon AI
Redirects to keon_ai.py
"""
from keon_ai import *
import keon_ai

if __name__ == "__main__":
    import asyncio
    asyncio.run(keon_ai.run_keon_ai_chat())
