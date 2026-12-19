"""Deep Research structured-response and planning recovery tests."""
from datetime import date
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from model_gateway import MockModelGateway
from provider_adapters import (
    ASI1Config, ASI1ModelGateway, ProviderAuthorizationError,
    ProviderIncompleteResponseError, ProviderParsingError, ProviderSchemaError,
)
from provider_discovery import compile_lane_query
from research_contracts import FounderProfile, Money, ResearchLimits
from research_engine import ResearchEngine
from research_providers import MockTavilyProvider
from test_provider_adapters import FakeResponse, FakeSession, asi_response


TODAY = date(2026, 12, 15)
OFFICIAL_URL = "https://capital.example/apply/current"


def profile(*, preferences=("equity", "grant", "debt", "blended_finance")):
    return FounderProfile(
        ("Ghana",), "B2B fintech software", "seed",
        funding_target=Money("500000", "USD", source="user_supplied"),
        funding_use="regional expansion and product development",
        preferred_instruments=preferences,
    )


def response_with_content(content, *, finish_reason="stop", prompt=775, completion=425):
    return FakeResponse(payload={
        "choices": [{
            "message": {"role": "assistant", "content": json.dumps(content)},
            "finish_reason": finish_reason,
        }],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        },
    })


class StructuredResponseDiagnosticsTests(unittest.TestCase):
    def test_missing_plan_list_reports_safe_field_level_diagnostic_and_usage(self):
        gateway = ASI1ModelGateway(
            ASI1Config("key", max_calls=1),
            session=FakeSession([response_with_content({"rationale": "omitted lanes"})]),
        )
        with self.assertRaises(ProviderSchemaError) as caught:
            gateway.complete("plan", {"profile": {"sensitive": "not logged"}})

        self.assertEqual(caught.exception.validation_stage, "task_schema")
        self.assertEqual(caught.exception.validation_field, "lanes")
        self.assertEqual(caught.exception.validation_category, "missing_field")
        usage = gateway.usage_report()
        self.assertEqual(usage["total_tokens"], 1200)
        self.assertEqual(usage["last_failure"]["field"], "lanes")
        self.assertNotIn("sensitive", json.dumps(usage))

    def test_non_array_plan_list_and_non_object_root_are_distinguished(self):
        cases = (
            ({"lanes": {}}, "lanes", "type_mismatch"),
            ([], "$", "type_mismatch"),
        )
        for content, field, category in cases:
            with self.subTest(field=field):
                gateway = ASI1ModelGateway(
                    ASI1Config("key", max_calls=1),
                    session=FakeSession([response_with_content(content)]),
                )
                with self.assertRaises(ProviderSchemaError) as caught:
                    gateway.complete("plan", {})
                self.assertEqual(caught.exception.validation_field, field)
                self.assertEqual(caught.exception.validation_category, category)

    def test_output_limit_is_incomplete_not_schema_failure_and_usage_survives(self):
        gateway = ASI1ModelGateway(
            ASI1Config("key", max_calls=1),
            session=FakeSession([response_with_content({"lanes": []}, finish_reason="length")]),
        )
        with self.assertRaises(ProviderIncompleteResponseError) as caught:
            gateway.complete("plan", {})
        self.assertEqual(caught.exception.validation_field, "choices[0].finish_reason")
        self.assertEqual(caught.exception.validation_category, "output_truncated")
        self.assertEqual(gateway.usage_report()["completion_tokens_by_task"]["plan"], 425)

    def test_task_specific_instruction_requires_unwrapped_top_level_array(self):
        session = FakeSession([asi_response({"lanes": []})])
        gateway = ASI1ModelGateway(ASI1Config("key", max_calls=1), session=session)
        gateway.complete("plan", {})
        instruction = session.calls[0][1]["json"]["messages"][0]["content"]
        self.assertIn('Return this shape: {"lanes":[', instruction)
        self.assertIn("no markdown, commentary, code fence or task-name wrapper", instruction)
        self.assertNotIn('Return this shape: {"leads":[', instruction)

    def test_investigation_and_analysis_root_fields_use_same_diagnostics(self):
        for task, required in (("investigate", "targets"), ("analyze", "leads")):
            with self.subTest(task=task):
                gateway = ASI1ModelGateway(
                    ASI1Config("key", max_calls=1),
                    session=FakeSession([response_with_content({})]),
                )
                with self.assertRaises(ProviderSchemaError) as caught:
                    gateway.complete(task, {})
                self.assertEqual(caught.exception.validation_field, required)
                self.assertEqual(caught.exception.validation_stage, "task_schema")


