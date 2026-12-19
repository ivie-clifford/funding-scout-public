"""Deterministic source triage tests. No Tavily calls or provider credits."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
from source_quality import (
    classify_source, format_triage, official_source_likelihood, rank_candidates,
    triage_results,
)


class SourceQualityTests(unittest.TestCase):
    def test_prior_live_result_mix_not_promoted_as_open_calls(self):
        data = [
            {"title": "BLOOM Green Transport E-Mobility Programme 2026",
             "url": "https://www.haskenews.com.ng/2026/08/bloom-green-transport-e-mobility.html"},
            {"title": "Kijani Ventures — $95k grant | TheGrantIndex",
             "url": "https://thegrantindex.com/g/kijani-ventures-2026-call"},
            {"title": "Mobility Funding & Grants in Nigeria",
             "url": "https://startupmaphub.com/funding/mobility/nigeria"},
        ]
        result = triage_results(data)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(
            [r["source_type"] for r in result["research_pointers"]],
            ["secondary_report", "directory", "directory"],
        )
        self.assertIn("No direct application-page candidates", format_triage(result))
        self.assertIn("NOT FUNDING APPLICATIONS", format_triage(result))

    def test_official_looking_path_is_candidate_not_verified(self):
        result = triage_results([
            {"title": "develoPPP Ventures application",
             "url": "https://www.developpp.de/synthetic/application/ventures?campaign=x"},
            {"title": "Example source",
             "url": "https://fund.example.org/about"},
        ])
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["source_type"], "official_candidate")
        self.assertIn("still unverified", format_triage(result))
        self.assertEqual(len(result["research_pointers"]), 1)
        self.assertEqual(result["research_pointers"][0]["source_type"], "unclassified")

    def test_never_promote_news_on_application_keyword(self):
        self.assertEqual(classify_source("Apply here", "https://haskenews.com.ng/apply/"), "secondary_report")

    def test_malicious_and_non_https_links_rejected_and_duplicates_deduped(self):
        items = [
            {"title": "Not HTTPS", "url": "http://fund.example.org/application/"},
            {"title": "Private", "url": "https://user:password@fund.example.org/apply/"},
            {"title": "Odd port", "url": "https://fund.example.org:8080/apply"},
            {"title": "Grant call", "url": "https://fund.example.org/apply/?tracking=1"},
            {"title": "Same call", "url": "https://fund.example.org/apply/?tracking=2"},
        ]
        result = triage_results(items)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["research_pointers"], [])

    def test_unknown_and_empty_result_no_invented_opportunities(self):
        result = triage_results([{"title": "", "url": "https://example.org"}])
        self.assertEqual(result, {"candidates": [], "research_pointers": []})
        self.assertIn("No usable search sources", format_triage(result))

    def test_limit_three_sources(self):
        items = [{"title": f"Call {i}", "url": f"https://fund.example.org/apply/{i}"}
                 for i in range(6)]
        self.assertEqual(len(triage_results(items)["candidates"]), 3)

    def test_generic_directory_signals_need_no_host_allowlist(self):
        self.assertEqual(
            classify_source(
                "Top VCs and investors", "https://independent.example/top-vcs-in-region"
            ),
            "directory",
        )
        self.assertEqual(official_source_likelihood("directory"), "unlikely")

    def test_rank_candidates_prefers_likely_sources_and_keeps_lane_diversity(self):
        candidates = [
            {"title": "Directory", "url": "https://one.example/list", "lane_id": "equity",
             "source_type": "directory", "discovery_stage": "initial"},
            {"title": "Application", "url": "https://two.example/apply", "lane_id": "grant",
             "source_type": "official_candidate", "discovery_stage": "followup"},
            {"title": "Loan page", "url": "https://three.example/apply", "lane_id": "debt",
             "source_type": "official_candidate", "discovery_stage": "initial"},
        ]

        ranked = rank_candidates(candidates, limit=3)

        self.assertEqual({item["lane_id"] for item in ranked}, {"equity", "grant", "debt"})
        self.assertEqual(ranked[0]["lane_id"], "debt")
        self.assertEqual(ranked[1]["lane_id"], "grant")


if __name__ == "__main__":
    unittest.main()
