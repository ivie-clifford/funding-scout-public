"""Offline official-evidence adapter tests; no network calls or credits."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
from official_sources import extract_official_evidence


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        pass
    def json(self):
        return self.payload


class OfficialEvidenceTests(unittest.TestCase):
    BASE = "https://fund.example.org/call"

    def test_domain_not_attested_never_contacts_provider(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = extract_official_evidence([self.BASE], official_host="fund.example.org",
                                               domain_confirmed_by_human=False,
                                               post=lambda *a, **k: self.fail("unexpected call"))
        self.assertEqual(result["status"], "needs_official_domain_review")

    def test_rejects_secondary_and_mismatched_hosts(self):
        for url in ("https://news.example.org/article",
                    "http://fund.example.org/call",
                    "https://fund.example.org.evil.org/call"):
            with self.subTest(url=url):
                result = extract_official_evidence([url], official_host="fund.example.org",
                                                   domain_confirmed_by_human=True)
                self.assertEqual(result["status"], "unapproved_url")

    def test_conflicting_official_pages_remain_unverified(self):
        first = "https://fund.example.org/open"
        second = "https://fund.example.org/closed"
        payload = {"results": [
            {"url": first, "raw_content": "Applications are now open. Window 2026-11-15."},
            {"url": second, "raw_content": "Applications are closed. Notice updated 2026-12-31."}
        ]}
        calls = []
        def fake_post(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(payload)
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = extract_official_evidence([first, second], official_host="fund.example.org",
                                               domain_confirmed_by_human=True, post=fake_post)
        self.assertEqual(result["status"], "conflicting_official_evidence")
        self.assertEqual(result["application_status"], "unverified")
        self.assertIsNone(result["deadline"])
        self.assertEqual(result["eligibility"], "unknown")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["timeout"], 8)

    def test_non_date_numbers_are_not_invented_deadlines(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = extract_official_evidence(
                [self.BASE], official_host="fund.example.org", domain_confirmed_by_human=True,
                post=lambda *a, **k: FakeResponse({"results": [
                    {"url": self.BASE, "raw_content": "Applicants need registration. 2026-12-31 appears in footer."}
                ]}))
        self.assertEqual(result["status"], "official_text_retrieved")
        self.assertEqual(result["pages"][0]["mentioned_iso_dates"], ["2026-12-31"])
        self.assertIsNone(result["deadline"])

    def test_response_cannot_swap_to_unapproved_url(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "test"}):
            result = extract_official_evidence(
                [self.BASE], official_host="fund.example.org", domain_confirmed_by_human=True,
                post=lambda *a, **k: FakeResponse({"results": [
                    {"url": "https://other.example.org/call", "raw_content": "Applications are open."}
                ]}))
        self.assertEqual(result["status"], "no_official_page_text")

    def test_missing_key_is_explicit(self):
        with patch.dict(os.environ, {}, clear=True):
            result = extract_official_evidence([self.BASE], official_host="fund.example.org",
                                               domain_confirmed_by_human=True)
        self.assertEqual(result["status"], "configuration_error")

    def test_bounded_page_count(self):
        result = extract_official_evidence([self.BASE] * 3, official_host="fund.example.org",
                                           domain_confirmed_by_human=True)
        self.assertEqual(result["status"], "invalid_page_count")


if __name__ == "__main__":
    unittest.main()
