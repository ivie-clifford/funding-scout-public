"""Offline tests for the single-file hosted discovery path; no real API calls."""
import ast
from concurrent.futures import ThreadPoolExecutor, wait
import json
import logging
import time
from datetime import date, datetime
import difflib
from pathlib import Path
import re
import unicodedata
import unittest
from unittest.mock import patch
from urllib.parse import unquote_plus, urlsplit, urlunsplit

SOURCE = Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "quick_scout_v2_acceptance.json"
REPLAY_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "quick_scout_tavily_replay.json"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
NAMES = {"search_query", "_normalize_flexible_preferences", "named_signal", "official_followup_query",
         "extract_exclusions", "_host_matches",
         "_source_segments", "_readable", "_around", "_clean_text", "_assess_evidence", "_stated_funding_types", "_historical_financing_transaction", "_activity_terms", "_mentions_term",
         "_without_name", "_founder_details", "_discovery_query", "_is_customer_finance", "_official_domains", "_official_source", "_official_evidence", "_limited_to_other_countries", "_limited_to_other_regions", "_latest_year", "_call_window", "_search_both", "_is_adoption_finance", "_without_bank_names", "_is_list_page", "_is_programme_name", "_named_programmes", "_programme_evidence", "_names_specific_offer", "_funding_type_text", "_widening_note", "_sentence", "_join_words", "_entity_forms", "_entity_matches",
         "_fully_unquote", "_safe_redirect_value", "_filtered_query", "_clean_candidate_url",
         "_brand_domain_match", "_publisher_suffix_only_match", "_page_role", "classify_source", "triage_results",
         "format_triage", "_search_sync", "_run_search_pipeline", "readable_title", "is_procurement",
         "is_generic_resource", "evidence_notes", "_excluded_result",
         "_relevance_score", "_relevance_summary", "_source_label", "_uncertainty_text",
         "_lead_next_action", "_needs_followup", "guidance_reply", "availability_status",
         "_explicit_deadline_date", "_programme_title_profile", "_same_programme_variant",
         "_funding_research_signal", "_content_named_signal",
         "fallback_guidance", "named_programme_research_request",
         "preparation_task_request", "clarification_reply", "_has_activity", "_fix_generic_typos", "_named_funder", "_distinct_funder_names", "_named_funder_text", "_current_note",
         "_bare_host", "_covers", "_work_done", "_only_useful_leads", "_radar_line",
         "_has_stage_or_revenue", "_has_funding_preference", "equity_free_preference",
         "requested_geography", "_fact", "_quoted", "_rank", "_checked_item", "_live_item", "_short_answer", "_closing_notes", "_item_lines", "_timing_note", "_pressed", "_whole", "_future_date", "_next_step", "_same_programme", "_reach", "_bare_words", "_plain_country", "_normalized_geography", "_geography_conflicts", "_titled_for_another_country", "_known_country", "_country_answer"}
# Select only pure helpers and deterministic classification constants.
NODES = [
    node for node in TREE.body
    if (isinstance(node, ast.FunctionDef) and node.name in NAMES)
    or (isinstance(node, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id.startswith("_") for t in node.targets
    ))
]
class FakeResponse:
    def __init__(self, results):
        self.results = results
    def raise_for_status(self):
        return None
    def json(self):
        return {"results": self.results}

class FakeRequests:
    class RequestException(Exception):
        pass
    def __init__(self, responses):
        self.responses = list(responses)
        self.queries = []
        self.payloads = []
    def post(self, url, headers, json, timeout):
        self.queries.append(json["query"])
        self.payloads.append(json)
        assert timeout == (7 if len(self.queries) == 1 else 4)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return FakeResponse(result)