class DeterministicPlanningRecoveryTests(unittest.TestCase):
    def _provider(self, founder):
        searches = {
            compile_lane_query(founder, instrument): []
            for instrument in founder.preferred_instruments
        }
        searches[compile_lane_query(founder, founder.preferred_instruments[0])] = [{
            "title": "Current capital programme", "url": OFFICIAL_URL,
            "content": "Applications are open.",
        }]
        return MockTavilyProvider(
            searches=searches,
            pages={OFFICIAL_URL: {"url": OFFICIAL_URL, "raw_content": "Applications are open."}},
        )

    def test_schema_failure_recovers_from_founder_preferences_without_extra_model_call(self):
        founder = profile()
        error = ProviderSchemaError(
            "safe", stage="task_schema", field="lanes", category="missing_field",
        )
        model = MockModelGateway({"plan": [error], "analyze": [{"leads": []}]})
        provider = self._provider(founder)

        result = ResearchEngine(model=model, provider=provider, today=TODAY).run(founder)

        self.assertEqual(result.status, "completed")
        self.assertEqual(len(model.calls), 2)
        self.assertEqual(len(provider.search_calls), 4)
        self.assertEqual(
            [lane.instruments[0] for lane in result.brief.plan.lanes],
            list(founder.preferred_instruments),
        )
        self.assertTrue(all("collateral" not in lane.query.casefold() for lane in result.brief.plan.lanes))
        recovery = next(item for item in result.diagnostics if item["category"] == "planning_recovery")
        self.assertEqual(recovery["additional_model_calls"], 0)
        self.assertEqual(recovery["trigger"], "response_schema_failure")
        planning = [event for event in result.events if event.stage == "planning"][-1]
        self.assertEqual(planning.status, "partial")
        self.assertTrue(any("deterministic plan" in warning for warning in result.brief.warnings))

    def test_m2d_shaped_http_failure_recovers_and_preserves_all_usage(self):
        founder = profile(preferences=("grant",))
        session = FakeSession([
            response_with_content({"rationale": "lanes were omitted"}),
            asi_response({"leads": []}, prompt=200, completion=100, total=300),
        ])
        gateway = ASI1ModelGateway(ASI1Config("key", max_calls=3), session=session)
        result = ResearchEngine(
            model=gateway, provider=self._provider(founder), today=TODAY,
        ).run(founder)
        self.assertEqual(result.status, "completed")
        usage = gateway.usage_report()
        self.assertEqual(usage["calls"], 2)
        self.assertEqual(usage["prompt_tokens"], 975)
        self.assertEqual(usage["completion_tokens"], 525)
        self.assertEqual(usage["failures_by_task"]["plan"], {"response_schema_failure": 1})
        self.assertEqual(usage["last_failure"]["field"], "lanes")

    def test_parsing_and_incomplete_response_failures_are_recoverable(self):
        founder = profile(preferences=("grant",))
        errors = (
            ProviderParsingError("safe", stage="model_content", field="$", category="invalid_json"),
            ProviderIncompleteResponseError(
                "safe", stage="model_content", field="choices[0].finish_reason",
                category="output_truncated",
            ),
        )
        for error in errors:
            with self.subTest(code=error.diagnostic_code):
                model = MockModelGateway({"plan": [error], "analyze": [{"leads": []}]})
                result = ResearchEngine(
                    model=model, provider=self._provider(founder), today=TODAY,
                ).run(founder)
                self.assertEqual(result.status, "completed")
                self.assertTrue(any(
                    item["category"] == "planning_recovery" and item["status"] == "completed"
                    for item in result.diagnostics
                ))

    def test_semantically_invalid_lane_array_uses_same_bounded_recovery(self):
        founder = profile(preferences=("grant",))
        model = MockModelGateway({
            "plan": [{"lanes": [{
                "lane_id": "bad", "purpose": "bad lane", "query": "generic funding",
                "instruments": "grant",
            }]}],
            "analyze": [{"leads": []}],
        })
        result = ResearchEngine(
            model=model, provider=self._provider(founder), today=TODAY,
        ).run(founder)
        failure = next(item for item in result.diagnostics if item["category"] == "model_failure")
        self.assertEqual(failure["failure_class"], "planning_validation_failure")
        self.assertEqual(failure["validation_field"], "lanes")
        lane_validation = next(
            item for item in result.diagnostics if item["category"] == "plan_lane_validation"
        )
        self.assertEqual(lane_validation["rejection_counts"], {"instruments_type_mismatch": 1})
        self.assertEqual(result.status, "completed")

    def test_recovery_respects_exhausted_model_budget(self):
        founder = profile(preferences=("grant",))
        error = ProviderSchemaError(
            "safe", stage="task_schema", field="lanes", category="type_mismatch",
        )
        limits = ResearchLimits(max_model_calls=1)
        model = MockModelGateway({"plan": [error]}, max_calls=1)
        result = ResearchEngine(
            model=model, provider=self._provider(founder), limits=limits, today=TODAY,
        ).run(founder)
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(result.status, "partial_failure")
        self.assertEqual(result.failure_code, "analysis_failed")
        self.assertTrue(result.brief.sources)

    def test_no_preferences_and_nonresponse_failures_remain_unrecoverable(self):
        cases = (
            (
                profile(preferences=()),
                ProviderSchemaError(
                    "safe", stage="task_schema", field="lanes", category="missing_field",
                ),
            ),
            (profile(preferences=("grant",)), ProviderAuthorizationError("safe")),
        )
        for founder, error in cases:
            with self.subTest(code=error.diagnostic_code, preferences=founder.preferred_instruments):
                model = MockModelGateway({"plan": [error]})
                provider = MockTavilyProvider(searches={}, pages={})
                result = ResearchEngine(model=model, provider=provider, today=TODAY).run(founder)
                self.assertEqual(result.status, "failed")
                self.assertEqual(result.failure_code, "planning_failed")
                self.assertEqual(provider.search_calls, [])

    def test_valid_plan_positive_control_does_not_invoke_recovery(self):
        founder = profile(preferences=("grant",))
        query = compile_lane_query(founder, "grant", "current grant programme")
        model = MockModelGateway({
            "plan": [{"lanes": [{
                "lane_id": "grant", "purpose": "grant discovery",
                "query": "current grant programme", "instruments": ["grant"],
            }]}],
            "analyze": [{"leads": []}],
        })
        provider = MockTavilyProvider(
            searches={query: [{"title": "Current programme", "url": OFFICIAL_URL}]},
            pages={OFFICIAL_URL: {"url": OFFICIAL_URL, "raw_content": "Applications are open."}},
        )
        result = ResearchEngine(model=model, provider=provider, today=TODAY).run(founder)
        self.assertEqual(result.status, "completed")
        self.assertFalse(any(item["category"] == "planning_recovery" for item in result.diagnostics))
        self.assertEqual([event.status for event in result.events if event.stage == "planning"][-1], "completed")


if __name__ == "__main__":
    unittest.main()
