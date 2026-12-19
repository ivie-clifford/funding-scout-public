"""Offline tests for bounded two-route funding search with source triage."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
from funding_live import make_queries, search_with_quality


class FakeResponse:
    def __init__(self, results):
        self.results = results
    def raise_for_status(self):
        pass
    def json(self):
        return {"results": self.results}


class LiveSearchTests(unittest.TestCase):
    def test_queries_preserve_company_and_target_official_pages(self):
        broad, targeted = make_queries(
            "revenue-generating electric mobility company Nigeria",
            today=__import__("datetime").date(2026, 12, 13),
        )
        self.assertIn("Nigeria", broad)
        self.assertIn("Nigeria", targeted)
        self.assertIn("official funder application", targeted)

    def test_two_calls_and_page_classification(self):
        calls = []
        def fake_post(url, *, json, **kwargs):
            calls.append((url, json, kwargs))
            if "official funder" in json["query"]:
                return FakeResponse([
                    {"title": "Official-looking application",
                     "url": "https://fund.example.org/apply/2026"},
                    {"title": "Directory", "url": "https://startupmaphub.com/funding/mobility/nigeria"},
                ])
            return FakeResponse([
                {"title": "News report", "url": "https://haskenews.com.ng/2026/08/some-report"}
            ])
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = search_with_quality("Nigeria electric mobility grants", post=fake_post)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(x[1]["search_depth"] == "basic" for x in calls))
        self.assertTrue(all(x[2]["timeout"] == 7 for x in calls))
        self.assertIn("POSSIBLE FUNDER/APPLICATION PAGES", result)
        self.assertIn("RESEARCH POINTERS", result)
        self.assertIn("NOT been checked", result)

    def test_no_application_page_is_explicit(self):
        def fake_post(*a, **k):
            return FakeResponse([
                {"title": "News coverage", "url": "https://haskenews.com.ng/2026/11/topic"}
            ])
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = search_with_quality("Nigeria EV funding", post=fake_post)
        self.assertIn("No direct application-page candidates", result)
        self.assertNotIn("POSSIBLE FUNDER/APPLICATION PAGES", result)

    def test_one_failed_search_preserves_partial_results(self):
        def fake_post(url, *, json, **kwargs):
            if "official funder" in json["query"]:
                raise ValueError("bad payload")
            return FakeResponse([
                {"title": "Grant call", "url": "https://fund.example.org/application/"}
            ])
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = search_with_quality("Nigeria climate funding", post=fake_post)
        self.assertIn("partial discovery results", result)
        self.assertIn("Grant call", result)

    def test_missing_key_never_calls_search(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIn("not configured", search_with_quality(
                "Nigeria EV", post=lambda *a, **k: self.fail("unexpected call")
            ))

    def test_both_failed_returns_error(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = search_with_quality(
                "Kenya", post=lambda *a, **k: (_ for _ in ()).throw(ValueError("failed"))
            )
        self.assertIn("unavailable", result)


if __name__ == "__main__":
    unittest.main()