class SearchPathTests(unittest.TestCase):
    def build_scope(self, responses):
        import os
        fake = FakeRequests(responses)
        scope = {"unicodedata": unicodedata, "difflib": difflib, "datetime": datetime, "re": re, "json": json, "ThreadPoolExecutor": ThreadPoolExecutor, "wait": wait, "date": date, "unquote_plus": unquote_plus,
                 "urlsplit": urlsplit, "urlunsplit": urlunsplit, "MAX_QUERY_LENGTH": 240,
                 "logging": logging, "time": time, "os": os, "requests": fake, "frozenset": frozenset}
        exec(compile(ast.Module(body=NODES, type_ignores=[]), str(SOURCE), "exec"), scope)
        return scope, fake

    def test_query_preserves_profile_and_prioritizes_funding(self):
        scope, _ = self.build_scope([])
        cases = [
            ("I run an early-stage electric mobility company in Nigeria providing battery-swapping infrastructure for electric motorcycles. Find currently open grants and non-dilutive funding opportunities. Exclude loans and equity investments. Prioritize official application sources.", ["Nigeria", "electric mobility", "early-stage", "grants", "non-dilutive"], ["loans", "equity investments"]),
            ("We run a seed-stage agriculture company in Kenya. Find grants. Exclude loans.", ["Kenya", "seed-stage", "agriculture", "grants"], ["loans"]),
            ("Find equity investment for a growth-stage fintech in Brazil.", ["equity investment", "growth-stage", "fintech", "Brazil"], []),
        ]
        for prompt, required, excluded in cases:
            with self.subTest(prompt=prompt):
                query = scope["search_query"](prompt)
                self.assertLessEqual(len(query), 240)
                for word in required:
                    self.assertIn(word, query)
                for word in excluded:
                    self.assertNotIn(word, query)
        self.assertTrue(scope["search_query"](cases[0][0]).startswith("I run an early-stage"))
        self.assertTrue(scope["search_query"](cases[2][0]).startswith("Find equity investment"))
        self.assertIn("battery-swapping infrastructure", scope["search_query"](cases[0][0]))
        self.assertNotIn("funding providers programmes investment", scope["search_query"](cases[0][0]))

    def test_founder_question_is_preserved_for_initial_discovery(self):
        scope, _ = self.build_scope([])
        prompt = (
            "Are there any equity-free funding programs or pitch competitions "
            "for women-led startups in South Africa?"
        )
        self.assertEqual(scope["search_query"](prompt, ("equity",)), prompt)

    def test_basic_search_retrieves_ten_candidates_but_displays_at_most_five(self):
        sources = [
            {
                "title": f"Acme Climate Challenge {index}",
                "url": f"https://acme{index}.example.org/programmes/challenge",
                "content": "A climate challenge for startups.",
            }
            for index in range(12)
        ]
        scope, fake = self.build_scope([sources, []])
        cards = {}
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            scope["_search_sync"]("Find climate challenges in Ghana", card_results=cards)
        self.assertEqual(fake.payloads[0]["search_depth"], "basic")
        self.assertEqual(fake.payloads[0]["max_results"], 10)
        self.assertLessEqual(sum(len(value) for value in cards.values()), 5)

    def test_long_named_programmes_survive_without_becoming_official(self):
        scope, _ = self.build_scope([])
        title = (
            "African Women Founders Can Now Apply for SAFIRI’s 2026 "
            "Pitch n Rise Competition - We like Tech"
        )
        result = scope["triage_results"]([{
            "title": title,
            "url": "https://example-news.test/story/safiri-pitch",
            "content": "Women-led startups in South Africa may be relevant. Deadline was 10 May 2026.",
        }], query="equity-free pitch competitions for women-led startups in South Africa")
        leads = result["monitoring_leads"] + result["research_pointers"]
        self.assertEqual(len(leads), 1)
        self.assertNotEqual(leads[0]["source_type"], "official_candidate")
        self.assertIn("SAFIRI", leads[0]["named_signal"])
        self.assertNotIn("We like Tech", leads[0]["named_signal"])

    def test_publisher_suffix_does_not_establish_programme_ownership(self):
        scope, _ = self.build_scope([])
        source_type = scope["classify_source"](
            "Harbour Bank Women in Tech Incubator - Opportunity Desk",
            "https://opportunitydesk.example/programmes/women-in-tech",
        )
        self.assertEqual(source_type, "programme_page")

    def test_permissive_discovery_retains_unfamiliar_capital_research(self):
        scope, _ = self.build_scope([])
        items = [
            {
                "title": "Koru Ventures",
                "url": "https://koruventures.example/about",
                "content": "We back early-stage founders with seed capital.",
            },
            {
                "title": "Regional growth finance update",
                "url": "https://regionalfinance.example/news/update",
                "content": "The development finance provider announced financing for small businesses.",
            },
            {
                "title": "New private equity vehicle announced",
                "url": "https://market-report.example/article/new-vehicle",
                "content": "A private equity firm announced a new investment vehicle for growth companies.",
            },
            {
                "title": "Founder capital announcement",
                "url": "https://linkedin.com/posts/example-123",
                "content": "An investor announced seed funding for women-led startups.",
            },
            {
                "title": "Capital mandate",
                "url": "https://provider.example/files/mandate.pdf",
                "content": "",
            },
        ]
        result = scope["triage_results"](
            items, query="growth funding for women-led startups", max_results=5,
        )
        leads = (
            result["candidates"] + result["monitoring_leads"]
            + result["research_pointers"]
        )
        self.assertEqual(len(leads), 5)
        self.assertTrue(any(lead["title"] == "Koru Ventures" for lead in leads))
        self.assertTrue(any(lead["url"].endswith("mandate.pdf") for lead in leads))
        self.assertTrue(any(lead["source_type"] == "social" for lead in leads))
        self.assertTrue(all(lead["availability"] == "unknown" for lead in leads))

    def test_mixed_instrument_sources_survive_but_confirmed_exclusions_do_not(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {
                "title": "Grants, loans and equity funding options for founders",
                "url": "https://capital-guide.example/funding/options",
                "content": "The guide covers grants, loans and equity funding routes.",
            },
            {
                "title": "Acme private equity fund",
                "url": "https://acme.example/private-equity/fund",
                "content": "The fund provides private equity investment.",
            },
        ], query="funding options for founders", exclusions=("equity",))
        leads = result["candidates"] + result["research_pointers"]
        self.assertEqual([lead["title"] for lead in leads], [
            "Grants, loans and equity funding options for founders",
        ])

    def test_upcoming_programme_is_a_monitoring_lead_without_invented_dates(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([{
            "title": "Acme Women Founders Programme coming soon",
            "url": "https://acme.example/programmes/women-founders",
            "content": "Applications are not yet open. More information is coming soon.",
        }], query="funding for women founders")
        self.assertFalse(result["candidates"])
        self.assertEqual(result["monitoring_leads"][0]["availability"], "upcoming")
        rendered = scope["format_triage"](result)
        self.assertIn("upcoming programme", rendered)
        self.assertIn("opening date", rendered)

    def test_followup_target_uses_wider_first_pass_pool(self):
        initial = [
            {
                "title": "Analysis",
                "url": f"https://publisher{index}.example/article/funding",
                "content": "Funding analysis for women-led climate startups in Ghana.",
            }
            for index in range(3)
        ] + [{
            "title": "Koru Women Founders Fund",
            "url": "https://koru.example/about",
            "content": "Seed capital for founders.",
        }]
        scope, fake = self.build_scope([initial, []])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            scope["_search_sync"]("funding for women-led climate startups in Ghana")
        self.assertEqual(len(fake.queries), 2)
        self.assertTrue(fake.queries[1].startswith('"Koru Women Founders Fund"'))

    def test_five_useful_leads_are_returned_without_padding(self):
        scope, _ = self.build_scope([])
        items = [{
            "title": f"Capital provider {index}",
            "url": f"https://provider{index}.example/investments",
            "content": "Seed investment for climate startups.",
        } for index in range(6)] + [{
            "title": "Unrelated cooking article",
            "url": "https://publisher.example/recipes/stew",
            "content": "A recipe and restaurant review.",
        }]
        result = scope["triage_results"](
            items, query="seed funding for climate startups", max_results=5,
        )
        leads = (
            result["candidates"] + result["monitoring_leads"]
            + result["research_pointers"]
        )
        self.assertEqual(len(leads), 5)
        self.assertFalse(any("cooking" in lead["title"] for lead in leads))

    def test_followup_does_not_chase_unrelated_company_news(self):
        scope, _ = self.build_scope([])
        query = scope["search_query"]("Nigeria electric mobility battery-swapping infrastructure grants")
        followup = scope["official_followup_query"](query, [{"title": "Spiro raises equity", "source_type": "secondary_report"}])
        self.assertIn("Nigeria", followup)
        self.assertIn("investment mandate", followup)
        self.assertIn("battery-swapping", followup)
        self.assertIn("grants", followup)
        self.assertNotIn("Spiro", followup)
        self.assertLessEqual(len(followup), 240)

    def test_instrument_specific_query_preserves_context_after_exclusions(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["us_saas_equity"]
        scope, _ = self.build_scope([])
        query = scope["search_query"](fixture["prompt"])
        self.assertTrue(query.startswith("We are a revenue-generating"))
        for term in ("US-based", "SaaS", "revenue-generating", "equity funding"):
            self.assertIn(term, query)
        for term in ("grants", "loans", "accelerators"):
            self.assertNotIn(term, query)

        trailing = scope["search_query"](
            "Find funding for a Kenya agritech business, excluding loans and equity, and prioritize grants for idea-stage companies."
        )
        self.assertIn("Kenya", trailing)
        self.assertIn("agritech", trailing)
        self.assertIn("grants", trailing)
        self.assertIn("idea-stage", trailing)
        self.assertNotIn("loans", trailing)
        self.assertNotIn(" equity ", " " + trailing + " ")

        comma_transition = scope["search_query"](
            "US SaaS company seeking funding, no debt, seeking equity investment."
        )
        self.assertTrue(comma_transition.startswith("US SaaS company"))
        self.assertIn("equity investment", comma_transition)
        self.assertNotIn("debt", comma_transition)

    def test_secondary_sources_trigger_single_official_followup(self):
        first = [{"title": "Acme Climate Fund — funding article", "url": "https://news.example.org/article/story"}]
        second = [{"title": "Funder Foundation Grant Programme", "url": "https://funder.example.org/apply/2026"}]
        scope, fake = self.build_scope([first, second])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("Nigeria mobility funding")
        self.assertEqual(len(fake.queries), 2)
        self.assertIn('"Acme Climate Fund"', fake.queries[1])
        self.assertIn("Funding leads", result)
        self.assertIn("Research leads", result)
        self.assertIn("not independent verification", result)

    def test_named_followup_has_no_curated_domain_filter(self):
        first = [{"title": "Acme Food Systems Challenge — directory", "url": "https://directory.example.org/listing/acme"}]
        second = [{"title": "Acme Food Systems Challenge", "url": "https://acme.example.org/apply/food-systems"}]
        scope, fake = self.build_scope([first, second])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("Kenya agritech grants")
        self.assertNotIn("include_domains", fake.payloads[0])
        self.assertNotIn("include_domains", fake.payloads[1])
        self.assertIn('"Acme Food Systems Challenge"', fake.queries[1])
        self.assertIn("Acme Food Systems Challenge", result)
        self.assertEqual(len(fake.queries), 2)

    def test_profile_grounded_followup_keeps_requested_geography(self):
        scope, _ = self.build_scope([])
        query = scope["official_followup_query"](
            "open grant funding application women-led climate startup",
            [],
            "South Africa",
        )
        self.assertIn("South Africa", query)
        self.assertIn("women-led climate startup", query)

    def test_official_likelihood_is_distinct_from_intermediary_role(self):
        scope, _ = self.build_scope([])
        self.assertEqual(
            scope["classify_source"](
                "Acme Capital investment mandate", "https://acmecapital.example/investments/mandate"
            ),
            "official_candidate",
        )
        self.assertEqual(
            scope["classify_source"](
                "Acme Capital — funding directory", "https://fundinghub.example/directory/acme"
            ),
            "directory",
        )
        self.assertEqual(
            scope["classify_source"](
                "Acme Food Challenge via Funding Hub", "https://fundinghub.example/funding/acme"
            ),
            "intermediary",
        )
        self.assertEqual(
            scope["classify_source"](
                "Acme Capital funding update", "https://facebook.com/acme/posts/1"
            ),
            "social",
        )

    def test_unknown_initial_candidate_uses_reserved_followup(self):
        source = [{"title": "Funder Foundation Direct Call", "url": "https://funder.example.org/calls/2026"}]
        followup = [{
            "title": "Funder Foundation Direct Call",
            "url": "https://funder.example.org/calls/2026",
            "content": "Applications are now open.",
        }]
        scope, fake = self.build_scope([source, followup])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("mobility")
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("current window and your eligibility still need confirmation", result)

    def test_actionable_provider_candidate_skips_followup(self):
        source = [{
            "title": "Funder Foundation Direct Call",
            "url": "https://funder.example.org/calls/2026",
            "content": "Applications are now open.",
        }]
        scope, fake = self.build_scope([source])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            scope["_search_sync"]("mobility")
        self.assertEqual(len(fake.queries), 1)

    def test_provider_editorial_is_not_an_application_candidate(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([{
            "title": "Acme announces its Climate Founders Challenge",
            "url": "https://acme.example/news-insights/2026/climate-founders-challenge",
            "content": "Acme describes the challenge in a news article.",
        }])
        self.assertFalse(result["candidates"])
        self.assertEqual(result["research_pointers"][0]["source_type"], "provider_editorial")
        self.assertEqual(result["research_pointers"][0]["source_authority"], "provider_owned_likely")
        followup = scope["official_followup_query"](
            "women-led climate funding",
            result["research_pointers"],
            "South Africa",
        )
        self.assertTrue(followup.startswith('"Acme'))
        self.assertIn("official", followup)
        self.assertIn("application", followup)

    def test_generic_brand_words_do_not_promote_aggregator(self):
        scope, _ = self.build_scope([])
        self.assertFalse(scope["_brand_domain_match"](
            "Harbour Bank Women in Tech | All Enterprise Africa",
            "allenterprise.africa",
        ))
        self.assertNotEqual(scope["classify_source"](
            "Harbour Bank Women in Tech | All Enterprise Africa",
            "https://allenterprise.africa/programs/harbour-bank-women-in-tech",
        ), "official_candidate")

    def test_past_deadlines_are_closed_monitoring_leads(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([{
            "title": "Acme Climate Challenge 2025",
            "url": "https://acme.example/programmes/climate-2025",
            "content": "Applications close September 30, 2025.",
        }])
        self.assertFalse(result["candidates"])
        self.assertEqual(result["monitoring_leads"][0]["availability"], "closed")

    def test_programme_variants_group_but_rounds_and_semantic_urls_remain(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "SAFIRI Pitch n Rise 2026 Competition", "url": "https://source-one.example/article/safiri"},
            {"title": "SAFIRI launches Pitch n Rise 2026 for founders", "url": "https://source-two.example/news/safiri"},
            {"title": "SAFIRI Pitch n Rise 2027 Competition", "url": "https://source-three.example/article/safiri"},
            {"title": "Regional Call", "url": "https://funder.example/apply?round=one"},
            {"title": "Regional Call", "url": "https://funder.example/apply?round=two"},
        ], max_results=6)
        leads = result["candidates"] + result["monitoring_leads"] + result["research_pointers"]
        titles = [lead["title"] for lead in leads]
        self.assertEqual(sum("2026" in title for title in titles), 1)
        self.assertEqual(sum("2027" in title for title in titles), 1)
        self.assertEqual(sum("Regional Call" == title for title in titles), 2)

    def test_four_synthetic_responses_replay_with_conservative_roles(self):
        fixture = json.loads(REPLAY_FIXTURE.read_text(encoding="utf-8"))
        scope, _ = self.build_scope([])
        responses = fixture["responses"]
        replayed = {}
        for name, value in responses.items():
            results = responses[value["same_as"]] if isinstance(value, dict) else value
            replayed[name] = scope["triage_results"](
                results,
                query=scope["search_query"](fixture["query"], ("equity",)),
                exclusions=("equity",),
                geography="South Africa",
            )
            total = sum(len(replayed[name][key]) for key in (
                "candidates", "monitoring_leads", "research_pointers"
            ))
            self.assertLessEqual(total, 5)
        for name in ("A_basic_3", "B_basic_10"):
            self.assertFalse(any(
                "allenterprise.africa" in lead["url"]
                for lead in replayed[name]["candidates"]
            ))
        basic_ten_titles = [
            lead["title"]
            for key in ("candidates", "monitoring_leads", "research_pointers")
            for lead in replayed["B_basic_10"][key]
        ]
        self.assertTrue(any("SAFIRI" in title for title in basic_ten_titles))
        self.assertTrue(any("Harbour Bank" in title for title in basic_ten_titles))
        self.assertEqual(sum("SAFIRI" in title for title in basic_ten_titles), 1)
        self.assertFalse(any(
            lead["source_type"] == "official_candidate"
            for key in ("candidates", "monitoring_leads", "research_pointers")
            for lead in replayed["B_basic_10"][key]
        ))
        advanced = replayed["C_advanced_10"]
        meadowtech = next(
            lead for lead in advanced["research_pointers"]
            if "meadowtech.com" in lead["url"]
        )
        self.assertEqual(meadowtech["source_type"], "provider_editorial")
        self.assertTrue(any(
            "Harbour Bank" in lead["title"]
            for lead in advanced["monitoring_leads"]
        ))
        self.assertEqual(replayed["C_advanced_10"], replayed["D_advanced_answer"])

    def test_two_weak_searches_are_not_presented_as_applications(self):
        first = [{"title": "Acme Growth Fund — Listing", "url": "https://grantindex.example/g/lead"}]
        second = [{"title": "Beta Mobility Fund — directory", "url": "https://startuphub.example/funding/opportunities/nigeria"}]
        scope, fake = self.build_scope([first, second])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("funding")
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("Research leads", result)
        self.assertNotIn("Funding leads", result)

    def test_followup_failure_preserves_initial_results(self):
        first = [{"title": "Acme Climate Fund — report", "url": "https://news.example.org/article/story"}]
        scope, fake = self.build_scope([first, FakeRequests.RequestException("timeout")])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("Nigeria mobility funding")
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("Acme Climate Fund", result)
        self.assertIn("follow-up search failed", result)

    def test_invalid_initial_response_stops_without_second_request(self):
        scope, fake = self.build_scope([None])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("funding")
        self.assertEqual(len(fake.queries), 1)
        self.assertIn("invalid", result)

    def test_initial_provider_error_propagates_to_safe_handler_boundary(self):
        scope, fake = self.build_scope([FakeRequests.RequestException("authorization")])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            with self.assertRaises(FakeRequests.RequestException):
                scope["_search_sync"]("Ghana fintech funding")
        self.assertEqual(len(fake.queries), 1)
        hosted_source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("Live search is temporarily unavailable", hosted_source)
        self.assertIn('timeout=60 if os.getenv("FUNDING_SCOUT_AI_DISCOVERY") == "1" else _SEARCH_LIMIT', hosted_source)
        self.assertIn("_SEARCH_LIMIT = 12 ", hosted_source)

    def test_pdf_titles_and_procurement(self):
        scope, _ = self.build_scope([])
        url = "https://example.org/uploads/2025/09/BRIGHT-Kenya-MBG-Termsheet.pdf"
        result = scope["triage_results"]([
            {"title": url, "url": url},
            {"title": "Supply delivery installation", "url": "https://example.org/supply-delivery-installation.pdf"},
        ])
        self.assertEqual(len(result["research_pointers"]), 1)
        lead = result["research_pointers"][0]
        self.assertEqual(lead["title"], "BRIGHT Kenya MBG Termsheet")
        self.assertEqual(lead["source_type"], "unclassified")
        self.assertEqual(scope["format_triage"](result).count(url), 1)

    def test_generic_resources_filtered_preserving_programme_documents(self):
        scope, _ = self.build_scope([])
        items = [
            {"title": "Grant Proposal Template — Free Sample PDF & Word", "url": "https://example.org/tools/proposal-generator/grant-proposal"},
            {"title": "Sample grant proposal", "url": "https://example.org/sample.pdf"},
            {"title": "Writing help", "url": "https://example.org/grant%20proposal%20examples"},
            {"title": "Innovation grant application guidelines", "url": "https://funder.example.org/apply/guidelines"},
            {"title": "Programme termsheet", "url": "https://funder.example.org/termsheet.pdf"},
            {"title": "Programme application form template", "url": "https://funder.example.org/forms/application.pdf"},
        ]
        result = scope["triage_results"](items)
        self.assertEqual({x["url"] for x in result["candidates"] + result["research_pointers"]}, {x["url"] for x in items[3:]})
        self.assertNotIn("Proposal Template", scope["format_triage"](result))

    def test_only_generic_resources_returns_honest_empty_result(self):
        items = [{"title": "Grant proposal generator", "url": "https://example.org/tool"}]
        scope, fake = self.build_scope([items, items])
        cards = {}
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("Kenya grants", card_results=cards)
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("didn't find a useful source", result)
        self.assertFalse(cards.get("candidates"))
        self.assertFalse(cards.get("research_pointers"))

    def test_guidance_routes_common_requests_without_search(self):
        scope, fake = self.build_scope([])
        guide = scope["guidance_reply"]
        clarify = scope["clarification_reply"]
        for message in ("Hello!", "Help me find funding", "Find funding for my business"):
            self.assertIn("You can ask me things like:", guide(message))
        self.assertIsNone(guide("I need funding for my startup"))
        self.assertIn("pre-revenue", clarify("I need funding for my startup"))
        self.assertIn("country of operation", guide("Hello"))
        self.assertIn("cannot verify", guide("Check my eligibility"))
        self.assertIsNone(guide("I run an early-stage agritech company in Kenya. Find grants; exclude loans."))
        self.assertIsNone(guide("Find equity investment for a growth-stage fintech in Brazil."))
        self.assertEqual(fake.queries, [])

    def test_application_preparation_and_eligibility_do_not_trigger_discovery(self):
        scope, fake = self.build_scope([])
        guide = scope["guidance_reply"]
        preparation = guide("Help me prepare a grant application for my Ghana agritech company")
        self.assertIn("help you prepare or draft", preparation)
        self.assertIn("generic proposal skeleton", preparation)
        self.assertIn("programme name or official URL", preparation)
        self.assertIn("will not invent", preparation)
        budget = guide("Write a budget justification for the Horizon Europe application")
        self.assertIn("structure a budget justification", budget)
        self.assertIn("will not invent amounts", budget)
        eligibility = guide("Am I eligible for this programme?")
        self.assertIn("Formal eligibility can only be assessed", eligibility)
        self.assertIn("cannot verify the provider's decision", eligibility)
        self.assertEqual(fake.queries, [])

    def test_preparation_task_takes_priority_but_explicit_research_still_searches(self):
        scope, _ = self.build_scope([])
        self.assertEqual(
            scope["preparation_task_request"](
                "Draft the intended use of funds for the Acme Growth Programme"
            ),
            "application_drafting",
        )
        self.assertIsNotNone(scope["guidance_reply"](
            "Draft the intended use of funds for the Acme Growth Programme"
        ))
        research = "Find the official requirements for the Acme Growth Programme in Kenya"
        self.assertIsNone(scope["preparation_task_request"](research))
        self.assertIsNone(scope["guidance_reply"](research))
        self.assertIsNone(scope["clarification_reply"](research))

    def test_named_programme_research_precedes_generic_eligibility_guidance(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["named_programme_research"]
        scope, _ = self.build_scope([])
        prompt = fixture["prompt"]
        self.assertTrue(scope["named_programme_research_request"](prompt))
        self.assertIsNone(scope["guidance_reply"](prompt))
        self.assertEqual(scope["search_query"](prompt), prompt)
        self.assertEqual(scope["requested_geography"](prompt), "Kenya")
        self.assertFalse(scope["named_programme_research_request"]("Am I eligible for funding?"))
        self.assertFalse(scope["named_programme_research_request"]("Am I eligible for this programme?"))

    def test_open_ended_eligibility_discovery_uses_existing_context(self):
        scope, fake = self.build_scope([])
        prompts = (
            "We're a climate tech company in Ghana developing plastic recycling technology. Can you help me check whether we'd be eligible for any green innovation funds?",
            "We operate in Kenya and provide solar cold storage. Which grants could we qualify for?",
        )
        for prompt, country in zip(prompts, ("Ghana", "Kenya")):
            with self.subTest(country=country):
                self.assertEqual(scope["requested_geography"](prompt), country)
                self.assertIsNone(scope["guidance_reply"](prompt))
                self.assertIsNone(scope["clarification_reply"](prompt))
        missing_country = "Which grants might my recycling company be eligible for?"
        self.assertIsNone(scope["guidance_reply"](missing_country))
        self.assertIn("country", scope["clarification_reply"](missing_country))
        self.assertIn("Formal eligibility", scope["guidance_reply"]("Am I eligible for this programme?"))
        self.assertEqual(fake.queries, [])

    def test_named_research_bypasses_broad_ai_discovery_and_retains_target(self):
        prompt = "Find the official application page and eligibility requirements for Acme Growth Programme in Kenya."
        initial = [{"title": "Other Climate Programme — directory", "url": "https://directory.example.org/listing/other", "content": "Funding programme information."}]
        official_url = "https://acmegrowth.org/apply/kenya?country=KE"
        official = [{"title": "Acme Growth Programme", "url": official_url,
                     "content": "Applications are open. Applicants must be registered businesses in Kenya."}]
        scope, fake = self.build_scope([initial, official])
        scope["_ai_completion"] = lambda *args: self.fail("Named research must not invoke AI planning")
        scope["run_ai_discovery"] = lambda *args, **kwargs: self.fail("Named research must not run broad discovery")
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test", "FUNDING_SCOUT_AI_DISCOVERY": "1"}):
            result = scope["_search_sync"](prompt, geography="Kenya")
        self.assertEqual(len(fake.queries), 2)
        self.assertEqual(fake.queries[0], prompt)
        self.assertIn("Acme Growth Programme", fake.queries[1])
        self.assertIn("Kenya", fake.queries[1])
        self.assertIn(official_url, result)
        self.assertIn("not independent verification", result)
        self.assertIn("eligibility", result)

    def test_named_research_with_no_results_gives_specific_verification_step(self):
        scope, fake = self.build_scope([[], []])
        prompt = "Find the official application page and eligibility requirements for Acme Growth Programme in Kenya."
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test", "FUNDING_SCOUT_AI_DISCOVERY": "1"}):
            result = scope["_search_sync"](prompt, geography="Kenya")
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("current official application route", result)
        self.assertIn("current deadline and mandatory eligibility requirements", result)
        self.assertNotIn("Let's narrow your search", result)

    def test_open_discovery_still_uses_experimental_path_when_enabled(self):
        scope, fake = self.build_scope([])
        calls = []
        scope["_ai_completion"] = lambda diagnostics: object()
        scope["run_ai_discovery"] = lambda query, search, completion, **kwargs: calls.append(query) or []
        prompt = "Find grants for a recycling company in Ghana."
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test", "FUNDING_SCOUT_AI_DISCOVERY": "1"}):
            scope["_search_sync"](prompt, geography="Ghana")
        self.assertEqual(calls, [prompt])
        self.assertEqual(fake.queries, [])

    def test_acceptance_fixture_preserves_affirmative_non_equity_language(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        scope, _ = self.build_scope([])
        for key in ("equity_free", "explicit_exclusions"):
            prompt = fixture[key]["prompt"]
            with self.subTest(key=key):
                query = scope["search_query"](prompt)
                self.assertIn("equity-free", query)
                self.assertNotIn("open grant funding application", query)
        self.assertEqual(
            scope["extract_exclusions"](fixture["equity_free"]["prompt"]),
            ("equity",),
        )
        self.assertEqual(
            scope["extract_exclusions"](fixture["explicit_exclusions"]["prompt"]),
            ("loan", "equity"),
        )
        assessed = scope["triage_results"](
            fixture["explicit_exclusions"]["results"],
            query="Kenya agritech grants",
            exclusions=("loan", "equity"),
        )
        self.assertEqual([lead["title"] for lead in assessed["candidates"]], [
            "Example Foundation Equity-Free Agritech Grant"
        ])

    def test_equity_free_excludes_equity_investment_not_incidental_wording(self):
        scope, _ = self.build_scope([])
        prompt = "Find equity-free funding for women-led startups in South Africa"
        exclusions = scope["extract_exclusions"](prompt)
        self.assertEqual(exclusions, ("equity",))
        result = scope["triage_results"]([
            {
                "title": "Acme Foundation Equity-Free Grant",
                "url": "https://acmefoundation.org/grants/women",
                "content": "Non-equity support for women-led businesses.",
            },
            {
                "title": "Acme Ventures Equity Investment",
                "url": "https://acmeventures.org/investments/women",
                "content": "We provide equity investment to women-led startups.",
            },
        ], query=scope["search_query"](prompt, exclusions), exclusions=exclusions)
        leads = result["candidates"] + result["research_pointers"]
        self.assertEqual([lead["title"] for lead in leads], [
            "Acme Foundation Equity-Free Grant"
        ])

    def test_incidental_excluded_terms_do_not_discard_relevant_primary_route(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["us_saas_equity"]
        scope, fake = self.build_scope([fixture["initial"], fixture["followup"]])
        exclusions = scope["extract_exclusions"](fixture["prompt"])
        self.assertEqual(exclusions, ("loan", "grant", "accelerator"))
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"](
                scope["search_query"](fixture["prompt"]), exclusions=exclusions
            )
        self.assertEqual(len(fake.queries), 2)
        self.assertIn("Example Ventures Investment Criteria", result)
        self.assertIn("Funding leads", result)

    def test_excluded_route_is_filtered_when_title_or_offering_is_primary(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {
                "title": "Example Bank Growth Loan",
                "url": "https://examplebank.org/financing/growth",
                "content": "Capital for software companies.",
            },
            {
                "title": "Example Bank Business Finance",
                "url": "https://examplebank.org/financing/business",
                "content": "Apply for a loan for working capital.",
            },
        ], exclusions=("loan",))
        self.assertFalse(result["candidates"])
        self.assertFalse(result["research_pointers"])

    def test_grants_only_and_explicit_geography_filter_incompatible_results(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["kenya_grants_only"]
        scope, _ = self.build_scope([])
        exclusions = scope["extract_exclusions"](fixture["prompt"])
        self.assertEqual(
            exclusions,
            ("loan", "equity", "accelerator", "competition", "training"),
        )
        geography = scope["requested_geography"](fixture["prompt"])
        self.assertEqual(geography, "Kenya")
        result = scope["triage_results"](
            fixture["results"],
            query=scope["search_query"](fixture["prompt"]),
            exclusions=exclusions,
            geography=geography,
        )
        leads = result["candidates"] + result["monitoring_leads"] + result["research_pointers"]
        self.assertEqual([lead["title"] for lead in leads], [
            "Example Kenya Foundation Agritech Grant"
        ])

    def test_a_title_for_one_country_beats_a_funder_with_africa_in_its_name(self):
        scope, _ = self.build_scope([])
        conflicts = scope["_geography_conflicts"]
        for title, content, place in (
            ("growth nigeria sme window round 2", "Africa Example Challenge Fund. For SMEs in Kano.", "Kenya"),
            ("South Africa SME Fund", "Example fund.", "Kenya"),
            ("Ghana Growth Fund", "We also work in Kenya and Uganda.", "Kenya"),
        ):
            self.assertTrue(conflicts(title, content, place), title)
        for title, content, place in (
            ("Nigeria and Kenya Agritech Fund", "Example.", "Kenya"),
            ("Africa Fund, Nigeria hub", "Example.", "Kenya"),
            ("Fund launches in Nigeria", "Open to companies in Kenya and Nigeria.", "Kenya"),
            ("Nigeria Fund", "Africa.", "West Africa"),
            ("Niger Delta grant", "Open in Africa.", "Nigeria"),
            ("DRC grant", "Example.", "Democratic Republic of the Congo"),
            ("Cape Verde fund", "Example.", "Cabo Verde"),
        ):
            self.assertFalse(conflicts(title, content, place), title)

    def test_geography_filter_requires_explicit_conflicting_restriction(self):
        scope, _ = self.build_scope([])
        self.assertFalse(scope["_geography_conflicts"](
            "Global Food Systems Fund", "Supports agritech founders worldwide.", "Kenya"
        ))
        self.assertFalse(scope["_geography_conflicts"](
            "Regional Agritech Fund", "Applicants must be based in East Africa.", "Kenya"
        ))
        self.assertFalse(scope["_geography_conflicts"](
            "Global Agritech Fund", "The provider is based in India and invests worldwide.", "Kenya"
        ))
        self.assertTrue(scope["_geography_conflicts"](
            "Agriculture Grant", "Companies must be registered in the United States.", "Kenya"
        ))
        self.assertTrue(scope["_geography_conflicts"](
            "Research Grant", "Open only to U.S. small businesses.", "Kenya"
        ))
        self.assertTrue(scope["_geography_conflicts"](
            "Enterprise Programme", "Open to Indian startups.", "Kenya"
        ))
        self.assertEqual(
            scope["requested_geography"]("Kenya agritech grants only for an early-stage startup"),
            "Kenya",
        )
        self.assertEqual(
            scope["requested_geography"](
                "I run an electric mobility company in Nigeria providing battery services."
            ),
            "Nigeria",
        )
        self.assertEqual(
            scope["requested_geography"]("An agritech business operating in kenya seeking grants."),
            "kenya",
        )

    def test_path_alone_does_not_establish_provider_ownership(self):
        scope, _ = self.build_scope([])
        self.assertEqual(
            scope["classify_source"](
                "Regional Innovation Grant", "https://unrelated.example/apply/regional"
            ),
            "programme_page",
        )
        result = scope["triage_results"]([{
            "title": "Regional Innovation Grant",
            "url": "https://unrelated.example/apply/regional",
        }])
        self.assertFalse(result["candidates"])
        self.assertEqual(result["research_pointers"][0]["source_authority"], "ownership_unverified")
        self.assertEqual(
            scope["classify_source"](
                "Example Foundation Grant Programme",
                "https://apply.examplefoundation.org/programmes/grant",
            ),
            "official_candidate",
        )

    def test_closed_programme_is_monitoring_lead_not_current_opportunity(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([{
            "title": "Example Foundation Grant — applications closed",
            "url": "https://examplefoundation.org/programmes/grant",
            "content": "Applications are closed. The next round has not been announced.",
        }])
        self.assertFalse(result["candidates"])
        self.assertEqual(result["monitoring_leads"][0]["availability"], "closed")
        rendered = scope["format_triage"](result)
        self.assertIn("Opportunities to monitor", rendered)
        self.assertIn("appears closed", rendered)

    def test_unknown_and_explicitly_open_availability_remain_distinct(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "Alpha Foundation Grant", "url": "https://alphafoundation.org/grants/alpha"},
            {"title": "Beta Foundation Grant", "url": "https://betafoundation.org/grants/beta", "content": "Applications are now open."},
        ])
        statuses = {lead["title"]: lead["availability"] for lead in result["candidates"]}
        self.assertEqual(statuses["Alpha Foundation Grant"], "unknown")
        self.assertEqual(statuses["Beta Foundation Grant"], "potentially_actionable")

    def test_closed_and_intermediary_fixture_uses_reserved_followup(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["weak_initial_sources"]
        scope, fake = self.build_scope([fixture["initial"], fixture["followup"]])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "offline-test"}):
            result = scope["_search_sync"]("Kenya agritech grants")
        self.assertEqual(len(fake.queries), 2)
        self.assertTrue(fake.queries[1].startswith('"Example Food Challenge"'))
        self.assertIn("Funding leads", result)
        self.assertIn("Opportunities to monitor", result)

    def test_no_result_guidance_acknowledges_context_and_explicit_exclusions(self):
        scope, _ = self.build_scope([])
        result = scope["format_triage"](
            {"candidates": [], "monitoring_leads": [], "research_pointers": []},
            query="Kenya agritech grants",
            exclusions=("loan", "equity"),
        )
        self.assertIn("didn't find a useful source", result)
        self.assertIn("explicit exclusions (loan, equity)", result)
        self.assertIn("does not mean no suitable funding exists", result)
        self.assertIn("next message", result)
        self.assertIn("What stage", result)

    def test_idea_stage_no_result_guidance_is_context_specific(self):
        scope, _ = self.build_scope([])
        result = scope["format_triage"](
            {"candidates": [], "monitoring_leads": [], "research_pointers": []},
            query="funding providers programmes investment Nigeria unregistered idea-stage agribusiness",
        )
        self.assertIn("individuals, teams or pre-incorporation ventures", result)
        self.assertIn("idea competitions", result)
        self.assertIn("requirements as unknown", result)

    def test_eligibility_without_programme_explains_two_honest_routes(self):
        scope, _ = self.build_scope([])
        result = scope["guidance_reply"](
            "I run a recycling company in Ghana. Am I eligible for funding?"
        )
        self.assertIn("specific programme's official rules", result)
        self.assertIn("If you have a programme in mind", result)
        self.assertIn("If you want discovery instead", result)
        self.assertIn("registration and revenue status", result)

    def test_evidence_excerpt_is_readable_and_bounded(self):
        scope, _ = self.build_scope([])
        long_condition = "Applicants must " + "provide independently verifiable operating evidence " * 8 + "."
        notes = scope["evidence_notes"]("Up to USD 25,000. " + long_condition)
        self.assertTrue(notes[0].startswith("Reported amount — "))
        self.assertTrue(notes[1].startswith("Eligibility — "))
        self.assertLessEqual(len(notes[1].split(" — ", 1)[1]), 150)
        self.assertTrue(notes[1].endswith("…"))

    def test_next_steps_distinguish_candidates_and_pointers(self):
        scope, _ = self.build_scope([])
        candidate = scope["triage_results"]([{"title": "Funder Foundation Grant", "url": "https://funder.example.org/apply/"}])
        pointer = scope["triage_results"]([{"title": "Acme Growth Fund — directory", "url": "https://startuphub.example/directory/acme"}])
        self.assertIn("Provider ownership looks plausible", scope["format_triage"](candidate))
        self.assertIn("find its official page", scope["format_triage"](pointer))
        self.assertIn("Funding leads", scope["format_triage"](candidate))

    def test_natural_generic_requests(self):
        scope, _ = self.build_scope([])
        guide = scope["guidance_reply"]
        clarify = scope["clarification_reply"]
        for message in ("I need funding for my start up", "Can you help me raise money?", "I'm looking for investors", "I don't know what funding I need", "Could you please find grants for our company?"):
            with self.subTest(message=message):
                self.assertIsNone(guide(message))
                self.assertIn("pre-revenue", clarify(message))
        for message in ("Find grants for solar cold storage in Kenya", "Find equity investment for a growth-stage fintech in Brazil"):
            self.assertIsNone(guide(message))
            self.assertIsNone(clarify(message))

    def test_generic_clarification_then_supplied_context_searches(self):
        scope, _ = self.build_scope([])
        clarify = scope["clarification_reply"]
        first = clarify("I need funding for my business")
        self.assertIn("Which country", first)
        self.assertIn("What your business does", first)
        followup = (
            "We operate in Kenya and provide solar cold storage to small farms. "
            "We are generating revenue and want non-dilutive funding."
        )
        self.assertIsNone(clarify(followup))
        query = scope["search_query"](
            followup, scope["extract_exclusions"](followup)
        )
        self.assertIn("Kenya", query)
        self.assertIn("solar cold storage", query)

    def test_unregistered_idea_stage_nigeria_request_searches_and_guides_honestly(self):
        scope, _ = self.build_scope([])
        prompt = (
            "I have an unregistered, idea-stage agribusiness in Nigeria and need funding."
        )
        self.assertIsNone(scope["clarification_reply"](prompt))
        query = scope["search_query"](prompt, scope["extract_exclusions"](prompt))
        self.assertIn("Nigeria", query)
        self.assertIn("unregistered", query)
        guidance = scope["fallback_guidance"](query)
        self.assertIn("individuals, teams or pre-incorporation ventures", guidance)
        self.assertIn("requirements as unknown", guidance)

    def test_equivalent_sources_deduplicated(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "Funding programme", "url": "https://www.example.org/apply/"},
            {"title": "Funding programme", "url": "https://example.org/apply?utm_source=test"},
            {"title": "Funding programme", "url": "https://example.org/programme"},
            {"title": "Other programme", "url": "https://example.org/other"},
        ])
        self.assertEqual(len(result["candidates"] + result["research_pointers"]), 2)
        self.assertEqual(scope["format_triage"](result).count("Funding programme"), 1)

    def test_same_named_programme_is_deduplicated_across_sources(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {
                "title": "Acme Women Founders Challenge",
                "url": "https://acme.example.org/programmes/women-founders",
                "content": "Applications are open for women-led startups.",
            },
            {
                "title": "Acme Women Founders Challenge",
                "url": "https://fundingdirectory.example/listing/acme-women",
                "content": "A listing for the Acme programme.",
            },
        ])
        leads = (
            result["candidates"] + result["monitoring_leads"]
            + result["research_pointers"]
        )
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["url"], "https://acme.example.org/programmes/women-founders")

    def test_semantic_query_and_fragment_routes_remain_distinct(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "Apply now", "url": "https://funder.example.org/apply?call_id=77"},
            {"title": "Apply now", "url": "https://funder.example.org/apply?call_id=88"},
            {"title": "Regional call", "url": "https://funder.example.org/programme#west-africa"},
            {"title": "Regional call", "url": "https://funder.example.org/programme#east-africa"},
        ], max_results=6)
        urls = {lead["url"] for lead in result["candidates"] + result["research_pointers"]}
        self.assertEqual(urls, {
            "https://funder.example.org/apply?call_id=77",
            "https://funder.example.org/apply?call_id=88",
            "https://funder.example.org/programme#west-africa",
            "https://funder.example.org/programme#east-africa",
        })

    def test_tracking_variants_still_deduplicate(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "Call 77", "url": "https://funder.example.org/apply?call_id=77&utm_source=one"},
            {"title": "Call 77", "url": "https://funder.example.org/apply?call_id=77&utm_source=two"},
        ])
        leads = result["candidates"] + result["research_pointers"]
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["url"], "https://funder.example.org/apply?call_id=77")

    def test_rank_then_deduplicate_and_respect_exclusions(self):
        scope, _ = self.build_scope([])
        items = [
            {"title": "Acme Loan for Agribusiness", "url": "https://acme.example.org/apply/loan", "content": "A loan for Kenya companies."},
            {"title": "Acme Grant Programme", "url": "https://acme.example.org/blog/grant", "content": "Kenya agritech grant."},
            {"title": "Acme Grant Programme", "url": "https://acme.example.org/apply/grant", "content": "Kenya agritech grant."},
            {"title": "Generic Facebook post", "url": "https://facebook.com/posts/123"},
        ]
        result = scope["triage_results"](
            items, query="Kenya agritech grants", exclusions=("loan",), max_results=3,
        )
        leads = result["candidates"] + result["research_pointers"]
        self.assertEqual([lead["url"] for lead in leads], ["https://acme.example.org/apply/grant"])

    def test_fewer_than_three_useful_results_are_not_padded(self):
        scope, _ = self.build_scope([])
        result = scope["triage_results"]([
            {"title": "Acme Agritech Programme", "url": "https://acme.example.org/apply/agritech"},
            {"title": "Generic article", "url": "https://publisher.example/blog/article"},
            {"title": "Social post", "url": "https://facebook.com/posts/123"},
        ], query="Kenya agritech grants")
        self.assertEqual(len(result["candidates"] + result["research_pointers"]), 1)

    def test_evidence_supported_amount_deadline_and_condition(self):
        scope, _ = self.build_scope([])
        content = (
            "Selected businesses may receive up to USD 50,000. "
            "Applications close 31 January 2027. Applicants must operate in an eligible market."
        )
        result = scope["triage_results"]([{
            "title": "Acme Innovation Programme",
            "url": "https://acme.example.org/apply/innovation",
            "content": content,
        }])
        notes = result["candidates"][0]["evidence_notes"]
        self.assertEqual(len(notes), 3)
        rendered = scope["format_triage"](result)
        self.assertIn("USD 50,000", rendered)
        self.assertIn("31 January 2027", rendered)
        self.assertIn("Applicants must", rendered)
        self.assertIn("not independent verification", rendered)

    def test_zar_amount_and_women_led_condition_are_attributed(self):
        scope, _ = self.build_scope([])
        notes = scope["evidence_notes"](
            "Awards provide up to ZAR 1 million. The programme is for women-led startups."
        )
        self.assertEqual(notes[0], "Reported amount — Awards provide up to ZAR 1 million.")
        self.assertEqual(
            notes[1], "Eligibility — The programme is for women-led startups."
        )

    def test_specific_revenue_stage_request_searches_directly(self):
        scope, _ = self.build_scope([])
        guide = scope["guidance_reply"]
        self.assertIsNone(guide(
            "Find funding for a revenue-generating seed-stage health business operating in Ghana"
        ))

    def test_explicit_exclusions_are_extracted_only_when_stated(self):
        scope, _ = self.build_scope([])
        extract = scope["extract_exclusions"]
        self.assertEqual(extract("Find grants; exclude loans and equity."), ("loan", "equity"))
        self.assertEqual(extract("Find grants without loans or accelerators."), ("loan", "accelerator"))
        self.assertEqual(extract("Seeking funding, no debt, seeking equity."), ("loan",))
        self.assertEqual(extract("We do not know whether debt or equity is suitable."), ())

    def test_flexible_equity_preference_is_not_an_exclusion(self):
        scope, _ = self.build_scope([])
        extract, query = scope["extract_exclusions"], scope["search_query"]
        prompt = (
            "The business operates in Germany. It is a SaaS platform for supply chain optimization. "
            "It is currently pre-revenue and seeking seed funding of approximately €500k, with no preference on equity."
        )
        self.assertEqual(extract(prompt), ())
        for fact in ("Germany", "supply chain optimization", "pre-revenue", "€500k", "flexible preference on equity"):
            self.assertIn(fact, query(prompt))
        for text, expected in (
            ("No preference between loans and equity.", ()),
            ("No specific preference on grants or equity; no accelerators.", ("accelerator",)),
            ("No loans, but no preference on equity.", ("loan",)),
            ("No loans, with no preference on equity.", ("loan",)),
            ("No preference between equity and non-dilutive funding, but no accelerators.", ("accelerator",)),
            ("No restrictions on equity or debt.", ()),
            ("No debt, open to equity.", ("loan",)),
            ("Without a preference for equity or debt.", ()),
            ("No equity or loans.", ("loan", "equity")),
            ("Grants only, no preference on which programme.", ("loan", "equity", "accelerator", "competition", "training")),
        ):
            with self.subTest(text=text):
                self.assertEqual(extract(text), expected)

    def test_country_before_relative_clause_routes_to_search(self):
        scope, _ = self.build_scope([])
        for prompt, country in (
            ("I run a solar energy startup in Kenya that’s been operating for two years. We’re looking for grant funding to expand into rural areas.", "Kenya"),
            ("We have a health startup in Ghana that's generating revenue. Find funding.", "Ghana"),
            ("Our startup is based in South Africa, where we provide financial services. Find investors.", "South Africa"),
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(scope["requested_geography"](prompt), country)
                self.assertIsNone(scope["clarification_reply"](prompt))

class PresentationTests(SearchPathTests):
    def test_research_lead_is_readable_and_does_not_promote_historical_amount(self):
        scope, _ = self.build_scope([])
        lead = {"title": "Example Fund", "url": "https://example.org/article", "source_type": "unclassified",
                "availability": "unknown", "relevance_summary": "Historical financing signal only; it does not establish a current opportunity. Source fit evidence: Solar in Africa",
                "evidence_notes": ["Reported amount — $7.5 billion was raised by another organisation.", "Geographic fit — Africa"]}
        result = scope["format_triage"]({"candidates": [], "monitoring_leads": [], "research_pointers": [lead]}, query="grants in Kenya")
        self.assertIn("**1. Example Fund**", result)
        self.assertIn("Historical financing signal only", result)
        self.assertIn("**Geographic fit (source excerpt):** Africa", result)
        self.assertNotIn("Kenya", result)
        self.assertNotIn("$7.5 billion", result)
        self.assertIn("https://example.org/article", result)
        self.assertIn("could not confirm", result)

    def test_raw_markup_does_not_render_as_a_heading(self):
        scope, _ = self.build_scope([])
        lead = {"title": "Example", "url": "https://example.org", "source_type": "unclassified",
                "relevance_summary": "# Skip to content\n## Climate energy", "evidence_notes": []}
        result = scope["format_triage"]({"candidates": [], "research_pointers": [lead]})
        self.assertNotIn("# Skip to content", result)
        self.assertIn("Climate energy", result)

if __name__ == "__main__":
    unittest.main()
