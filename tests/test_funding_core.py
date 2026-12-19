"""Offline unit tests. Run: python -m unittest discover -s tests -v"""
import os
import sys
import unittest
from datetime import date
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
from funding_core import FounderProfile, assess_results, clean_url, search_query
from funding_search import search_funding

FOUNDER = FounderProfile("Nigeria", "electric mobility", "revenue-generating", "matching capital")
EARLY = FounderProfile("Kenya", "climate technology", "early-stage", "grants")

class FakeResponse:
    def __init__(self, data):
        self.data = data
    def raise_for_status(self):
        return None
    def json(self):
        return self.data

class Tests(unittest.TestCase):
    def test_profile_query(self):
        q = search_query(FOUNDER, date(2026, 12, 12))
        self.assertTrue(all(term in q for term in ("Nigeria", "electric mobility", "matching capital", "2026")))

    def test_early_stage_case(self):
        q = search_query(EARLY, date(2026, 12, 12))
        self.assertIn("early-stage", q)
        self.assertNotIn("Nigeria", q)

    def test_no_false_eligibility_or_deadlines(self):
        a = assess_results([{"title": "Grant OPEN", "url": "https://news.example.org/call", "content": "All businesses eligible; closes Dec 31"}], date(2026, 12, 12))
        lead = a["leads"][0]
        self.assertEqual(lead["formal_eligibility"], "unknown")
        self.assertEqual(lead["application_status"], "unverified")
        self.assertEqual(lead["mandatory_requirements"], [])

    def test_dedupes_tracking_urls(self):
        items = [{"title": "One", "url": "https://EXAMPLE.org/call?utm_source=xyz"},
                 {"title": "Two", "url": "https://example.org/call/"}]
        self.assertEqual(len(assess_results(items, date(2026, 12, 12))["leads"]), 1)

    def test_empty_and_unsafe_url(self):
        self.assertEqual(assess_results([{"title": "X", "url": "not-a-url"}], date(2026, 12, 12))["status"], "no_usable_leads")
        self.assertIsNone(clean_url("http://localhost/private"))

    def test_single_bounded_tavily_call(self):
        calls = []
        def fake_post(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse({"results": [{"title": "A", "url": "https://example.org/fund", "content": "Apply now"}]})
        with patch.dict(os.environ, {"TAVILY_API_KEY": "dummy-for-test"}):
            result = search_funding(FOUNDER, today=date(2026, 12, 12), post=fake_post)
        self.assertEqual(result["status"], "leads_found")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["timeout"], 8)
        self.assertEqual(result["assessment"]["leads"][0]["application_status"], "unverified")

    def test_missing_key(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(search_funding(EARLY)["status"], "configuration_error")

    def test_bad_payload_fails_closed(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "dummy-for-test"}):
            self.assertEqual(search_funding(EARLY, post=lambda *a, **k: FakeResponse({"results": None}))["status"], "source_error")

if __name__ == "__main__":
    unittest.main()
