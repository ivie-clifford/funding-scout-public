"""Controlled offline positive-control evaluation; no provider calls."""
import json
import os
from pathlib import Path
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from model_gateway import MockModelGateway
from research_contracts import FounderProfile, Money
from research_engine import ResearchEngine, source_id_for_url
from research_evaluation import evaluate_positive_control
from research_providers import MockTavilyProvider


class PositiveControlEvaluationTests(unittest.TestCase):
    def test_known_fixture_scores_dimensions_separately(self):
        fixture = json.loads(
            (Path(__file__).parent / "fixtures" / "positive_control_capital_provider.json").read_text()
        )
        profile_data = fixture["profile"]
        profile = FounderProfile(
            tuple(profile_data["operating_countries"]), profile_data["sector"], profile_data["stage"],
            profile_data["traction"],
            funding_target=Money.from_mapping(profile_data["funding_target"], source="user_supplied"),
            funding_use=profile_data["funding_use"],
            preferred_instruments=tuple(profile_data["preferred_instruments"]),
        )
        source = fixture["source"]
        source_id = source_id_for_url(source["url"])
        analysis = fixture["analysis"]
        for lead in analysis["leads"]:
            for claim in lead["claims"]:
                claim["source_id"] = source_id
        model = MockModelGateway({
            "plan": [{"lanes": [{
                "lane_id": "debt_route", "purpose": "financing product",
                "query": fixture["query"], "instruments": ["debt"],
            }]}],
            "analyze": [analysis],
        })
        provider = MockTavilyProvider(
            searches={fixture["query"]: [{"title": source["title"], "url": source["url"]}]},
            pages={source["url"]: {"url": source["url"], "raw_content": source["raw_content"]}},
        )
        result = ResearchEngine(
            model=model, provider=provider,
            attested_hosts=frozenset({"capital-provider.example"}),
            today=date(2026, 12, 14),
        ).run(profile)

        report = evaluate_positive_control(result, fixture["expected"])

        self.assertTrue(report.passed)
        self.assertTrue(report.retrieval_relevance.passed)
        self.assertTrue(report.source_authority.passed)
        self.assertTrue(report.evidence_validation.passed)
        self.assertTrue(report.recommendation_usefulness.passed)
        self.assertEqual(len(provider.search_calls), 1)

    def test_missing_source_fails_retrieval_without_faking_other_success(self):
        from research_contracts import ResearchResult

        report = evaluate_positive_control(
            ResearchResult("failed", ()),
            {"source_url": "https://example.org/", "page_role": "formal_call",
             "authority_status": "human_attested_official"},
        )

        self.assertFalse(report.passed)
        self.assertFalse(report.retrieval_relevance.passed)
        self.assertFalse(report.source_authority.passed)
