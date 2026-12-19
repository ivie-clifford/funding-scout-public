"""Deep Research replay and reliability checks; no network access."""
import json
import os
from pathlib import Path
import sys
import unittest
from datetime import date

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from model_gateway import MockModelGateway
from provider_adapters import (
    ASI1Config, ASI1ModelGateway, ProviderAuthorizationError,
    ProviderIncompleteResponseError, ProviderParsingError, ProviderRateLimitError,
    ProviderSchemaError, ProviderTimeoutError,
)
from provider_discovery import compile_lane_query, extract_provider_signals
from research_contracts import FounderProfile, Money
from research_engine import ResearchEngine
from research_providers import MockTavilyProvider
from source_quality import classify_page_role, classify_source, clean_candidate_url, rank_candidates
from test_provider_adapters import FakeResponse, FakeSession


FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "m2c_ghana_replay.json").read_text())
TODAY = date(2026, 12, 15)


def profile_from_fixture():
    raw = FIXTURE["profile"]
    return FounderProfile(
        tuple(raw["operating_countries"]), raw["sector"], raw["stage"],
        funding_target=Money.from_mapping(raw["funding_target"], source="user_supplied"),
        funding_use=raw["funding_use"],
        preferred_instruments=tuple(raw["preferred_instruments"]),
    )


class PlanningAndSourceQualityTests(unittest.TestCase):
    def test_replay_queries_are_profile_grounded_without_unknown_assumptions(self):
        profile = profile_from_fixture()
        debt = compile_lane_query(profile, "debt", FIXTURE["model_plan"]["lanes"][2]["query"])
        self.assertIn("USD 500000", debt)
        self.assertIn(profile.stage, debt)
        self.assertIn(profile.sector, debt)
        self.assertIn(profile.funding_use, debt)
        self.assertNotIn("no collateral", debt.casefold())
        self.assertNotIn("revenue based", debt.casefold())

    def test_named_provider_direct_link_is_an_unverified_signal(self):
        text = FIXTURE["pages"]["https://directory.example/investors/seed"]
        signals = extract_provider_signals(
            text, parent_url="https://directory.example/investors/seed",
            lane_id="equity", instrument="equity",
        )
        self.assertEqual(signals[0]["name"], "Investor One")
        self.assertEqual(signals[0]["url"], "https://investor-one.example/investment-thesis")
        self.assertEqual(signals[0]["signal_type"], "direct_link")

    def test_secondary_article_source_attribution_becomes_bounded_named_signal(self):
        text = FIXTURE["pages"]["https://news.example/articles/finance-programme"]
        signals = extract_provider_signals(
            text, parent_url="https://news.example/articles/finance-programme",
            lane_id="debt", instrument="debt",
        )
        self.assertTrue(any(item["name"] == "Example Bank" for item in signals))
        self.assertTrue(all(item["signal_type"] == "named_mention" for item in signals))

    def test_page_role_and_url_normalization_avoid_low_value_content(self):
        video = "https://www.youtube.com/watch?v=resource123&utm_source=replay"
        self.assertEqual(clean_candidate_url(video), "https://www.youtube.com/watch?v=resource123")
        self.assertEqual(classify_source("Funding video", video), "media_or_navigation")
        editorial = "https://finance.example/post/top-financing-apps"
        self.assertEqual(classify_page_role("Financing apps", editorial), "provider_editorial")
        ranked = rank_candidates([
            {"title": "Video", "url": video, "source_type": "media_or_navigation", "lane_id": "a"},
            {"title": "Product", "url": "https://bank.example/financing/growth", "source_type": "provider_candidate", "lane_id": "b"},
            {"title": "Mandate", "url": "https://investor.example/investment-thesis", "source_type": "provider_candidate", "lane_id": "b"},
        ], limit=2)
        self.assertEqual([item["title"] for item in ranked], ["Mandate", "Product"])


