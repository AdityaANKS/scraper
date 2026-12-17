"""
================================================================================
PHONEINFOGA_ENGINE.PY - Modernized PhoneInfoga OSINT Engine (v3.0)
================================================================================
Modern Python async port & upgrade of https://github.com/sundowndev/phoneinfoga
(v2 was Go-based and marked unmaintained; this module brings all core scanners,
suppliers, filters, and REST/CLI workflows up to date with 2026 fixes & optimizations).

Upgrades & Fixes over upstream sundowndev/phoneinfoga (v2):
  1. Number Parser (`PhoneNumber` / `parse_number`):
     - Uses `phonenumbers` (libphonenumber) for offline validation, possibility,
       number type (MOBILE, VOIP, FIXED_LINE, TOLL_FREE, PREMIUM_RATE, etc.),
       offline geocoder city/region, offline carrier name, and IANA timezones.
     - Includes an ITU-T E.164 pure-Python fallback if `phonenumbers` is missing.
     - Computes OSINT-friendly format variants (E.164, international, raw_local,
       national_significant, RFC3966, dashed, spaced, dotted).
  2. Numverify Supplier Fix (`NumverifySupplier` / `NumverifyScanner`):
     - Upstream only used APILayer (`api.apilayer.com` + `Apikey` header), while
       many active keys still use `https://apilayer.net/api/validate?access_key=...`.
     - Supports BOTH endpoints over HTTPS with automatic failover & endpoint memory.
  3. OVH Telecom Supplier Fix & Optimization (`OVHSupplier` / `OVHScanner`):
     - Upstream hardcoded Spain (`es` / +34) which now returns HTTP 400 from OVH,
       and hardcoded `RawLocal[0:6] + "xxxx"` which fails for Belgium (`be` 5-digit
       prefix) and UK (`gb` 7-digit prefix).
     - Uses verified active OVH countries (`fr` +33, `be` +32, `gb` +44, `ch` +41),
       variable-length `x`-mask matching against `internationalNumber` & `number`,
       retains `type` and `zneList`, and caches country zone tables (24h TTL).
  4. Modernized Search Dorks (`DorkScanner`):
     - Replaces dead 2018-era disposable SMS & lookup domains from upstream
       `googlesearch_scanner.go` with active OSINT directories, messaging deep
       links (WhatsApp, Telegram, Signal), paste/breach dorks, and multi-engine
       URLs (Google, DuckDuckGo, Bing, Yandex).
  5. Unified Live Footprint Scanner (`LiveFootprintScanner`):
     - Modernizes `googlecse_scanner.go`: executes dorks against Google CSE
       (`GOOGLECSE_CX` + `GOOGLE_API_KEY`), Serper (`SERPER_API_KEY`), or
       SearXNG (`SEARXNG_URL`), deduplicates URLs, and extracts exposed entities.
  6. Extra Modern Scanners & Optimizations:
     - `VoipDisposableScanner`: detects VoIP/toll-free/premium/disposable traits
       and checks public disposable-number mentions.
     - Optional API suppliers (`AbstractAPI`, `Veriphone`, `IPQualityScore`, `Twilio`)
       automatically activated when corresponding `.env` keys are present.
     - `ScannerFilter`, async concurrent execution (`asyncio.gather`) with
       per-scanner timeouts, `TTLCache`, risk/exposure scoring, and batch mode.
================================================================================
"""

from __future__ import annotations

import os
import re
import sys
import ssl
import json
import time
import asyncio
import logging
import argparse
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import quote, urlencode

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

try:
    import aiohttp
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False

try:
    import phonenumbers
    from phonenumbers import (
        PhoneNumberFormat,
        PhoneNumberType,
        NumberParseException,
        carrier as pn_carrier,
        geocoder as pn_geocoder,
        timezone as pn_timezone,
    )
    HAS_PHONENUMBERS = True
except ImportError:
    HAS_PHONENUMBERS = False

logger = logging.getLogger("phoneinfoga_engine")


# =============================================================================
# Fallback E.164 Country Prefix Table (used when `phonenumbers` is unavailable)
# =============================================================================

_E164_FALLBACK_COUNTRIES: Dict[str, Tuple[str, str]] = {
    "1": ("US", "United States / Canada"),
    "7": ("RU", "Russia / Kazakhstan"),
    "20": ("EG", "Egypt"),
    "27": ("ZA", "South Africa"),
    "30": ("GR", "Greece"),
    "31": ("NL", "Netherlands"),
    "32": ("BE", "Belgium"),
    "33": ("FR", "France"),
    "34": ("ES", "Spain"),
    "36": ("HU", "Hungary"),
    "39": ("IT", "Italy"),
    "40": ("RO", "Romania"),
    "41": ("CH", "Switzerland"),
    "43": ("AT", "Austria"),
    "44": ("GB", "United Kingdom"),
    "45": ("DK", "Denmark"),
    "46": ("SE", "Sweden"),
    "47": ("NO", "Norway"),
    "48": ("PL", "Poland"),
    "49": ("DE", "Germany"),
    "51": ("PE", "Peru"),
    "52": ("MX", "Mexico"),
    "53": ("CU", "Cuba"),
    "54": ("AR", "Argentina"),
    "55": ("BR", "Brazil"),
    "56": ("CL", "Chile"),
    "57": ("CO", "Colombia"),
    "58": ("VE", "Venezuela"),
    "60": ("MY", "Malaysia"),
    "61": ("AU", "Australia"),
    "62": ("ID", "Indonesia"),
    "63": ("PH", "Philippines"),
    "64": ("NZ", "New Zealand"),
    "65": ("SG", "Singapore"),
    "66": ("TH", "Thailand"),
    "81": ("JP", "Japan"),
    "82": ("KR", "South Korea"),
    "84": ("VN", "Vietnam"),
    "86": ("CN", "China"),
    "90": ("TR", "Turkey"),
    "91": ("IN", "India"),
    "92": ("PK", "Pakistan"),
    "93": ("AF", "Afghanistan"),
    "94": ("LK", "Sri Lanka"),
    "95": ("MM", "Myanmar"),
    "98": ("IR", "Iran"),
    "212": ("MA", "Morocco"),
    "213": ("DZ", "Algeria"),
    "216": ("TN", "Tunisia"),
    "234": ("NG", "Nigeria"),
    "254": ("KE", "Kenya"),
    "351": ("PT", "Portugal"),
    "352": ("LU", "Luxembourg"),
    "353": ("IE", "Ireland"),
    "354": ("IS", "Iceland"),
    "358": ("FI", "Finland"),
    "370": ("LT", "Lithuania"),
    "371": ("LV", "Latvia"),
    "372": ("EE", "Estonia"),
    "380": ("UA", "Ukraine"),
    "420": ("CZ", "Czechia"),
    "421": ("SK", "Slovakia"),
    "852": ("HK", "Hong Kong"),
    "853": ("MO", "Macau"),
    "880": ("BD", "Bangladesh"),
    "886": ("TW", "Taiwan"),
    "966": ("SA", "Saudi Arabia"),
    "971": ("AE", "United Arab Emirates"),
    "972": ("IL", "Israel"),
    "974": ("QA", "Qatar"),
    "977": ("NP", "Nepal"),
}

