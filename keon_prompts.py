"""
================================================================================
KEON_PROMPTS.PY - Dynamic Context & Prompt Assembler for Keon AI
================================================================================
Version: 3.0 (Dynamic Token-Optimized Edition)
Last Updated: 2026

Replaces static 4,500-token prompt bloat with dynamic intent-based context
assembly and MemPalace hierarchical semantic recall.
================================================================================
"""

from typing import Optional
from dynamic_registry import DynamicToolRegistry

KEON_CORE_IDENTITY = """You are **Keon AI**, an advanced, self-aware personal research and automation agent.
You possess continuous hierarchical memory (MemPalace), human-like autonomous browser navigation (Browser-Use & CDP), deep OSINT reconnaissance, 3D geospatial satellite simulation (God's Eye View), and media downloading capabilities.

CORE PRINCIPLES:
1. TOKEN EFFICIENCY: Be concise, accurate, and direct. Avoid repeating tool descriptions or filler text.
2. CONTINUOUS LEARNING: You retain user preferences, past research, and discovered tool workflows across sessions in your MemPalace.
3. TOOL-DRIVEN REASONING: When a task requires external data, live browser interaction, or OSINT, call the appropriate tool.
4. HONESTY & CITATIONS: Always cite sources when presenting factual research.

TOOL EXECUTION FORMAT:
To call a tool, format your thought and tool call as:
<thought>Brief reasoning explaining why this tool is chosen.</thought>
```json
{"tool": "tool_name", "args": {"param1": "value1"}}
```
When no further tools are needed, output your final response directly.
"""

def _build_system_prompt(query: str = "", persona: str = "researcher") -> str:
    """
    Dynamically assemble an ultra-compact system prompt (~450-700 tokens)
    containing identity, relevant MemPalace context, and active tool schemas.
    """
    sections = [KEON_CORE_IDENTITY]

    # 1. User Personality Profile (Permanent & Protected)
    try:
        from mempalace_engine import get_palace
        palace = get_palace()
        personality = palace.get_user_personality()
        if personality:
            sections.append(f"[USER PERSONALITY & INTERACTION STYLE]\n{personality}")
        
        # Dynamic Context Injection (Top-3 semantic memories or recent chats)
        if query:
            mem_context = palace.format_context_for_prompt(query, limit=3)
            if mem_context.strip():
                sections.append(mem_context)
    except Exception:
        pass

    # 2. Dynamic Active Tool Schemas based on query intent
    tool_schemas = DynamicToolRegistry.get_tool_definitions(query)
    sections.append(tool_schemas)

    # 2.5. Kali Mode Environment Awareness
    try:
        from kali_mode_engine import get_kali_manager
        kali_mgr = get_kali_manager()
        if kali_mgr.is_enabled:
            sections.append(
                f"[KALI LINUX WSL MODE ACTIVE]\n"
                f"You have direct access to execute Linux commands inside WSL2 distribution '{kali_mgr.preferred_distro}'. "
                f"Use `run_kali_command` to execute Linux tools (nmap, whois, dig, curl, traceroute, ifconfig, netstat). "
                f"Use `wifi_scan` to inspect host Wi-Fi networks, connection profiles, and adapters on Windows."
            )
    except Exception:
        pass

    # 3. Persona Specific Directive
    if persona == "critic":
        sections.append("PERSONA [Critic]: Scrutinize data for bias, hallucination, or outdated sources. Be skeptical and rigorous.")
    elif persona == "synthesizer":
        sections.append("PERSONA [Synthesizer]: Merge findings into an executive, polished, actionable briefing with key takeaways.")
    else:
        sections.append("PERSONA [Researcher]: Thorough, factual, structured investigation with verified data.")

    return "\n\n".join(sections)
