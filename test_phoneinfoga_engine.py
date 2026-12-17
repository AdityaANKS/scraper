"""Tests for modernized PhoneInfoga v3 engine and project integrations."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

import phoneinfoga_engine as pi


class _FakeResponse:
    def __init__(self, status: int, payload):
        self.status = status
        self._payload = payload

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        return str(self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class TestPhoneNumberParsing(unittest.TestCase):
    def test_e164_and_00_idd_normalization(self):
        self.assertEqual(pi.normalize_phone_input("00 33 3 65 17 12 34"), "+33365171234")
        self.assertEqual(pi.normalize_phone_input("+1 (415) 858-6273 ext. 99"), "+14158586273")
        self.assertTrue(pi.is_valid_phone_input("+14158586273"))
        self.assertFalse(pi.is_valid_phone_input("123"))

    def test_parse_us_number(self):
        num = pi.parse_phone_number("+1 415 858 6273")
        self.assertTrue(num.valid)
        self.assertEqual(num.e164, "+14158586273")
        self.assertEqual(num.country_code, 1)
        self.assertEqual(num.country_iso, "US")
        self.assertIn("+14158586273", num.formats_for_dorking)
        self.assertIn("4158586273", num.formats_for_dorking)

    def test_fallback_parser_works_without_phonenumbers(self):
        orig = pi.HAS_PHONENUMBERS
        try:
            pi.HAS_PHONENUMBERS = False
            num = pi.parse_phone_number("+91 98765 43210")
            self.assertEqual(num.parser_backend, "fallback_e164")
            self.assertEqual(num.country_code, 91)
            self.assertEqual(num.country_iso, "IN")
            self.assertEqual(num.e164, "+919876543210")
        finally:
            pi.HAS_PHONENUMBERS = orig


class TestOVHVariablePrefixMatching(unittest.TestCase):
    SAMPLE_ZONES = [
        {
            "country": "fr",
            "prefix": 33,
            "number": "036517xxxx",
            "internationalNumber": "003336517xxxx",
            "city": "Abbeville",
            "type": "geographic",
            "zneList": ["80001"],
            "zipCode": None,
        },
        {
            "country": "be",
            "prefix": 32,
            "number": "05386xxxx",
            "internationalNumber": "00325386xxxx",
            "city": "Alost",
            "type": "geographic",
            "zneList": ["053"],
            "zipCode": None,
        },
        {
            "country": "gb",
            "prefix": 44,
            "number": "0289534xxxx",
            "internationalNumber": "0044289534xxxx",
            "city": "Belfast",
            "type": "geographic",
            "zneList": ["CountyAntrim"],
            "zipCode": None,
        },
    ]

    def test_matches_fr_be_gb_variable_lengths(self):
        for raw, expected_city, expected_range in [
            ("+33365171234", "Abbeville", "036517xxxx"),
            ("+3253861234", "Alost", "05386xxxx"),
            ("+442895341234", "Belfast", "0289534xxxx"),
        ]:
            num = pi.parse_phone_number(raw)
            matched = pi.OVHSupplier.match_number(num, self.SAMPLE_ZONES)
            self.assertTrue(matched["found"], f"Failed matching {raw}")
            self.assertEqual(matched["city"], expected_city)
            self.assertEqual(matched["number_range"], expected_range)
            self.assertEqual(matched["type"], "geographic")
            self.assertTrue(matched["zne_list"])


class TestNumverifySupplierFallback(unittest.TestCase):
    def test_apilayer_401_falls_back_to_legacy_https_and_caches(self):
        supplier = pi.NumverifySupplier()
        calls = []

        def fake_get(url, **kwargs):
            calls.append(url)
            if "api.apilayer.com" in url:
                return _FakeResponse(401, {"message": "Invalid authentication credentials"})
            return _FakeResponse(
                200,
                {
                    "valid": True,
                    "number": "14158586273",
                    "local_format": "4158586273",
                    "international_format": "+14158586273",
                    "country_prefix": "+1",
                    "country_code": "US",
                    "country_name": "United States of America",
                    "location": "Novato",
                    "carrier": "AT&T Mobility LLC",
                    "line_type": "mobile",
                },
            )

        session = MagicMock()
        session.get = fake_get

        res1 = asyncio.run(supplier.validate("14158586273", api_key="test-key-1234", session=session))
        self.assertTrue(res1["valid"])
        self.assertEqual(res1["endpoint"], "apilayer.net")
        self.assertEqual(res1["carrier"], "AT&T Mobility LLC")
        self.assertEqual(len(calls), 2)

        # Second call hits cache with zero HTTP calls
        res2 = asyncio.run(supplier.validate("14158586273", api_key="test-key-1234", session=session))
        self.assertTrue(res2.get("cached"))
        self.assertEqual(len(calls), 2)


class TestScannersAndEngine(unittest.TestCase):
    def test_dork_scanner_modern_domains_and_entity_extraction(self):
        num = pi.parse_phone_number("+14158586273")
        dork_res = asyncio.run(pi.DorkScanner().run(num, pi.ScannerOptions()))
        self.assertGreater(dork_res["total_dorks"], 25)
        self.assertIn("WhatsApp DeepLink", dork_res["direct_lookups"])
        # Ensure dead legacy PhoneInfoga domains were removed
        blob = str(dork_res)
        for dead in ("hs3x.com", "sellaite.com", "ghostbin.com", "popularphotolook.com"):
            self.assertNotIn(dead, blob)

        entities = pi.LiveFootprintScanner._extract_entities([
            {
                "title": "Contact @john_doe at john@example.com",
                "snippet": "Temporary number on receive-smss.com",
                "url": "https://receive-smss.com/sms/14158586273/",
            }
        ])
        self.assertIn("john@example.com", entities["emails_mentioned"])
        self.assertIn("@john_doe", entities["handles_mentioned"])
        self.assertTrue(entities["disposable_mentions"])

    def test_engine_scan_and_filter(self):
        engine = pi.PhoneInfogaEngine()
        opts = pi.ScannerOptions(run_live_search=False, env={"NUMVERIFY_API_KEY": ""})
        res = asyncio.run(
            engine.scan(
                "+14158586273",
                options=opts,
                disabled_scanners=["ovh", "numverify"],
            )
        )
        self.assertTrue(res["success"])
        self.assertIn("local", res["scanners"])
        self.assertIn("dorks", res["scanners"])
        self.assertIn("ovh", res["skipped"])
        self.assertIn("numverify", res["skipped"])
        self.assertIn("risk_score", res["intel_summary"])

    def test_batch_dedup(self):
        engine = pi.PhoneInfogaEngine()
        opts = pi.ScannerOptions(run_live_search=False, env={"NUMVERIFY_API_KEY": ""})
        batch = asyncio.run(
            engine.scan_batch(
                ["+14158586273", "+1 (415) 858-6273", "bad"],
                options=opts,
                disabled_scanners=["numverify"],
            )
        )
        self.assertEqual(batch["total"], 2)
        self.assertEqual(batch["succeeded"], 1)
        self.assertEqual(batch["failed"], 1)


class TestProjectIntegrations(unittest.TestCase):
    def test_dynamic_registry_loads_phoneinfoga(self):
        from dynamic_registry import DynamicToolRegistry
        pkgs = DynamicToolRegistry.detect_active_packages("run phoneinfoga scan on +14158586273")
        self.assertIn("osint_recon", pkgs)
        defs = DynamicToolRegistry.get_tool_definitions("phoneinfoga +14158586273")
        self.assertIn("phoneinfoga_scan", defs)
        self.assertIn("osint_phone", defs)

    def test_osint_engine_and_tool_executors(self):
        import sys
        from osint import OSINTEngine
        from keon_ai import ToolExecutor as MainExecutor

        async def _run():
            osint_eng = OSINTEngine()
            try:
                res = await osint_eng.phone_osint("+14158586273", run_live_search=False, disabled_scanners=["numverify"])
                self.assertTrue(res.success)
                self.assertEqual(res.data["e164"], "+14158586273")
                self.assertIn("phoneinfoga", res.data)
                self.assertIn("risk_assessment", res.data)
                self.assertIn("dorks", res.data)
            finally:
                await osint_eng.close()

            ex1 = MainExecutor()
            try:
                r1 = await ex1.execute("phoneinfoga", {"phone": "+14158586273", "live_search": False, "disable": ["numverify"]})
                self.assertTrue(r1["success"])
                self.assertEqual(r1["data"]["e164"], "+14158586273")
            finally:
                await ex1.cleanup()

            if sys.version_info >= (3, 12):
                from keon_tools import ToolExecutor as SplitExecutor
                ex2 = SplitExecutor()
                try:
                    r2 = await ex2.execute("phoneinfoga", {"phone": "+14158586273", "live_search": False, "disable": ["numverify"]})
                    self.assertTrue(r2["success"])
                    self.assertEqual(r2["data"]["e164"], "+14158586273")
                finally:
                    await ex2.cleanup()

        asyncio.run(_run())

    def test_fastapi_endpoints(self):
        from fastapi.testclient import TestClient
        import keon_api

        client = TestClient(keon_api.app)
        r_scanners = client.get("/api/v2/scanners")
        self.assertEqual(r_scanners.status_code, 200)
        names = [s["name"] for s in r_scanners.json()["scanners"]]
        self.assertIn("local", names)
        self.assertIn("ovh", names)
        self.assertIn("numverify", names)

        r_val = client.get("/api/v2/numbers/+14158586273/validate")
        self.assertEqual(r_val.status_code, 200)
        self.assertTrue(r_val.json()["number"]["valid"])

        r_scan = client.get("/api/v2/numbers/+14158586273/scan?live=false&disable=numverify")
        self.assertEqual(r_scan.status_code, 200)
        self.assertTrue(r_scan.json()["success"])
        self.assertIn("dorks", r_scan.json()["scanners"])

        r_batch = client.post(
            "/api/v2/numbers/batch",
            json={"numbers": ["+14158586273", "+33365171234"], "live": False, "disable": ["numverify", "ovh"]},
        )
        self.assertEqual(r_batch.status_code, 200)
        self.assertEqual(r_batch.json()["succeeded"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