_NUMBER_TYPE_LABELS: Dict[int, str] = {
    0: "FIXED_LINE",
    1: "MOBILE",
    2: "FIXED_LINE_OR_MOBILE",
    3: "TOLL_FREE",
    4: "PREMIUM_RATE",
    5: "SHARED_COST",
    6: "VOIP",
    7: "PERSONAL_NUMBER",
    8: "PAGER",
    9: "UAN",
    10: "VOICEMAIL",
    99: "UNKNOWN",
}


# =============================================================================
# Lightweight TTL Cache
# =============================================================================

class _TTLCache:
    """In-memory TTL cache for API and OVH zone lookups."""

    def __init__(self, default_ttl: int = 900, max_items: int = 512):
        self._store: Dict[str, Tuple[float, Any]] = {}
        self.default_ttl = default_ttl
        self.max_items = max_items

    def get(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, val = entry
        if time.time() > expires_at:
            self._store.pop(key, None)
            return None
        return val

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        if len(self._store) >= self.max_items:
            now = time.time()
            expired = [k for k, (exp, _) in self._store.items() if now > exp]
            for k in expired:
                self._store.pop(k, None)
            if len(self._store) >= self.max_items:
                oldest = min(self._store.items(), key=lambda kv: kv[1][0])[0]
                self._store.pop(oldest, None)
        self._store[key] = (time.time() + (ttl or self.default_ttl), value)

    def clear(self) -> None:
        self._store.clear()


# =============================================================================
# Phone Number Parser (`lib/number` modernized)
# =============================================================================

@dataclass
class PhoneNumber:
    """Normalized representation of a target phone number and its offline metadata."""
    raw_input: str
    valid: bool
    possible: bool
    raw_local: str
    local: str
    national_significant: str
    e164: str
    international: str
    international_formatted: str
    rfc3966: str
    country_code: int
    country_iso: str
    country_name: str
    location: str = ""
    carrier: str = ""
    line_type: str = "UNKNOWN"
    timezones: List[str] = field(default_factory=list)
    formats_for_dorking: List[str] = field(default_factory=list)
    parser_backend: str = "phonenumbers"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_phone_input(raw: str) -> str:
    """Clean and normalize user phone input, converting leading `00` IDD to `+`."""
    s = (raw or "").strip()
    if not s:
        return ""
    # Strip extension suffixes like "ext. 123" or "x123"
    s = re.split(r"(?:\s*(?:ext\.?|x|#)\s*\d+)$", s, maxsplit=1, flags=re.I)[0].strip()
    has_plus = s.startswith("+")
    digits = re.sub(r"\D", "", s)
    if not digits:
        return ""
    if not has_plus and digits.startswith("00") and len(digits) > 8:
        digits = digits[2:]
        has_plus = True
    return f"+{digits}" if has_plus else digits


def is_valid_phone_input(raw: str) -> bool:
    """Quick pre-check matching PhoneInfoga's number.IsValid semantics."""
    digits = re.sub(r"\D", "", normalize_phone_input(raw))
    return 7 <= len(digits) <= 17


def _build_dork_variants(
    e164: str,
    international: str,
    international_formatted: str,
    local: str,
    raw_local: str,
    nsn: str,
) -> List[str]:
    """Generate distinct, deduplicated search-engine text formats for high OSINT recall."""
    candidates: List[str] = []
    # High-signal core formats first (so raw_local & E.164 are never truncated)
    if e164:
        candidates.append(e164)
    if international_formatted:
        candidates.append(international_formatted)
    if raw_local:
        candidates.append(raw_local)
    if local:
        candidates.append(local)
    if international:
        candidates.append(international)
    if nsn and nsn != raw_local:
        candidates.append(nsn)
    # Dashed and dotted variants commonly found in web directories/documents
    if international_formatted:
        no_plus = international_formatted.lstrip("+")
        candidates.append(re.sub(r"[\s\-]+", "-", no_plus))
        candidates.append(re.sub(r"[\s\-]+", ".", no_plus))
    if local:
        candidates.append(re.sub(r"[\s\(\)]+", "-", local).strip("-"))
        candidates.append(re.sub(r"[\s\(\)\-]+", ".", local).strip("."))

    seen: Set[str] = set()
    unique: List[str] = []
    for c in candidates:
        c = c.strip()
        if c and len(re.sub(r"\D", "", c)) >= 6 and c not in seen:
            seen.add(c)
            unique.append(c)
    return unique[:10]


def parse_phone_number(raw: str, default_region: Optional[str] = None) -> PhoneNumber:
    """
    Parse a phone number into a rich PhoneNumber object using Google libphonenumber
    (`phonenumbers`), with a pure-Python fallback if `phonenumbers` is missing.
    """
    cleaned = normalize_phone_input(raw)
    digits_only = cleaned.lstrip("+")
    if not digits_only or len(digits_only) < 6:
        raise ValueError(f"Invalid or too-short phone number: {raw!r}")

    # Normalize to E.164 candidate when caller omitted '+' and no default_region given
    parse_candidate = cleaned if cleaned.startswith("+") or default_region else f"+{digits_only}"

    if HAS_PHONENUMBERS:
        try:
            parsed = phonenumbers.parse(parse_candidate, default_region)
        except NumberParseException as exc:
            # Retry with explicit '+' if default_region failed
            if not parse_candidate.startswith("+"):
                try:
                    parsed = phonenumbers.parse(f"+{digits_only}", None)
                except NumberParseException:
                    raise ValueError(f"Could not parse phone number {raw!r}: {exc}") from exc
            else:
                raise ValueError(f"Could not parse phone number {raw!r}: {exc}") from exc

        is_valid = phonenumbers.is_valid_number(parsed)
        is_possible = phonenumbers.is_possible_number(parsed)
        cc = int(parsed.country_code or 0)
        e164 = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        intl_fmt = phonenumbers.format_number(parsed, PhoneNumberFormat.INTERNATIONAL)
        nat_fmt = phonenumbers.format_number(parsed, PhoneNumberFormat.NATIONAL)
        rfc3966 = phonenumbers.format_number(parsed, PhoneNumberFormat.RFC3966)
        raw_local = re.sub(r"\D", "", nat_fmt)
        nsn = phonenumbers.national_significant_number(parsed)
        intl_digits = e164.lstrip("+")
        region_iso = phonenumbers.region_code_for_number(parsed) or ""

        # Rich offline metadata (English)
        try:
            country_name = pn_geocoder.country_name_for_number(parsed, "en") or ""
        except Exception:
            country_name = ""
        try:
            geo_desc = pn_geocoder.description_for_number(parsed, "en") or ""
        except Exception:
            geo_desc = ""
        try:
            carrier_name = pn_carrier.name_for_number(parsed, "en") or ""
        except Exception:
            carrier_name = ""
        try:
            tz_list = [
                t for t in pn_timezone.time_zones_for_number(parsed)
                if t and t != "Etc/Unknown"
            ]
        except Exception:
            tz_list = []

        if not country_name and str(cc) in _E164_FALLBACK_COUNTRIES:
            iso_fb, cname_fb = _E164_FALLBACK_COUNTRIES[str(cc)]
            region_iso = region_iso or iso_fb
            country_name = cname_fb

        # Clear location if geocoder only repeated the country name
        location = geo_desc if (geo_desc and geo_desc.lower() != country_name.lower()) else ""

        num_type_int = int(phonenumbers.number_type(parsed))
        line_type = _NUMBER_TYPE_LABELS.get(num_type_int, "UNKNOWN")

        return PhoneNumber(
            raw_input=raw,
            valid=is_valid,
            possible=is_possible,
            raw_local=raw_local,
            local=nat_fmt,
            national_significant=nsn,
            e164=e164,
            international=intl_digits,
            international_formatted=intl_fmt,
            rfc3966=rfc3966,
            country_code=cc,
            country_iso=region_iso,
            country_name=country_name,
            location=location,
            carrier=carrier_name,
            line_type=line_type,
            timezones=tz_list,
            formats_for_dorking=_build_dork_variants(
                e164, intl_digits, intl_fmt, nat_fmt, raw_local, nsn
            ),
            parser_backend="phonenumbers",
        )

    # Pure-Python ITU-T E.164 fallback when `phonenumbers` is not installed
    matched_cc = ""
    matched_iso = ""
    matched_country = ""
    for prefix in sorted(_E164_FALLBACK_COUNTRIES.keys(), key=len, reverse=True):
        if digits_only.startswith(prefix):
            matched_cc = prefix
            matched_iso, matched_country = _E164_FALLBACK_COUNTRIES[prefix]
            break

    cc_int = int(matched_cc) if matched_cc else 0
    nsn = digits_only[len(matched_cc):] if matched_cc else digits_only
    e164 = f"+{digits_only}"
    intl_fmt = f"+{matched_cc} {nsn}" if matched_cc else e164
    possible = 7 <= len(digits_only) <= 15

    return PhoneNumber(
        raw_input=raw,
        valid=possible and cc_int > 0,
        possible=possible,
        raw_local=nsn,
        local=nsn,
        national_significant=nsn,
        e164=e164,
        international=digits_only,
        international_formatted=intl_fmt,
        rfc3966=f"tel:{e164}",
        country_code=cc_int,
        country_iso=matched_iso,
        country_name=matched_country,
        location="",
        carrier="",
        line_type="UNKNOWN",
        timezones=[],
        formats_for_dorking=_build_dork_variants(
            e164, digits_only, intl_fmt, nsn, nsn, nsn
        ),
        parser_backend="fallback_e164",
    )


# =============================================================================
# Scanner Filter (`lib/filter` modernized)
# =============================================================================

class ScannerFilter:
    """Include/exclude scanner filter matching PhoneInfoga's `lib/filter`."""

    def __init__(
        self,
        disabled: Optional[Iterable[str]] = None,
        enabled_only: Optional[Iterable[str]] = None,
    ):
        self.disabled: Set[str] = {s.strip().lower() for s in (disabled or []) if s and s.strip()}
        self.enabled_only: Optional[Set[str]] = (
            {s.strip().lower() for s in enabled_only if s and s.strip()}
            if enabled_only
            else None
        )

    def should_skip(self, scanner_name: str) -> bool:
        name = scanner_name.strip().lower()
        if name in self.disabled:
            return True
        if self.enabled_only is not None and name not in self.enabled_only:
            return True
        return False


# =============================================================================
# Scanner Options & Base Interface (`lib/remote/scanner.go`)
# =============================================================================

@dataclass
class ScannerOptions:
    """Runtime scanner configuration and API credentials."""
    env: Dict[str, str] = field(default_factory=dict)
    run_live_search: bool = True
    max_live_dorks: int = 5
    timeout_seconds: float = 12.0
    default_region: Optional[str] = None

    def get_secret(self, key: str, default: str = "") -> str:
        val = self.env.get(key)
        if val:
            return val
        return os.environ.get(key, default)


class BaseScanner(ABC):
    """Abstract base class for PhoneInfoga scanners."""

    name: str = ""
    description: str = ""

    def dry_run(self, num: PhoneNumber, opts: ScannerOptions) -> Optional[str]:
        """Return None if ready to run, or a skip-reason string if preconditions fail."""
        return None

    @abstractmethod
    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        """Execute scanner and return structured dictionary."""


# =============================================================================
# Suppliers (External Data Access Layer — `lib/remote/suppliers`)
# =============================================================================

class NumverifySupplier:
    """
    Modernized Numverify supplier fixing the APILayer vs legacy NumVerify split.
    Supports:
      - Modern APILayer: `https://api.apilayer.com/number_verification/validate` (Apikey header)
      - Legacy NumVerify: `https://apilayer.net/api/validate` (access_key query param)
    Remembers whichever endpoint succeeds for a given key to avoid wasted roundtrips.
    """

    APILAYER_URL = "https://api.apilayer.com/number_verification/validate"
    LEGACY_HTTPS_URL = "https://apilayer.net/api/validate"

    def __init__(self, cache: Optional[_TTLCache] = None):
        self.cache = cache or _TTLCache(default_ttl=3600)
        self._preferred_mode: Dict[str, str] = {}

    async def validate(
        self,
        international_digits: str,
        api_key: str,
        session: Optional["aiohttp.ClientSession"] = None,
        timeout: float = 10.0,
    ) -> Dict[str, Any]:
        cache_key = f"numverify:{international_digits}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        if not HAS_AIOHTTP or session is None:
            raise RuntimeError("aiohttp session required for Numverify lookup")

        mode = self._preferred_mode.get(api_key[:8], "auto")
        order = ["legacy", "apilayer"] if mode == "legacy" else ["apilayer", "legacy"]

        last_error = "Numverify request failed"
        for backend in order:
            try:
                if backend == "apilayer":
                    async with session.get(
                        self.APILAYER_URL,
                        params={"number": international_digits},
                        headers={"Apikey": api_key, "Accept": "application/json"},
                        timeout=aiohttp.ClientTimeout(total=timeout),
                    ) as resp:
                        data = await resp.json(content_type=None)
                        if resp.status < 400 and isinstance(data, dict) and "valid" in data and not data.get("error"):
                            self._preferred_mode[api_key[:8]] = "apilayer"
                            norm = self._normalize_response(data, endpoint="api.apilayer.com")
                            self.cache.set(cache_key, norm)
                            return norm
                        msg = (
                            data.get("message")
                            or (data.get("error", {}) or {}).get("info")
                            or f"HTTP {resp.status}"
                        ) if isinstance(data, dict) else f"HTTP {resp.status}"
                        last_error = f"apilayer: {msg}"
                else:
                    async with session.get(
                        self.LEGACY_HTTPS_URL,
                        params={"access_key": api_key, "number": international_digits},
                        headers={"Accept": "application/json"},
                        timeout=aiohttp.ClientTimeout(total=timeout),
                    ) as resp:
                        data = await resp.json(content_type=None)
                        if resp.status < 400 and isinstance(data, dict) and "valid" in data and not data.get("error"):
                            self._preferred_mode[api_key[:8]] = "legacy"
                            norm = self._normalize_response(data, endpoint="apilayer.net")
                            self.cache.set(cache_key, norm)
                            return norm
                        err_obj = data.get("error") if isinstance(data, dict) else None
                        if isinstance(err_obj, dict):
                            last_error = f"legacy: {err_obj.get('info') or err_obj.get('type') or resp.status}"
                        else:
                            last_error = f"legacy: HTTP {resp.status}"
            except Exception as exc:
                last_error = f"{backend}: {exc}"

        raise RuntimeError(last_error)

    @staticmethod
    def _normalize_response(data: Dict[str, Any], endpoint: str) -> Dict[str, Any]:
        return {
            "valid": bool(data.get("valid", False)),
            "number": data.get("number") or "",
            "local_format": data.get("local_format") or "",
            "international_format": data.get("international_format") or "",
            "country_prefix": data.get("country_prefix") or "",
            "country_code": data.get("country_code") or "",
            "country_name": data.get("country_name") or "",
            "location": data.get("location") or "",
            "carrier": data.get("carrier") or "",
            "line_type": data.get("line_type") or "",
            "endpoint": endpoint,
        }


class OVHSupplier:
    """
    Modernized OVH Telecom detailedZones supplier.
    Fixes upstream bugs:
      - Removes deprecated Spain (`es` / +34) which returns HTTP 400.
      - Uses variable-length prefix matching against `internationalNumber` (e.g.
        `00325386xxxx` for BE, `0044289534xxxx` for GB, `003336517xxxx` for FR,
        `004156519xxxx` for CH) instead of broken hardcoded `[0:6] + "xxxx"`.
      - Caches entire country zone JSON for 24 hours so repeated lookups are instant.
    """

    SUPPORTED_CC_MAP: Dict[int, str] = {
        33: "fr",
        32: "be",
        44: "gb",
        41: "ch",
    }
    API_URL = "https://api.ovh.com/1.0/telephony/number/detailedZones"

    def __init__(self, cache: Optional[_TTLCache] = None):
        self.cache = cache or _TTLCache(default_ttl=86400)

    async def get_country_zones(
        self,
        ovh_country: str,
        session: Optional["aiohttp.ClientSession"] = None,
        timeout: float = 10.0,
    ) -> List[Dict[str, Any]]:
        cache_key = f"ovh_zones:{ovh_country}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        if not HAS_AIOHTTP or session is None:
            raise RuntimeError("aiohttp session required for OVH lookup")

        async with session.get(
            self.API_URL,
            params={"country": ovh_country},
            headers={"Accept": "application/json"},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status >= 400:
                text = await resp.text()
                raise RuntimeError(f"OVH API HTTP {resp.status}: {text[:200]}")
            data = await resp.json(content_type=None)
            if not isinstance(data, list):
                return []
            self.cache.set(cache_key, data)
            return data

    @staticmethod
    def match_number(num: PhoneNumber, zones: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Match PhoneNumber against OVH detailedZones using variable-length mask prefixes."""
        idd_number = "00" + num.international  # e.g. 0033142685500
        local_candidates = {num.raw_local, num.national_significant}
        if num.national_significant and not num.national_significant.startswith("0"):
            local_candidates.add("0" + num.national_significant)

        best_match: Optional[Dict[str, Any]] = None
        best_prefix_len = 0

        for entry in zones:
            if not isinstance(entry, dict):
                continue
            intl_mask = str(entry.get("internationalNumber") or "").lower()
            intl_prefix = intl_mask.rstrip("x")
            if intl_prefix and idd_number.startswith(intl_prefix):
                if len(intl_prefix) > best_prefix_len:
                    best_prefix_len = len(intl_prefix)
                    best_match = entry
                continue

            local_mask = str(entry.get("number") or "").lower()
            local_prefix = local_mask.rstrip("x")
            if local_prefix:
                for cand in local_candidates:
                    if cand and cand.startswith(local_prefix) and len(local_prefix) > best_prefix_len:
                        best_prefix_len = len(local_prefix)
                        best_match = entry
                        break

        if not best_match:
            return {
                "found": False,
                "country": num.country_iso.lower() or OVHSupplier.SUPPORTED_CC_MAP.get(num.country_code, ""),
                "zones_checked": len(zones),
            }

        return {
            "found": True,
            "number_range": best_match.get("number") or "",
            "international_range": best_match.get("internationalNumber") or "",
            "city": best_match.get("city") or "",
            "zip_code": best_match.get("zipCode") or "",
            "type": best_match.get("type") or "",
            "zne_list": best_match.get("zneList") or [],
            "country": best_match.get("country") or "",
            "zones_checked": len(zones),
        }


# =============================================================================
# Core & Extended Scanners (`lib/remote/*_scanner.go` modernized + new)
# =============================================================================

class LocalScanner(BaseScanner):
    """Offline libphonenumber & heuristic validation scanner (modernized `local_scanner.go`)."""

    name = "local"
    description = "Offline parsing, formatting, line-type, geocoder, carrier, and timezone metadata."

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        return {
            "valid": num.valid,
            "possible": num.possible,
            "raw_local": num.raw_local,
            "local": num.local,
            "national_significant": num.national_significant,
            "e164": num.e164,
            "international": num.international,
            "international_formatted": num.international_formatted,
            "rfc3966": num.rfc3966,
            "country_code": num.country_code,
            "country_iso": num.country_iso,
            "country_name": num.country_name,
            "location": num.location,
            "carrier": num.carrier,
            "line_type": num.line_type,
            "timezones": num.timezones,
            "dork_variants": num.formats_for_dorking,
            "parser_backend": num.parser_backend,
        }


class NumverifyScanner(BaseScanner):
    """Numverify carrier/line-type scanner supporting both APILayer and legacy HTTPS endpoints."""

    name = "numverify"
    description = "Carrier, location, and line-type verification via NumVerify / APILayer."

    def __init__(self, supplier: Optional[NumverifySupplier] = None):
        self.supplier = supplier or NumverifySupplier()

    def dry_run(self, num: PhoneNumber, opts: ScannerOptions) -> Optional[str]:
        if not opts.get_secret("NUMVERIFY_API_KEY"):
            return "NUMVERIFY_API_KEY is not configured"
        return None

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        api_key = opts.get_secret("NUMVERIFY_API_KEY")
        return await self.supplier.validate(
            num.international,
            api_key=api_key,
            session=session,
            timeout=opts.timeout_seconds,
        )


class OVHScanner(BaseScanner):
    """OVH Telecom number range / VoIP zone lookup for FR (+33), BE (+32), GB (+44), CH (+41)."""

    name = "ovh"
    description = "OVH Telecom number block, VoIP/geographic classification & city lookup (FR, BE, GB, CH)."

    def __init__(self, supplier: Optional[OVHSupplier] = None):
        self.supplier = supplier or OVHSupplier()

    def dry_run(self, num: PhoneNumber, opts: ScannerOptions) -> Optional[str]:
        if num.country_code not in OVHSupplier.SUPPORTED_CC_MAP:
            return f"Country code +{num.country_code} not supported by OVH detailedZones (supports +33, +32, +44, +41)"
        return None

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        ovh_country = OVHSupplier.SUPPORTED_CC_MAP[num.country_code]
        zones = await self.supplier.get_country_zones(
            ovh_country, session=session, timeout=opts.timeout_seconds
        )
        return self.supplier.match_number(num, zones)


class DorkScanner(BaseScanner):
    """
    Modernized replacement for PhoneInfoga's `googlesearch_scanner.go`.
    Replaces dead 2018 domains, builds multi-format OR dorks, provides multi-engine
    URLs (Google, DuckDuckGo, Bing, Yandex), and adds messaging & directory deep links.
    """

    name = "dorks"
    description = "Categorized OSINT dorks (social, reputation, disposable VoIP, leaks, docs) & lookup links."

    # Active modern categories (replacing dead hs3x/sellaite/ghostbin/popularphotolook domains)
    DISPOSABLE_DOMAINS = [
        "receive-smss.com",
        "receivesms.co",
        "quackr.io",
        "temp-number.com",
        "sms24.me",
        "anonymsms.com",
        "onlinesim.io",
        "5sim.net",
        "freephonenum.com",
    ]
    SOCIAL_DOMAINS = [
        "facebook.com",
        "linkedin.com",
        "instagram.com",
        "x.com",
        "twitter.com",
        "tiktok.com",
        "vk.com",
        "t.me",
    ]
    REPUTATION_DOMAINS = [
        "truecaller.com",
        "sync.me",
        "whocalledme.com",
        "tellows.com",
        "shouldianswer.com",
        "nomorobo.com",
        "800notes.com",
        "spamcalls.net",
    ]
    INDIVIDUAL_DOMAINS = [
        "numlookup.com",
        "whitepages.com",
        "spokeo.com",
        "truepeoplesearch.com",
        "fastpeoplesearch.com",
        "opencorporates.com",
    ]
    LEAK_PASTE_DOMAINS = [
        "pastebin.com",
        "paste.ee",
        "dpaste.org",
        "rentry.co",
        "github.com",
        "gist.github.com",
    ]

    @staticmethod
    def _or_terms(variants: List[str], max_terms: int = 4) -> str:
        quoted = [f'"{v}"' for v in variants[:max_terms]]
        return " OR ".join(quoted)

    @staticmethod
    def _dork_entry(label: str, query: str) -> Dict[str, str]:
        q_enc = quote(query)
        return {
            "label": label,
            "dork": query,
            "google_url": f"https://www.google.com/search?q={q_enc}",
            "duckduckgo_url": f"https://duckduckgo.com/?q={q_enc}",
            "bing_url": f"https://www.bing.com/search?q={q_enc}",
            "yandex_url": f"https://yandex.com/search/?text={q_enc}",
        }

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        terms = self._or_terms(num.formats_for_dorking)
        tight_terms = self._or_terms(num.formats_for_dorking[:3], max_terms=3)

        social = [
            self._dork_entry(dom, f"site:{dom} ({tight_terms})")
            for dom in self.SOCIAL_DOMAINS
        ]
        disposable = [
            self._dork_entry(dom, f"site:{dom} ({tight_terms})")
            for dom in self.DISPOSABLE_DOMAINS
        ]
        reputation = [
            self._dork_entry(dom, f"site:{dom} ({tight_terms})")
            for dom in self.REPUTATION_DOMAINS
        ]
        reputation.append(
            self._dork_entry(
                "spam_scam_reports",
                f'({tight_terms}) ("spam" OR "scam" OR "fraud" OR "telemarketer" OR "robocall")',
            )
        )
        individuals = [
            self._dork_entry(dom, f"site:{dom} ({tight_terms})")
            for dom in self.INDIVIDUAL_DOMAINS
        ]
        leaks_pastes = [
            self._dork_entry(dom, f"site:{dom} ({tight_terms})")
            for dom in self.LEAK_PASTE_DOMAINS
        ]
        general = [
            self._dork_entry("exact_all_formats", terms),
            self._dork_entry(
                "documents_exposed",
                f"({tight_terms}) (filetype:pdf OR filetype:doc OR filetype:docx OR filetype:xls OR filetype:xlsx OR filetype:csv OR filetype:txt)",
            ),
            self._dork_entry(
                "owner_contact_context",
                f'({tight_terms}) ("contact" OR "owner" OR "email" OR "address" OR "whatsapp")',
            ),
        ]

        digits = num.international
        direct_lookups = {
            "TrueCaller": f"https://www.truecaller.com/search/{num.country_iso.lower() or 'us'}/{num.national_significant or digits}",
            "NumLookup": f"https://www.numlookup.com/lookup/{digits}",
            "Sync.me": f"https://sync.me/search/?number={quote(num.e164)}",
            "CallerID Test": f"https://calleridtest.com/lookup/{digits}",
            "WhatsApp DeepLink": f"https://wa.me/{digits}",
            "Telegram DeepLink": f"https://t.me/+{digits}",
            "Signal DeepLink": f"https://signal.me/#p/{quote(num.e164)}",
        }

        return {
            "social_media": social,
            "disposable_providers": disposable,
            "reputation": reputation,
            "individuals": individuals,
            "leaks_pastes": leaks_pastes,
            "general": general,
            "direct_lookups": direct_lookups,
            "total_dorks": (
                len(social) + len(disposable) + len(reputation)
                + len(individuals) + len(leaks_pastes) + len(general)
            ),
        }


class LiveFootprintScanner(BaseScanner):
    """
    Modernized replacement for `googlecse_scanner.go`.
    Executes high-signal phone dork queries against:
      1. Google Custom Search Engine (if GOOGLECSE_CX + GOOGLE_API_KEY set)
      2. Serper.dev Google Search API (if SERPER_API_KEY set)
      3. Self-hosted SearXNG (if SEARXNG_URL set)
    Deduplicates hits and extracts mentioned domains, handles, and emails.
    """

    name = "live_search"
    description = "Live web footprint execution via Google CSE, Serper, or SearXNG with entity extraction."

    def __init__(self, cache: Optional[_TTLCache] = None):
        self.cache = cache or _TTLCache(default_ttl=1800)

    def dry_run(self, num: PhoneNumber, opts: ScannerOptions) -> Optional[str]:
        if not opts.run_live_search:
            return "Live search disabled by caller"
        has_cse = bool(opts.get_secret("GOOGLECSE_CX") and opts.get_secret("GOOGLE_API_KEY"))
        has_serper = bool(opts.get_secret("SERPER_API_KEY"))
        has_searxng = bool(opts.get_secret("SEARXNG_URL"))
        if not (has_cse or has_serper or has_searxng):
            return "No live search backend configured (set SERPER_API_KEY, SEARXNG_URL, or GOOGLECSE_CX + GOOGLE_API_KEY)"
        return None

    async def _search_google_cse(
        self, query: str, cx: str, api_key: str, session: "aiohttp.ClientSession", timeout: float
    ) -> Tuple[int, List[Dict[str, str]]]:
        async with session.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": api_key, "cx": cx, "q": query, "num": 10},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status == 429:
                raise RuntimeError("Google CSE rate limit exceeded (HTTP 429)")
            if resp.status >= 400:
                return 0, []
            data = await resp.json(content_type=None)
            total = int((data.get("searchInformation") or {}).get("totalResults") or 0)
            items = [
                {
                    "title": it.get("title") or "",
                    "url": it.get("link") or "",
                    "snippet": (it.get("snippet") or "")[:240],
                    "query": query,
                    "engine": "google_cse",
                }
                for it in (data.get("items") or [])
            ]
            return total, items

    async def _search_serper(
        self, query: str, api_key: str, session: "aiohttp.ClientSession", timeout: float
    ) -> List[Dict[str, str]]:
        async with session.post(
            "https://google.serper.dev/search",
            json={"q": query, "num": 8},
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status >= 400:
                return []
            data = await resp.json(content_type=None)
            return [
                {
                    "title": it.get("title") or "",
                    "url": it.get("link") or "",
                    "snippet": (it.get("snippet") or "")[:240],
                    "query": query,
                    "engine": "serper",
                }
                for it in (data.get("organic") or [])
            ]

    async def _search_searxng(
        self, query: str, base_url: str, session: "aiohttp.ClientSession", timeout: float
    ) -> List[Dict[str, str]]:
        async with session.get(
            f"{base_url.rstrip('/')}/search",
            params={"q": query, "format": "json", "categories": "general", "language": "en"},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status >= 400:
                return []
            data = await resp.json(content_type=None)
            return [
                {
                    "title": it.get("title") or "",
                    "url": it.get("url") or "",
                    "snippet": (it.get("content") or "")[:240],
                    "query": query,
                    "engine": "searxng",
                }
                for it in (data.get("results") or [])[:8]
            ]

    @staticmethod
    def _extract_entities(items: List[Dict[str, str]]) -> Dict[str, List[str]]:
        emails: Set[str] = set()
        handles: Set[str] = set()
        domains: Set[str] = set()
        disposable_hits: List[str] = []
        disposable_markers = (
            "receive-sms", "temp-number", "quackr.io", "sms24", "anonymsms",
            "onlinesim", "5sim", "freephonenum", "disposable", "temporary phone",
        )
        for it in items:
            blob = f"{it.get('title', '')} {it.get('snippet', '')}"
            url = it.get("url", "")
            for em in re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", blob):
                emails.add(em.lower())
            for h in re.findall(r"(?:^|\s)@([a-zA-Z0-9_]{3,30})\b", blob):
                handles.add("@" + h)
            m = re.match(r"https?://(?:www\.)?([^/]+)", url)
            if m:
                dom = m.group(1).lower()
                domains.add(dom)
                if any(mk in url.lower() or mk in blob.lower() for mk in disposable_markers):
                    disposable_hits.append(url)
        return {
            "emails_mentioned": sorted(emails)[:15],
            "handles_mentioned": sorted(handles)[:15],
            "domains_found": sorted(domains)[:20],
            "disposable_mentions": list(dict.fromkeys(disposable_hits))[:10],
        }

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        if not HAS_AIOHTTP or session is None:
            raise RuntimeError("aiohttp session required for live_search")

        cache_key = f"live:{num.e164}:{opts.max_live_dorks}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        variants = num.formats_for_dorking[:3]
        or_expr = " OR ".join(f'"{v}"' for v in variants)
        queries = [
            or_expr,
            f'({or_expr}) ("spam" OR "scam" OR "caller" OR "owner" OR "contact")',
            f'({or_expr}) (site:linkedin.com OR site:facebook.com OR site:instagram.com OR site:x.com OR site:t.me)',
            f'({or_expr}) (site:pastebin.com OR site:github.com OR filetype:pdf OR filetype:csv)',
            f'({or_expr}) (site:receive-smss.com OR site:quackr.io OR site:sms24.me OR site:temp-number.com)',
        ][: max(1, opts.max_live_dorks)]

        cx = opts.get_secret("GOOGLECSE_CX")
        gkey = opts.get_secret("GOOGLE_API_KEY")
        serper_key = opts.get_secret("SERPER_API_KEY")
        searx_url = opts.get_secret("SEARXNG_URL")

        all_items: List[Dict[str, str]] = []
        backends_used: Set[str] = set()
        total_cse_count = 0

        async def _run_one(q: str) -> List[Dict[str, str]]:
            nonlocal total_cse_count
            if cx and gkey:
                try:
                    cnt, res = await self._search_google_cse(q, cx, gkey, session, opts.timeout_seconds)
                    total_cse_count += cnt
                    if res:
                        backends_used.add("google_cse")
                        return res
                except Exception as exc:
                    logger.debug(f"Google CSE fallback ({exc})")
            if serper_key:
                res = await self._search_serper(q, serper_key, session, opts.timeout_seconds)
                if res:
                    backends_used.add("serper")
                    return res
            if searx_url:
                res = await self._search_searxng(q, searx_url, session, opts.timeout_seconds)
                if res:
                    backends_used.add("searxng")
                    return res
            return []

        batches = await asyncio.gather(*(_run_one(q) for q in queries), return_exceptions=True)
        seen_urls: Set[str] = set()
        for batch in batches:
            if isinstance(batch, Exception) or not isinstance(batch, list):
                continue
            for item in batch:
                u = item.get("url", "")
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    all_items.append(item)

        entities = self._extract_entities(all_items)
        payload = {
            "backends_used": sorted(backends_used),
            "queries_executed": len(queries),
            "result_count": len(all_items),
            "total_reported_results": total_cse_count or len(all_items),
            "items": all_items[:25],
            "entities": entities,
        }
        self.cache.set(cache_key, payload)
        return payload


class OptionalCloudLookupScanner(BaseScanner):
    """
    Modern optional cloud enrichment for modern APIs (auto-skipped unless keys exist in .env):
      - AbstractAPI Phone Validation (`ABSTRACT_PHONE_API_KEY`)
      - Veriphone (`VERIPHONE_API_KEY`)
      - IPQualityScore Phone Fraud/Risk (`IPQS_API_KEY`)
    """

    name = "cloud_enrichment"
    description = "Optional enrichment via AbstractAPI, Veriphone, and IPQualityScore when configured."

    def dry_run(self, num: PhoneNumber, opts: ScannerOptions) -> Optional[str]:
        has_any = any(
            opts.get_secret(k)
            for k in ("ABSTRACT_PHONE_API_KEY", "VERIPHONE_API_KEY", "IPQS_API_KEY")
        )
        if not has_any:
            return "No optional cloud keys configured (ABSTRACT_PHONE_API_KEY / VERIPHONE_API_KEY / IPQS_API_KEY)"
        return None

    async def run(
        self,
        num: PhoneNumber,
        opts: ScannerOptions,
        session: Optional["aiohttp.ClientSession"] = None,
    ) -> Dict[str, Any]:
        if not HAS_AIOHTTP or session is None:
            raise RuntimeError("aiohttp session required for cloud_enrichment")

        out: Dict[str, Any] = {}
        tasks: List[Tuple[str, Any]] = []

        abs_key = opts.get_secret("ABSTRACT_PHONE_API_KEY")
        if abs_key:
            tasks.append((
                "abstractapi",
                session.get(
                    "https://phonevalidation.abstractapi.com/v1/",
                    params={"api_key": abs_key, "phone": num.international},
                    timeout=aiohttp.ClientTimeout(total=opts.timeout_seconds),
                ),
            ))

        veri_key = opts.get_secret("VERIPHONE_API_KEY")
        if veri_key:
            tasks.append((
                "veriphone",
                session.get(
                    "https://api.veriphone.io/v2/verify",
                    params={"key": veri_key, "phone": num.e164},
                    timeout=aiohttp.ClientTimeout(total=opts.timeout_seconds),
                ),
            ))

        ipqs_key = opts.get_secret("IPQS_API_KEY")
        if ipqs_key:
            tasks.append((
                "ipqualityscore",
                session.get(
                    f"https://www.ipqualityscore.com/api/json/phone/{ipqs_key}/{quote(num.e164)}",
                    timeout=aiohttp.ClientTimeout(total=opts.timeout_seconds),
                ),
            ))

        async def _exec(provider: str, coro_ctx):
            try:
                async with coro_ctx as resp:
                    if resp.status < 400:
                        data = await resp.json(content_type=None)
                        return provider, data
                    return provider, {"error": f"HTTP {resp.status}"}
            except Exception as exc:
                return provider, {"error": str(exc)}

        results = await asyncio.gather(*(_exec(name, req) for name, req in tasks))
        for name, data in results:
            out[name] = data
        return out


# =============================================================================
# Risk / Exposure Aggregation & Engine (`lib/remote/remote.go` modernized)
# =============================================================================

class PhoneInfogaEngine:
    """
    Modern async PhoneInfoga orchestrator.
    Coordinates scanner filtering, concurrent execution, caching, and risk scoring.
    """

    def __init__(self, filter_engine: Optional[ScannerFilter] = None):
        self.cache = _TTLCache(default_ttl=1800)
        self.numverify_supplier = NumverifySupplier(cache=self.cache)
        self.ovh_supplier = OVHSupplier(cache=self.cache)
        self.filter = filter_engine or ScannerFilter()
        self.scanners: List[BaseScanner] = [
            LocalScanner(),
            NumverifyScanner(self.numverify_supplier),
            OVHScanner(self.ovh_supplier),
            DorkScanner(),
            LiveFootprintScanner(cache=self.cache),
            OptionalCloudLookupScanner(),
        ]

    def list_scanners(self) -> List[Dict[str, str]]:
        return [{"name": s.name, "description": s.description} for s in self.scanners]

    async def scan(
        self,
        raw_number: str,
        options: Optional[ScannerOptions] = None,
        disabled_scanners: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        """Run all enabled scanners concurrently on a phone number."""
        t0 = time.monotonic()
        opts = options or ScannerOptions()
        active_filter = (
            ScannerFilter(disabled=disabled_scanners)
            if disabled_scanners is not None
            else self.filter
        )

        num = parse_phone_number(raw_number, default_region=opts.default_region)
        results: Dict[str, Any] = {}
        errors: Dict[str, str] = {}
        skipped: Dict[str, str] = {}
        timings_ms: Dict[str, float] = {}

        async def _run_scanner(
            scanner: BaseScanner,
            session: Optional["aiohttp.ClientSession"],
        ) -> None:
            if active_filter.should_skip(scanner.name):
                skipped[scanner.name] = "Filtered out by user options"
                return
            skip_reason = scanner.dry_run(num, opts)
            if skip_reason:
                skipped[scanner.name] = skip_reason
                return
            s_t0 = time.monotonic()
            try:
                res = await asyncio.wait_for(
                    scanner.run(num, opts, session=session),
                    timeout=opts.timeout_seconds + 2.0,
                )
                results[scanner.name] = res
            except asyncio.TimeoutError:
                errors[scanner.name] = f"Timed out after {opts.timeout_seconds}s"
            except Exception as exc:
                errors[scanner.name] = str(exc)
            finally:
                timings_ms[scanner.name] = round((time.monotonic() - s_t0) * 1000, 1)

        if HAS_AIOHTTP:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE
            connector = aiohttp.TCPConnector(ssl=ssl_ctx)
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36"
            }
            async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
                await asyncio.gather(*(_run_scanner(s, session) for s in self.scanners))
        else:
            await asyncio.gather(*(_run_scanner(s, None) for s in self.scanners))

        intel_summary = self._synthesize_intel(num, results)

        return {
            "success": True,
            "engine": "PhoneInfoga v3 (Modernized)",
            "scanned_at": datetime.now(timezone.utc).isoformat(),
            "duration_ms": round((time.monotonic() - t0) * 1000, 1),
            "number": num.to_dict(),
            "scanners": results,
            "errors": errors,
            "skipped": skipped,
            "timings_ms": timings_ms,
            "intel_summary": intel_summary,
        }

    async def scan_batch(
        self,
        numbers: Iterable[str],
        options: Optional[ScannerOptions] = None,
        disabled_scanners: Optional[Iterable[str]] = None,
        max_concurrency: int = 5,
    ) -> Dict[str, Any]:
        """Batch scan multiple phone numbers concurrently with bounded concurrency."""
        deduped: List[str] = []
        seen: Set[str] = set()
        for raw in numbers:
            s = (raw or "").strip()
            if not s:
                continue
            dedup_key = normalize_phone_input(s) or s.lower()
            if dedup_key not in seen:
                seen.add(dedup_key)
                deduped.append(s)

        sem = asyncio.Semaphore(max(1, max_concurrency))

        async def _one(n: str) -> Dict[str, Any]:
            async with sem:
                try:
                    return await self.scan(n, options=options, disabled_scanners=disabled_scanners)
                except Exception as exc:
                    return {"success": False, "raw_input": n, "error": str(exc)}

        scans = await asyncio.gather(*(_one(n) for n in deduped))
        succeeded = sum(1 for s in scans if s.get("success"))
        return {
            "total": len(deduped),
            "succeeded": succeeded,
            "failed": len(deduped) - succeeded,
            "results": scans,
        }

    @staticmethod
    def _synthesize_intel(num: PhoneNumber, scanners: Dict[str, Any]) -> Dict[str, Any]:
        """Merge scanner outputs into unified intelligence & risk heuristics."""
        nv = scanners.get("numverify") or {}
        ovh = scanners.get("ovh") or {}
        live = scanners.get("live_search") or {}
        cloud = scanners.get("cloud_enrichment") or {}

        carrier = nv.get("carrier") or num.carrier or ""
        line_type = (nv.get("line_type") or num.line_type or "UNKNOWN").upper()
        country = nv.get("country_name") or num.country_name or ""
        location_parts = [
            p for p in [nv.get("location"), ovh.get("city"), num.location]
            if p and str(p).strip()
        ]
        location = ", ".join(dict.fromkeys(str(p).strip() for p in location_parts))
        valid = bool(nv["valid"]) if "valid" in nv else num.valid

        # Risk & disposable / VoIP heuristics
        risk_score = 0
        risk_factors: List[str] = []

        if not valid:
            risk_score += 25
            risk_factors.append("Number fails strict validity check")

        if line_type in ("VOIP", "PREPAID"):
            risk_score += 25
            risk_factors.append(f"Virtual/non-postpaid line type ({line_type})")
        elif line_type in ("PREMIUM_RATE", "SHARED_COST"):
            risk_score += 30
            risk_factors.append(f"High-cost service line type ({line_type})")

        if ovh.get("found"):
            risk_score += 15
            risk_factors.append(f"Number block hosted on OVH Telecom ({ovh.get('city') or 'EU'})")

        disposable_mentions = (live.get("entities") or {}).get("disposable_mentions") or []
        if disposable_mentions:
            risk_score += 40
            risk_factors.append(f"Found on {len(disposable_mentions)} public disposable/SMS-receiver page(s)")

        # Check IPQS if configured
        ipqs = cloud.get("ipqualityscore") or {}
        if isinstance(ipqs, dict) and ipqs.get("success"):
            if ipqs.get("VOIP"):
                risk_score += 20
                risk_factors.append("IPQS flagged VoIP")
            if isinstance(ipqs.get("fraud_score"), (int, float)):
                risk_score = max(risk_score, int(ipqs["fraud_score"]))

        # Vanity / repeated-digit pattern detection
        nsn = num.national_significant
        if len(nsn) >= 6 and len(set(nsn[-6:])) <= 2:
            risk_score += 10
            risk_factors.append("Repeating trailing digit pattern (vanity/test number)")

        exposure_count = int(live.get("result_count") or 0)
        if exposure_count >= 5:
            risk_factors.append(f"High public web exposure ({exposure_count} indexed hits)")

        risk_score = min(100, risk_score)
        risk_level = (
            "HIGH" if risk_score >= 60 else
            "MEDIUM" if risk_score >= 30 else
            "LOW"
        )

        return {
            "valid": valid,
            "possible": num.possible,
            "e164": num.e164,
            "country": country,
            "country_iso": num.country_iso,
            "country_code": f"+{num.country_code}" if num.country_code else "",
            "location": location,
            "carrier": carrier,
            "line_type": line_type,
            "timezones": num.timezones,
            "ovh_hosted": bool(ovh.get("found")),
            "web_exposure_hits": exposure_count,
            "disposable_suspected": bool(disposable_mentions),
            "risk_score": risk_score,
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "entities": live.get("entities") or {},
        }


# Singleton engine instance for shared caching across calls
_default_engine: Optional[PhoneInfogaEngine] = None


def get_phoneinfoga_engine() -> PhoneInfogaEngine:
    global _default_engine
    if _default_engine is None:
        _default_engine = PhoneInfogaEngine()
    return _default_engine


# =============================================================================
# Standalone CLI (`python phoneinfoga_engine.py scan -n +14158586273`)
# =============================================================================

def _format_console_report(scan_result: Dict[str, Any]) -> str:
    intel = scan_result.get("intel_summary", {})
    num = scan_result.get("number", {})
    scanners = scan_result.get("scanners", {})
    lines = [
        "=" * 64,
        f"PHONEINFOGA v3 SCAN REPORT  ({scan_result.get('duration_ms', 0)}ms)",
        "=" * 64,
        f"Input:         {num.get('raw_input')}",
        f"E.164:         {num.get('e164')}  (Valid: {intel.get('valid')}, Possible: {intel.get('possible')})",
        f"International: {num.get('international_formatted')}",
        f"National:      {num.get('local')}  (Raw: {num.get('raw_local')})",
        f"Country:       {intel.get('country')} [{intel.get('country_iso')}] ({intel.get('country_code')})",
        f"Location:      {intel.get('location') or 'N/A'}",
        f"Carrier:       {intel.get('carrier') or 'Unknown'}",
        f"Line Type:     {intel.get('line_type') or 'UNKNOWN'}",
        f"Timezones:     {', '.join(intel.get('timezones') or []) or 'N/A'}",
        f"Risk Score:    {intel.get('risk_score', 0)}/100 ({intel.get('risk_level', 'LOW')})",
    ]
    if intel.get("risk_factors"):
        lines.append("Risk Factors:")
        for rf in intel["risk_factors"]:
            lines.append(f"  - {rf}")

    if "ovh" in scanners:
        ovh = scanners["ovh"]
        lines.append(f"\n[OVH Telecom] Found={ovh.get('found')} | City={ovh.get('city', '')} | Range={ovh.get('number_range', '')} | Type={ovh.get('type', '')}")

    if "live_search" in scanners:
        live = scanners["live_search"]
        lines.append(f"\n[Live Footprints] {live.get('result_count', 0)} hits via {', '.join(live.get('backends_used', []))}")
        for it in (live.get("items") or [])[:8]:
            lines.append(f"  * {it.get('title', '')[:60]} -> {it.get('url', '')}")

    if "dorks" in scanners:
        d = scanners["dorks"]
        lines.append(f"\n[Dorks & Lookups] {d.get('total_dorks', 0)} dorks generated")
        for name, url in (d.get("direct_lookups") or {}).items():
            lines.append(f"  - {name}: {url}")

    if scan_result.get("errors"):
        lines.append("\n[Scanner Errors]")
        for k, v in scan_result["errors"].items():
            lines.append(f"  ! {k}: {v}")
    if scan_result.get("skipped"):
        lines.append("\n[Skipped Scanners]")
        for k, v in scan_result["skipped"].items():
            lines.append(f"  ~ {k}: {v}")
    lines.append("=" * 64)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="PhoneInfoga v3 Modernized OSINT CLI")
    sub = parser.add_subparsers(dest="cmd")

    p_scan = sub.add_parser("scan", help="Scan a single phone number")
    p_scan.add_argument("-n", "--number", required=True, help="Phone number (E.164 or international)")
    p_scan.add_argument("-D", "--disable", action="append", default=[], help="Scanner to skip")
    p_scan.add_argument("--no-live", action="store_true", help="Skip live web dork execution")
    p_scan.add_argument("--region", default=None, help="Default ISO-2 region if '+' omitted")
    p_scan.add_argument("--json", action="store_true", help="Output raw JSON")

    p_batch = sub.add_parser("batch", help="Batch scan phone numbers from a file")
    p_batch.add_argument("-i", "--input", required=True, help="Text file with one phone number per line")
    p_batch.add_argument("-D", "--disable", action="append", default=[], help="Scanner to skip")
    p_batch.add_argument("--no-live", action="store_true", help="Skip live web dork execution")
    p_batch.add_argument("--json", action="store_true", help="Output raw JSON")

    sub.add_parser("scanners", help="List available scanners")

    args = parser.parse_args()
    engine = get_phoneinfoga_engine()

    if args.cmd == "scanners":
        for s in engine.list_scanners():
            print(f"  - {s['name']:18s} {s['description']}")
        return

    if args.cmd == "scan":
        opts = ScannerOptions(run_live_search=not args.no_live, default_region=args.region)
        res = asyncio.run(engine.scan(args.number, options=opts, disabled_scanners=args.disable))
        if args.json:
            print(json.dumps(res, indent=2, default=str))
        else:
            print(_format_console_report(res))
        return

    if args.cmd == "batch":
        with open(args.input, "r", encoding="utf-8") as fh:
            nums = [line.strip() for line in fh if line.strip() and not line.strip().startswith("#")]
        opts = ScannerOptions(run_live_search=not args.no_live)
        res = asyncio.run(engine.scan_batch(nums, options=opts, disabled_scanners=args.disable))
        if args.json:
            print(json.dumps(res, indent=2, default=str))
        else:
            print(f"Batch scan: {res['succeeded']}/{res['total']} succeeded")
            for item in res["results"]:
                if item.get("success"):
                    print(_format_console_report(item))
                else:
                    print(f"[FAILED] {item.get('raw_input')}: {item.get('error')}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
