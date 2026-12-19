"""Offline contract and integration tests for the website Quick Scout service."""
import importlib.util
from pathlib import Path
import json
import os
import sys
import unittest
from unittest.mock import patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

from quick_scout_api import (
    API_SCHEMA_VERSION,
    InMemoryRateLimiter,
    MockQuickScoutProvider,
    QuickScoutApiAdapter,
    TavilyQuickScoutProvider,
)


def provider_factory(responses, captured):
    def factory():
        provider = MockQuickScoutProvider(responses)
        captured.append(provider)
        return provider
    return factory


# The checked funder list has its own tests; here only the live search is under test.
@patch("quick_scout_api._named_funder", lambda query: None)
@patch("quick_scout_api._funder_matches", lambda *args, **kwargs: [])
class QuickScoutApiTests(unittest.TestCase):
    def test_live_provider_contract_requests_broad_basic_candidate_pool(self):
        provider = TavilyQuickScoutProvider("offline-test-key")
        with patch("quick_scout_api.requests.post") as post:
            post.return_value.json.return_value = {"results": []}
            post.return_value.raise_for_status.return_value = None
            self.assertEqual(provider.search("natural language question", timeout=7), [])
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["query"], "natural language question")
        self.assertEqual(payload["search_depth"], "basic")
        self.assertEqual(payload["max_results"], 10)
        self.assertFalse(payload["include_answer"])

    def test_website_returns_up_to_five_ranked_research_leads(self):
        providers = []
        initial = [{
            "title": f"Provider{index} Climate Grant",
            "url": f"https://provider{index}.example/programmes/climate-grant",
            "content": "Applications are now open for climate startups in Ghana.",
        } for index in range(6)]
        response = QuickScoutApiAdapter(
            provider_factory([initial], providers)
        ).execute({"message": "Find grants for climate startups in Ghana"})
        self.assertEqual(response["status"], "completed")
        self.assertEqual(sum(len(value) for value in response["results"].values()), 5)
        self.assertEqual(response["usage"]["search_calls"], 2)  # Open web plus official sites.

    def test_frontend_json_fixtures_are_valid_and_versioned(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        request = json.loads((examples / "quick-scout-api-request.json").read_text())
        self.assertIn("message", request)
        for name in (
            "quick-scout-api-clarification-response.json",
            "quick-scout-api-results-response.json",
            "quick-scout-api-partial-response.json",
        ):
            payload = json.loads((examples / name).read_text())
            self.assertEqual(payload["schema_version"], API_SCHEMA_VERSION)
            self.assertEqual(
                set(payload["results"]),
                {"candidates", "monitoring_leads", "research_pointers"},
            )

    def test_generic_request_clarifies_without_search(self):
        providers = []
        adapter = QuickScoutApiAdapter(provider_factory([], providers))
        response = adapter.execute({"message": "Can you find funding for my business?"})
        self.assertEqual(response["schema_version"], API_SCHEMA_VERSION)
        self.assertEqual(response["status"], "needs_clarification")
        self.assertEqual(response["result_kind"], "clarification")
        self.assertEqual(response["usage"]["search_calls"], 0)
        self.assertIn("country", response["message"].casefold())

    def test_client_resubmitted_context_supports_followup_search(self):
        providers = []
        initial = [{
            "title": "Acme Climate Fund announcement",
            "url": "https://news.example.org/article/acme-climate",
            "content": "An article about the Acme Climate Fund.",
        }]
        followup = [{
            "title": "Acme Climate Fund applications",
            "url": "https://acme.example.org/apply/climate?round=2027",
            "content": "Applications are now open: the fund awards grants to agritech companies operating in Kenya.",
        }]
        response = QuickScoutApiAdapter(
            provider_factory([initial, followup], providers)
        ).execute({
            "message": "We are early-revenue and want grants only.",
            "conversation": [
                {"role": "user", "content": "Find funding for my agritech business in Kenya."},
                {"role": "assistant", "content": "Please add your stage and funding preference."},
            ],
        })
        self.assertEqual(response["status"], "completed")
        self.assertEqual(response["result_kind"], "funding_results")
        self.assertEqual(response["context"]["accepted_user_turns"], 2)
        self.assertTrue(response["context"]["client_must_resubmit_context"])
        self.assertEqual(response["usage"]["search_calls"], 2)
        self.assertEqual(len(response["results"]["candidates"]), 1)
        self.assertIn("round=2027", response["results"]["candidates"][0]["url"])

    def test_preparation_guidance_avoids_provider_calls(self):
        providers = []
        response = QuickScoutApiAdapter(provider_factory([], providers)).execute({
            "message": "Help me prepare a grant application and draft the work-plan section."
        })
        self.assertEqual(response["result_kind"], "guidance")
        self.assertEqual(response["usage"]["search_calls"], 0)
        self.assertIn("will not invent", response["message"])

    def test_followup_timeout_returns_honest_partial_results(self):
        providers = []
        initial = [{
            "title": "Acme Food Challenge report",
            "url": "https://news.example.org/article/acme-food",
            "content": "A report about the Acme Food Challenge, which offers grants to agritech businesses in Kenya.",
        }]
        response = QuickScoutApiAdapter(
            provider_factory([initial, requests.Timeout("offline timeout")], providers)
        ).execute({"message": "Find grants for an early-stage agritech business in Kenya."})
        self.assertEqual(response["status"], "partial")
        self.assertEqual(response["failure"], {"code": "followup_unavailable"})
        self.assertEqual(len(response["results"]["research_pointers"]), 1)
        self.assertIn("failed", response["message"].casefold())
        self.assertNotIn("offline timeout", str(response))

    def test_initial_provider_failure_is_sanitized(self):
        providers = []
        response = QuickScoutApiAdapter(
            provider_factory([requests.ConnectionError("secret provider detail")] * 2, providers)
        ).execute({"message": "Find grants for an early-stage agritech business in Kenya."})
        self.assertEqual(response["status"], "failed")
        self.assertEqual(response["failure"], {"code": "search_unavailable"})
        self.assertNotIn("secret provider detail", str(response))

    def test_request_validation_and_usage_ceiling(self):
        providers = []
        adapter = QuickScoutApiAdapter(provider_factory([], providers))
        invalid = adapter.execute({"message": "hello", "provider": "live"})
        self.assertEqual(invalid["failure"]["code"], "invalid_request")
        self.assertEqual(invalid["failure"]["field"], "provider")
        self.assertEqual(invalid["usage"]["search_calls"], 0)
        too_long = adapter.execute({"message": "x" * 2001})
        self.assertEqual(too_long["failure"]["category"], "limit_exceeded")

        provider = MockQuickScoutProvider([[], [], []])
        provider.search("one", timeout=7)
        provider.search("two", timeout=4)
        with self.assertRaisesRegex(RuntimeError, "search_call_limit"):
            provider.search("three", timeout=4)

    def test_rate_limit_is_enforced_before_provider_creation(self):
        current = [0.0]
        limiter = InMemoryRateLimiter(requests_per_minute=1, now=lambda: current[0])
        providers = []
        adapter = QuickScoutApiAdapter(provider_factory([], providers), rate_limiter=limiter)
        first = adapter.execute({"message": "Can you find funding for my business?"}, client_key="client")
        second = adapter.execute({"message": "Can you find funding for my business?"}, client_key="client")
        self.assertEqual(first["status"], "needs_clarification")
        self.assertEqual(second["failure"], {"code": "rate_limited"})
        self.assertEqual(len(providers), 1)

    def test_http_adapter_is_disabled_by_default_and_mockable_without_credentials(self):
        route = Path(__file__).resolve().parents[1] / "api" / "quick-scout.py"
        spec = importlib.util.spec_from_file_location("quick_scout_route", route)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        with patch.dict(os.environ, {}, clear=True):
            status, response = module.execute_http_payload(
                {"message": "Find grants for an early-stage agritech business in Kenya."},
                client_key="offline",
            )
        self.assertEqual(status, 503)
        self.assertEqual(response["failure"], {"code": "service_disabled"})
        with patch.dict(os.environ, {"QUICK_SCOUT_MOCK_MODE": "1"}, clear=True):
            status, response = module.execute_http_payload(
                {"message": "Find grants for an early-stage agritech business in Kenya."},
                client_key="mock-preview",
            )
        self.assertEqual(status, 200)
        self.assertEqual(response["status"], "completed")
        self.assertTrue(response["usage"]["mocked"])



class WorkLineTests(unittest.TestCase):
    def test_reply_says_how_long_the_search_took_and_what_it_checked(self):
        result = QuickScoutApiAdapter(provider_factory([[], []], [])).execute(
            {"message": "Find working capital for my growing business in Nigeria"})
        self.assertRegex(result["message"], r"^Searched for \d+\.\ds: checked 0 search results, kept 0 leads\. \d of these are from my checked list")


class SharedUsageGuardTests(unittest.TestCase):
    def setUp(self):
        route = Path(__file__).resolve().parents[1] / "api" / "quick-scout.py"
        spec = importlib.util.spec_from_file_location("guarded_quick_scout_route", route)
        self.route = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.route)
        env = patch.dict(os.environ, {
            "QUICK_SCOUT_API_ENABLED": "1",
            "UPSTASH_REDIS_REST_URL": "https://redis.example",
            "UPSTASH_REDIS_REST_TOKEN": "offline-token",
            "TAVILY_API_KEY": "offline-key",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_vercel_marketplace_credentials(self):
        with patch.dict(os.environ, {"KV_REST_API_URL": "https://marketplace.example", "KV_REST_API_TOKEN": "marketplace-token"}):
            guard = self.route.SharedUsageGuard()
            self.assertEqual(guard.url, "https://marketplace.example")
            self.assertEqual(guard.token, "marketplace-token")

    def test_missing_storage_fails_closed(self):
        with patch.dict(os.environ, {"UPSTASH_REDIS_REST_TOKEN": ""}), patch.object(self.route.requests, "post") as post:
            status, result = self.route.execute_http_payload({"message": "Find grants in Kenya"}, client_key="a")
        self.assertEqual(status, 503)
        self.assertEqual(result["failure"]["code"], "usage_guard_unavailable")
        post.assert_not_called()

    def test_hourly_limit_blocks_before_search(self):
        with patch.object(self.route.SharedUsageGuard, "allow", return_value=False), patch.object(self.route.TavilyQuickScoutProvider, "search") as search:
            status, result = self.route.execute_http_payload({"message": "Find grants in Kenya"}, client_key="a")
        self.assertEqual(status, 429)
        self.assertEqual(result["failure"]["code"], "rate_limited")
        search.assert_not_called()

    def test_daily_limit_blocks_provider(self):
        guard = self.route.SharedUsageGuard()
        provider = self.route.GuardedProvider(guard)
        with patch.object(guard, "allow_search", return_value=False), patch.object(self.route.TavilyQuickScoutProvider, "search") as search:
            with self.assertRaisesRegex(RuntimeError, "daily_budget_reached"):
                provider.search("query", timeout=7)
        search.assert_not_called()
        self.assertEqual(provider.calls, 0)

    def test_counter_failure_blocks_provider(self):
        guard = self.route.SharedUsageGuard()
        provider = self.route.GuardedProvider(guard)
        with patch.object(guard, "allow_search", side_effect=requests.Timeout), patch.object(self.route.TavilyQuickScoutProvider, "search") as search:
            with self.assertRaisesRegex(RuntimeError, "usage_guard_unavailable"):
                provider.search("query", timeout=7)
        search.assert_not_called()

    def test_shared_counter_command_and_windows(self):
        guard = self.route.SharedUsageGuard()
        with patch.object(self.route.time, "time", return_value=86401), patch.object(self.route.requests, "post") as post:
            post.return_value.json.return_value = {"result": 1}
            self.assertTrue(guard.allow("client"))
            self.assertEqual(post.call_args.kwargs["json"][2:], ["1", "funding-scout:ip:client:24", "10", "3600"])
            self.assertTrue(guard.allow_search())
            self.assertEqual(post.call_args.kwargs["json"][2:], ["1", "funding-scout:daily:1", "200", "86400"])
            post.return_value.json.return_value = {"result": 0}
            self.assertFalse(guard.allow_search())
            post.return_value.json.return_value = {"result": True}
            with self.assertRaises(RuntimeError):
                guard.allow_search()

    def test_each_provider_call_requires_reservation(self):
        guard = self.route.SharedUsageGuard()
        provider = self.route.GuardedProvider(guard)
        with patch.object(guard, "allow_search", side_effect=[True, False]) as reserve, patch.object(self.route.requests, "post") as post:
            post.return_value.json.return_value = {"results": []}
            self.assertEqual(provider.search("first", timeout=7), [])
            with self.assertRaisesRegex(RuntimeError, "daily_budget_reached"):
                provider.search("second", timeout=4)
            self.assertEqual(reserve.call_count, 2)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(provider.calls, 1)


if __name__ == "__main__":
    unittest.main()