class DiagnosticsAndReplayTests(unittest.TestCase):
    def test_provider_failure_classes_are_safe_and_actionable(self):
        cases = (
            (FakeResponse(status_code=401, payload={}), ProviderAuthorizationError, "authorization_failure"),
            (FakeResponse(status_code=429, payload={}), ProviderRateLimitError, "rate_limit"),
            (requests.Timeout("secret transport detail"), ProviderTimeoutError, "timeout"),
            (FakeResponse(payload={"usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}),
             ProviderIncompleteResponseError, "incomplete_response"),
            (FakeResponse(payload={"choices": [{"message": {"content": "{}"}}],
                                   "usage": {"prompt_tokens": "one", "completion_tokens": 1, "total_tokens": 2}}),
             ProviderSchemaError, "response_schema_failure"),
        )
        for response, error_type, code in cases:
            with self.subTest(code=code):
                gateway = ASI1ModelGateway(
                    ASI1Config("key", max_calls=1), session=FakeSession([response]),
                )
                with self.assertRaises(error_type):
                    gateway.complete("analyze", {})
                self.assertEqual(gateway.usage_report()["last_failure"]["code"], code)
                self.assertNotIn("secret transport detail", json.dumps(gateway.usage_report()))

    def test_usage_survives_downstream_content_parsing_failure(self):
        response = FakeResponse(payload={
            "choices": [{"message": {"content": "not-json"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 77, "total_tokens": 177},
        })
        gateway = ASI1ModelGateway(ASI1Config("key", max_calls=1), session=FakeSession([response]))
        with self.assertRaises(ProviderParsingError):
            gateway.complete("analyze", {})
        usage = gateway.usage_report()
        self.assertEqual(usage["completion_tokens_by_task"]["analyze"], 77)
        self.assertEqual(usage["last_failure"]["task"], "analyze")
        self.assertEqual(usage["last_failure"]["code"], "response_parsing_failure")
        self.assertEqual(usage["last_failure"]["field"], "$")

    def test_engine_exposes_safe_analysis_failure_class_and_preserves_results(self):
        profile = profile_from_fixture()
        plan = {"lanes": [FIXTURE["model_plan"]["lanes"][0]]}
        query = compile_lane_query(profile, "equity", plan["lanes"][0]["query"])
        url = "https://investor.example/investment-thesis"
        model = MockModelGateway({
            "plan": [plan], "investigate": [{"targets": []}],
            "analyze": [ProviderTimeoutError("private detail")],
        }, max_calls=3)
        provider = MockTavilyProvider(
            searches={query: [{"title": "Investment thesis", "url": url}]},
            pages={url: {"url": url, "raw_content": "We invest in seed-stage software companies."}},
        )
        result = ResearchEngine(model=model, provider=provider, today=TODAY).run(profile)
        failure = next(
            item for item in result.diagnostics
            if item["category"] == "model_failure" and item["task"] == "analyze"
        )
        self.assertEqual(failure["failure_class"], "timeout")
        self.assertNotIn("private detail", json.dumps(result.diagnostics))
        self.assertEqual(result.failure_code, "analysis_failed")
        self.assertTrue(result.brief.sources)
        self.assertTrue(result.brief.strategy_recommendations)

    def test_sanitized_replay_uses_reserved_followups_and_separate_quality_dimensions(self):
        profile = profile_from_fixture()
        plan = FIXTURE["model_plan"]
        grounded = {
            compile_lane_query(profile, lane["instruments"][0], lane["query"]):
                FIXTURE["initial_results"].get(lane["query"], [])
            for lane in plan["lanes"]
        }
        official = "https://investor-one.example/investment-thesis"
        followup = 'site:investor-one.example "Investor One" B2B fintech software seed investor investment thesis stage portfolio contact official'
        grounded[followup] = [{"title": "Investor One investment thesis", "url": official}]
        model = MockModelGateway({
            "plan": [plan], "investigate": [{"targets": []}], "analyze": [{"leads": []}],
        })
        pages = {
            url: {"url": url, "raw_content": text} for url, text in FIXTURE["pages"].items()
        }
        pages[official] = {"url": official, "raw_content": "We invest in seed-stage software companies."}
        result = ResearchEngine(
            model=model, provider=MockTavilyProvider(searches=grounded, pages=pages), today=TODAY,
        ).run(profile)
        followups = [item for item in result.diagnostics if item["category"] == "followup_search"]
        dimensions = {
            "retrieval_relevance": bool(result.brief.sources),
            "source_authority": any(source.official_source_likelihood == "likely" for source in result.brief.sources),
            "evidence_validation": len(result.brief.leads),
            "recommendation_usefulness": len(result.brief.strategy_recommendations),
        }
        self.assertTrue(followups)
        self.assertLessEqual(len(followups), 2)
        self.assertTrue(any(item["status"] == "completed" for item in followups))
        self.assertTrue(dimensions["retrieval_relevance"])
        self.assertEqual(dimensions["evidence_validation"], 0)
        self.assertGreater(dimensions["recommendation_usefulness"], 0)
        self.assertTrue(result.brief.incomplete)


if __name__ == "__main__":
    unittest.main()
