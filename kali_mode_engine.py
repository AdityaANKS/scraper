"""
================================================================================
KALI_MODE_ENGINE.PY - Kali Linux WSL2 Subsystem & Windows Hybrid Bridge
================================================================================
Version: 1.0
Last Updated: 2026

Features:
  - Native execution of Linux commands inside WSL2 `kali-linux` or detected distros
  - ANSI escape code sanitization for clean terminal and Markdown output
  - Kali system info extraction (Kernel, IP addresses, memory, installed tools)
  - Windows Host Hybrid Bridge: Scans Wi-Fi networks, active connection profile,
    signal quality, and adapter IP configurations via PowerShell & Netsh
  - Global toggle state manager for /kalimode CLI switch
================================================================================
"""

import os
import re
import sys
import json
import time
import shutil
import subprocess
import logging
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("kali_mode_engine")

# ANSI color code stripping regex
ANSI_ESCAPE = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from terminal output."""
    if not text:
        return ""
    return ANSI_ESCAPE.sub('', text)


class KaliModeManager:
    """
    Subsystem manager for executing Linux commands inside Kali WSL2
    and bridging host-level Windows network/Wi-Fi diagnostics.
    """

    _instance: Optional['KaliModeManager'] = None
    _kali_enabled: bool = False
    _preferred_distro: str = "kali-linux"

    def __init__(self):
        self._installed_distros = self._detect_wsl_distros()
        if "kali-linux" not in [d.lower() for d in self._installed_distros]:
            if self._installed_distros:
                self._preferred_distro = self._installed_distros[0]
            else:
                self._preferred_distro = "kali-linux"

    @classmethod
    def get_instance(cls) -> 'KaliModeManager':
        if cls._instance is None:
            cls._instance = KaliModeManager()
        return cls._instance

    @property
    def is_enabled(self) -> bool:
        return self._kali_enabled

    def set_enabled(self, enabled: bool):
        self._kali_enabled = enabled

    def toggle(self) -> bool:
        self._kali_enabled = not self._kali_enabled
        return self._kali_enabled

    @property
    def preferred_distro(self) -> str:
        return self._preferred_distro

    def set_preferred_distro(self, distro_name: str):
        self._preferred_distro = distro_name.strip()

    def _detect_wsl_distros(self) -> List[str]:
        """Detect all installed WSL distributions."""
        distros = []
        try:
            res = subprocess.run(
                ["wsl.exe", "-l", "-q"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )
            raw = res.stdout.replace('\x00', '')
            for line in raw.splitlines():
                d = line.strip()
                if d:
                    distros.append(d)
        except Exception as e:
            logger.debug(f"WSL distro detection note: {e}")
        return distros

    def run_command(self, command: str, timeout: int = 30, distro: Optional[str] = None) -> Dict[str, Any]:
        """
        Execute a bash command inside WSL Kali Linux and capture output cleanly.
        """
        if not command.strip():
            return {"success": False, "error": "No command provided"}

        target_distro = distro or self._preferred_distro
        start_time = time.time()

        try:
            # Execute command inside WSL bash with non-interactive environment
            wsl_args = ["wsl.exe", "-d", target_distro, "bash", "-c", command]

            proc = subprocess.run(
                wsl_args,
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )

            stdout = strip_ansi(proc.stdout.replace('\x00', '')).strip()
            stderr = strip_ansi(proc.stderr.replace('\x00', '')).strip()
            elapsed = round(time.time() - start_time, 3)

            output_text = stdout or stderr or "(Command executed with no output)"

            return {
                "success": proc.returncode == 0,
                "exit_code": proc.returncode,
                "command": command,
                "distro": target_distro,
                "elapsed_seconds": elapsed,
                "stdout": stdout,
                "stderr": stderr,
                "output": output_text,
                "engine": "kali_wsl2"
            }

        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "error": f"Kali command timed out after {timeout}s",
                "command": command,
                "distro": target_distro,
                "engine": "kali_wsl2"
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "command": command,
                "distro": target_distro,
                "engine": "kali_wsl2"
            }

    def get_kali_system_info(self, distro: Optional[str] = None) -> Dict[str, Any]:
        """
        Gather system information, IP interfaces, and installed tools from Kali Linux.
        """
        target_distro = distro or self._preferred_distro

        # 1. Kernel and Release
        uname_res = self.run_command("uname -a", timeout=5, distro=target_distro)
        os_release_res = self.run_command("cat /etc/os-release | grep PRETTY_NAME", timeout=5, distro=target_distro)
        
        pretty_name = "Kali Linux (WSL2)"
        if os_release_res.get("success") and os_release_res.get("stdout"):
            m = re.search(r'PRETTY_NAME="([^"]+)"', os_release_res["stdout"])
            if m:
                pretty_name = m.group(1)

        # 2. IP Addresses inside WSL
        ip_res = self.run_command("ip -brief address || ifconfig", timeout=5, distro=target_distro)

        # 3. Memory & Uptime
        mem_res = self.run_command("free -h", timeout=5, distro=target_distro)
        uptime_res = self.run_command("uptime -p || uptime", timeout=5, distro=target_distro)

        # 4. Check Common Tools
        tool_check_cmd = "which nmap whois dig curl ping ip netstat traceroute python3 gcc git tcpdump wireshark tshark metasploit 2>/dev/null"
        tools_res = self.run_command(tool_check_cmd, timeout=5, distro=target_distro)
        installed_tools = []
        if tools_res.get("stdout"):
            installed_tools = [os.path.basename(p.strip()) for p in tools_res["stdout"].splitlines() if p.strip()]

        return {
            "success": True,
            "distro": target_distro,
            "os_name": pretty_name,
            "kernel": uname_res.get("stdout", ""),
            "ip_addresses": ip_res.get("stdout", ""),
            "memory": mem_res.get("stdout", ""),
            "uptime": uptime_res.get("stdout", ""),
            "installed_tools": installed_tools,
            "kali_mode_active": self._kali_enabled
        }

    def scan_wifi_and_host_network(self) -> Dict[str, Any]:
        """
        Scan Wi-Fi status, active network profile, adapter status, and IP config from Windows host.
        """
        start_time = time.time()
        results = {
            "success": True,
            "connected_profile": {},
            "wifi_adapter": {},
            "ip_config": {},
            "all_adapters": [],
            "message": "Windows Host Network Diagnostics Scanned"
        }

        # 1. Query Connected Profile via PowerShell
        ps_profile_cmd = "powershell -NoProfile -Command \"Get-NetConnectionProfile | Select-Object Name, InterfaceAlias, IPv4Connectivity, IPv6Connectivity, NetworkCategory | ConvertTo-Json -Compress\""
        try:
            proc = subprocess.run(ps_profile_cmd, shell=True, capture_output=True, text=True, timeout=8)
            if proc.returncode == 0 and proc.stdout.strip():
                try:
                    data = json.loads(proc.stdout.strip())
                    results["connected_profile"] = data if isinstance(data, list) else [data]
                except Exception:
                    results["connected_profile"] = proc.stdout.strip()
        except Exception as e:
            results["connected_profile_error"] = str(e)

        # 2. Query Wi-Fi Adapter Details
        ps_adapter_cmd = "powershell -NoProfile -Command \"Get-NetAdapter | Where-Object { $_.InterfaceAlias -like '*Wi-Fi*' -or $_.Name -like '*Wi-Fi*' } | Select-Object Name, InterfaceDescription, Status, LinkSpeed, MacAddress | ConvertTo-Json -Compress\""
        try:
            proc = subprocess.run(ps_adapter_cmd, shell=True, capture_output=True, text=True, timeout=8)
            if proc.returncode == 0 and proc.stdout.strip():
                try:
                    data = json.loads(proc.stdout.strip())
                    results["wifi_adapter"] = data if isinstance(data, list) else [data]
                except Exception:
                    results["wifi_adapter"] = proc.stdout.strip()
        except Exception as e:
            results["wifi_adapter_error"] = str(e)

        # 3. Query All Active IP Addresses and Gateways
        ps_ip_cmd = "powershell -NoProfile -Command \"Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -ne $null } | Select-Object InterfaceAlias, IPv4Address, IPv4DefaultGateway, DNSServer | ConvertTo-Json -Compress\""
        try:
            proc = subprocess.run(ps_ip_cmd, shell=True, capture_output=True, text=True, timeout=8)
            if proc.returncode == 0 and proc.stdout.strip():
                try:
                    data = json.loads(proc.stdout.strip())
                    results["ip_config"] = data if isinstance(data, list) else [data]
                except Exception:
                    results["ip_config"] = proc.stdout.strip()
        except Exception as e:
            results["ip_config_error"] = str(e)

        results["elapsed_seconds"] = round(time.time() - start_time, 3)
        return results


# Global singleton access
_kali_manager = KaliModeManager.get_instance()

def get_kali_manager() -> KaliModeManager:
    return KaliModeManager.get_instance()

def run_kali_command(command: str, timeout: int = 30, distro: Optional[str] = None) -> Dict[str, Any]:
    return get_kali_manager().run_command(command, timeout=timeout, distro=distro)

def get_kali_system_info(distro: Optional[str] = None) -> Dict[str, Any]:
    return get_kali_manager().get_kali_system_info(distro=distro)

def scan_wifi_networks() -> Dict[str, Any]:
    return get_kali_manager().scan_wifi_and_host_network()
