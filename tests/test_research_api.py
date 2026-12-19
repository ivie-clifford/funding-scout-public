"""Offline integration tests for the transport-neutral research API adapter."""
from datetime import date
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from model_gateway import MockModelGateway, ModelGatewayError
from research_api import API_SCHEMA_VERSION, ResearchApiAdapter
from research_engine import ResearchEngine, source_id_for_url
from research_providers import MockTavilyProvider


TODAY = date(2026, 12, 15)
URL = "https://examplefund.org/apply/agritech"
TEXT = "Applications are open. The programme provides USD 50000 in grant funding."


def profile_payload():
    return {
        "operating_countries": ["Kenya"],
        "sector": "agritech cold storage",
        "stage": "early revenue",
        "traction": "three operating pilots",
        "funding_target": {"value": "50000", "currency": "USD"},
        "funding_use": "solar cold-chain equipment",
        "preferred_instruments": ["grant"],
        "excluded_instruments": ["debt"],
        "constraints": {
            "annual_revenue": None,
            "matching_funds": None,
            "repayment_capacity": None,
            "collateral_available": None,
        },
    }


def claim(claim_id, kind, value, quote):
    return {
        "claim_id": claim_id, "kind": kind, "value": value,
        "source_id": source_id_for_url(URL), "quote": quote,
    }


def engine_factory(*, analyze=None, search_failure=False):
    query = "current agritech grant"
    plan = {"lanes": [{
        "lane_id": "grant", "purpose": "grant discovery",
        "query": query, "instruments": ["grant"],
    }]}
    model = MockModelGateway({
        "plan": [plan],
        "analyze": [analyze if analyze is not None else {"leads": []}],
    })
    searches = {
        query: TimeoutError("offline provider failure") if search_failure else [{
            "title": "Example Fund Agritech Grant", "url": URL,
            "content": "Applications are open.",
        }],
    }
    provider = MockTavilyProvider(
        searches=searches,
        pages={URL: {"url": URL, "raw_content": TEXT}},
    )

    def factory(sink):
        return ResearchEngine(
            model=model, provider=provider, event_sink=sink,
            attested_hosts=frozenset({"examplefund.org"}), today=TODAY,
        )

    return factory, model, provider


class ResearchApiIntegrationTests(unittest.TestCase):
    def test_success_returns_json_safe_progress_and_evidence_backed_brief(self):
        analysis = {"leads": [{
            "title": "Example Fund Agritech Grant", "instrument": "grant",
            "claims": [
                claim("a1", "availability", "page_says_open", "Applications are open."),
                claim(
                    "a2", "funding_amount", {"value": "50000", "currency": "USD"},
                    "The programme provides USD 50000 in grant funding.",
                ),
            ],
        }]}
        factory, model, provider = engine_factory(analyze=analysis)
        streamed = []

        response = ResearchApiAdapter(factory).execute(
            profile_payload(), progress_sink=streamed.append,
        )

        self.assertEqual(response["schema_version"], API_SCHEMA_VERSION)
        self.assertEqual(response["status"], "completed")
        self.assertFalse(response["partial"])
        self.assertIsNone(response["failure"])
        self.assertEqual(response["result"]["profile"]["funding_target"]["currency"], "USD")
        self.assertEqual(response["result"]["leads"][0]["instrument"], "grant")
        self.assertEqual(response["result"]["leads"][0]["claims"][1]["value"]["value"], "50000")
        self.assertEqual(streamed, response["progress"])
        self.assertEqual(response["progress"][0]["stage"], "accepted")
        self.assertEqual(response["progress"][-1]["stage"], "completed")
        self.assertEqual((len(model.calls), len(provider.search_calls)), (2, 1))

    def test_analysis_failure_returns_sources_progress_and_failure_code(self):
        factory, _, provider = engine_factory(analyze=ModelGatewayError("offline failure"))

        response = ResearchApiAdapter(factory).execute(profile_payload())

        self.assertEqual(response["status"], "partial_failure")
        self.assertTrue(response["partial"])
        self.assertEqual(response["failure"], {"code": "analysis_failed"})
        self.assertEqual(len(response["result"]["sources"]), 1)
        self.assertEqual(response["result"]["leads"], [])
        self.assertTrue(response["result"]["incomplete"])
        self.assertEqual(response["progress"][-1]["status"], "partial")
        self.assertEqual(len(provider.search_calls), 1)

    def test_search_failure_returns_strategy_brief_without_funding_claims(self):
        factory, _, _ = engine_factory(search_failure=True)

        response = ResearchApiAdapter(factory).execute(profile_payload())

        self.assertEqual(response["status"], "partial_failure")
        self.assertEqual(response["failure"], {"code": "search_failed"})
        self.assertTrue(response["partial"])
        self.assertEqual(response["result"]["sources"], [])
        self.assertEqual(response["result"]["leads"], [])
        self.assertTrue(response["result"]["strategy_recommendations"])

    def test_invalid_profile_fails_before_engine_or_provider_creation(self):
        calls = []

        def forbidden_factory(_sink):
            calls.append(True)
            raise AssertionError("engine must not be constructed")

        payload = profile_payload()
        payload["funding_target"] = {"value": "not-money", "currency": "USD"}
        streamed = []
        response = ResearchApiAdapter(forbidden_factory).execute(
            payload, progress_sink=streamed.append,
        )

        self.assertEqual(calls, [])
        self.assertEqual(response["status"], "failed")
        self.assertEqual(response["failure"], {"code": "invalid_profile"})
        self.assertEqual(response["diagnostics"][0]["field"], "funding_target")
        self.assertEqual(response["diagnostics"][0]["validation_category"], "invalid_money")
        self.assertEqual(streamed, response["progress"])
        self.assertNotIn("not-money", str(response))

    def test_profile_contract_rejects_non_text_fields_and_unknown_properties(self):
        def forbidden_factory(_sink):
            raise AssertionError("engine must not be constructed")

        cases = (
            ("sector", 123, "sector", "type_mismatch"),
            ("preferred_instruments", "grant", "preferred_instruments", "type_mismatch"),
            ("unexpected", "value", "unexpected", "unsupported_field"),
        )
        for field, value, expected_field, category in cases:
            with self.subTest(field=field):
                payload = profile_payload()
                payload[field] = value
                response = ResearchApiAdapter(forbidden_factory).execute(payload)
                diagnostic = response["diagnostics"][0]
                self.assertEqual(response["failure"], {"code": "invalid_profile"})
                self.assertEqual(diagnostic["field"], expected_field)
                self.assertEqual(diagnostic["validation_category"], category)

    def test_adapter_failure_is_sanitized(self):
        def failing_factory(_sink):
            raise RuntimeError("secret internal detail")

        response = ResearchApiAdapter(failing_factory).execute(profile_payload())

        self.assertEqual(response["failure"], {"code": "adapter_failed"})
        self.assertNotIn("secret internal detail", str(response))


if __name__ == "__main__":
    unittest.main()
