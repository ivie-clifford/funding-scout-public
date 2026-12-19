import importlib.util
import os
from pathlib import Path
import unittest
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4
from unittest.mock import patch

with patch.dict(os.environ, {"FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE": "1"}):
    spec = importlib.util.spec_from_file_location("ai_discovery_fixture", Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py")
    scout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scout)


class AIDiscoveryTests(unittest.TestCase):
    def test_bounded_grounded_discovery(self):
        calls = []
        searches = []
        quote = "Example Energy Programme offers grants for mobility in Nigeria."
        def complete(task, payload):
            calls.append(task)
            if task == "plan":
                self.assertEqual(payload["geography"], "Nigeria")
                self.assertIn("equity", payload["excluded_instruments"])
                self.assertIsInstance(payload["inventory"], list)
                return {"queries": ["Nigeria mobility grants", "Nigeria energy grants", "third query", "fourth query", "fifth query"]}
            good = {"programme": "Example Energy Programme", "source_id": 0, "instrument": "grant", "quote": quote}
            return {"leads": [good, good.copy(), dict(good, instrument="equity"), dict(good, quote="invented"), dict(good, source_id=99), dict(good, instrument="loan")]}
        def search(query, timeout):
            searches.append(query)
            return [{"title": "Example Energy Programme", "url": "https://example.org/programme", "content": quote}]
        diagnostics = []
        result = scout.run_ai_discovery("Nigeria mobility funding", search, complete, exclusions=("equity",), geography="Nigeria", diagnostics=diagnostics)
        self.assertTrue(any("accepted=1" in line and "duplicate" in line for line in diagnostics))
        self.assertTrue(any("AI search 4 results=1" in line for line in diagnostics))
        self.assertEqual(calls, ["plan", "assess"])
        self.assertEqual(len(searches), 4)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["programme"], "Example Energy Programme")
        self.assertEqual(result[0]["availability"], "unknown")

    def test_assessment_evidence_is_bounded_diverse_and_source_indexed(self):
        batches = []
        for slot in range(4):
            batch = [
                {"title": f"Repeated domain item {slot}-{i}",
                 "url": f"https://{'www.' if i % 2 else ''}directory.example/item/{slot}-{i}",
                 "content": "Funding directory for businesses."}
                for i in range(5)
            ]
            batch += [
                {"title": f"Capital Route {slot}-{i}",
                 "url": f"https://provider{slot}-{i}.example/programme?round=2027",
                 "content": f"Capital Route {slot}-{i} offers loans for African businesses."}
                for i in range(5, 9)
            ]
            batch.append(batch[-1].copy())
            batches.append(batch)
        searches = []
        def search(query, timeout):
            searches.append(query)
            return batches[len(searches) - 1]
        def complete(task, payload):
            if task == "plan":
                return {"queries": ["one", "two", "three", "four"]}
            sources = payload["sources"]
            self.assertEqual(len(sources), 12)
            self.assertEqual([item["id"] for item in sources], list(range(12)))
            self.assertEqual(len({item["url"] for item in sources}), 12)
            self.assertLessEqual(sum("directory.example" in item["url"] for item in sources), 2)
            for slot in range(4):
                self.assertTrue(any(f"provider{slot}-" in item["url"] for item in sources))
            item = next(item for item in sources if "provider3-" in item["url"])
            return {"leads": [{
                "programme": item["title"], "source_id": item["id"],
                "instrument": "loan", "quote": item["content"],
                "fit_quote": item["content"],
            }]}
        diagnostics = []
        result = scout.run_ai_discovery("African business loans", search, complete, diagnostics=diagnostics)
        self.assertEqual(len(searches), 4)
        self.assertEqual(len(result), 1)
        self.assertIn("provider3-", result[0]["url"])
        self.assertIn("round=2027", result[0]["url"])
        self.assertIn(result[0]["programme"], result[0]["quote"])
        self.assertTrue(any("retrieved=40 selected=12" in line for line in diagnostics))

    def test_focused_evidence_retains_relevant_provider_page_within_lane(self):
        sources = [
            {"title": f"Directory source {i}", "url": f"https://listing{i}.example/grants",
             "content": "Directory of grants."}
            for i in range(15)
        ]
        official = {
            "title": "Green Growth Capital Funding Programme",
            "url": "https://greengrowthcapital.org/programmes/funding",
            "content": "Green Growth Capital Funding Programme provides loans to eligible growth businesses.",
        }
        sources.append(official)
        sources += [
            {"title": f"Other source {i}", "url": f"https://other{i}.example/funding", "content": "Funding."}
            for i in range(10)
        ]
        evidence = scout._select_ai_evidence(sources, [{"name": "Green Growth Capital"}])
        self.assertEqual(len(evidence), 12)
        self.assertIn(official["url"], [item["url"] for item in evidence])
        self.assertEqual(evidence, scout._select_ai_evidence(sources, [{"name": "Green Growth Capital"}]))

    def test_invalid_plan_fails_closed(self):
        with self.assertRaises(ValueError):
            scout.run_ai_discovery("funding", lambda *a, **k: self.fail("unexpected search"), lambda *a: {"queries": []})

    def test_invalid_assessment_fails_closed(self):
        with self.assertRaises(ValueError):
            scout.ai_discovery_assess("funding", (), "", [], lambda *a: {"unexpected": []})

    def test_monitoring_and_card_evidence(self):
        quote = "Example Mobility Fund offers grants. Applications are closed."
        fit = "Supports electric mobility businesses in Nigeria."
        source = {"title": "Example Mobility Fund", "url": "https://example.org/fund", "content": quote + " " + fit}
        lead = {"programme": "Example Mobility Fund", "instrument": "grant", "source_id": 0, "quote": quote, "fit_quote": fit}
        result = scout.ai_discovery_assess("Nigeria mobility", ("equity",), "Nigeria", [source], lambda *a: {"leads": [lead]})
        self.assertEqual(result[0]["availability"], "closed")
        self.assertEqual(result[0]["fit_evidence"], fit)
        urls = []
        card = scout.results_card({"monitoring_leads": [{"title": result[0]["programme"], "url": result[0]["url"], "availability": result[0]["availability"], "evidence_notes": [result[0]["quote"]]}]}, card_id="test", source_urls=urls)
        self.assertEqual(urls, [source["url"]])
        self.assertIn("Closed now — watch for reopening", str(card))
        self.assertIn(quote, str(card))
        self.assertNotIn("refine_search", str(card))
        from uagents_core.contrib.protocols.chat.cards import validate_card_payload
        validate_card_payload("custom", card)

    def test_invented_fit_evidence_not_presented(self):
        source = {"title": "Example Fund", "url": "https://example.org/fund", "content": "Example Fund offers grants."}
        lead = {"programme": "Example Fund", "instrument": "grant", "source_id": 0, "quote": source["content"], "fit_quote": "Nigeria mobility eligible"}
        result = scout.ai_discovery_assess("Nigeria mobility", (), "Nigeria", [source], lambda *a: {"leads": [lead]})
        self.assertEqual(result, [])  # Nothing in the source supports Nigeria or mobility.
        source["content"] = "Example Fund offers grants in Nigeria."
        result = scout.ai_discovery_assess("Nigeria mobility", (), "Nigeria", [source], lambda *a: {"leads": [lead]})
        self.assertEqual(result[0]["fit_evidence"], source["content"])
        self.assertIn("the source does not mention your sector", result[0]["uncertainties"])

    def test_targeted_search_slots(self):
        queries = scout.ai_discovery_plan("funding", (), "Ghana", lambda *a: {
            "queries": ["broad one", "broad two", "broad three"],
            "candidate_queries": ["provider one Ghana", "provider two Ghana", "extra"]})
        self.assertEqual(queries, ["provider one Ghana", "broad one", "provider two Ghana", "extra"])

    def test_uncertain_terms_remain_research_only(self):
        source = {"title": "Example Fund", "url": "https://example.org/fund", "content": "Example Fund supports Ghana businesses."}
        lead = {"programme": "Example Fund", "instrument": "other", "source_id": 0, "quote": "invented grant", "fit_quote": source["content"]}
        result = scout.ai_discovery_assess("Ghana funding", ("equity",), "Ghana", [source], lambda *a: {"leads": [lead, dict(lead, instrument="equity")]})
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["research_only"])
        self.assertEqual(result[0]["availability"], "unknown")
        self.assertNotIn("invented", result[0]["quote"])

    def test_model_json_parser(self):
        expected = {"queries": ["Nigeria grants"]}
        self.assertEqual(scout._parse_ai_json('{"queries":["Nigeria grants"]}'), expected)
        self.assertEqual(scout._parse_ai_json('```json\n{"queries":["Nigeria grants"]}\n```'), expected)
        for content in ("not JSON", "[]", None):
            with self.assertRaises(scout.DiscoveryError):
                scout._parse_ai_json(content)

    def test_requested_founder_scenarios_use_named_and_open_discovery(self):
        scenarios = (
            {
                "request": "Pre-revenue battery-swapping business in Nigeria seeking grants; exclude equity.",
                "geography": "Nigeria", "exclusions": ("equity",),
                "name": "Mobility Access Facility", "instrument": "grant",
                "content": "Mobility Access Facility offers grants for clean transport ventures in Nigeria.",
            },
            {
                "request": "Plastic recycling company in Ghana seeking growth financing.",
                "geography": "Ghana", "exclusions": (),
                "name": "Circular Materials Finance Facility", "instrument": "loan",
                "content": "Circular Materials Finance Facility provides loans to recycling companies in Ghana.",
            },
            {
                "request": "Kenya agritech startup seeking grants only.",
                "geography": "Kenya", "exclusions": ("loan", "equity", "accelerator", "competition", "training"),
                "name": "Agriculture Resilience Grant", "instrument": "grant",
                "content": "Agriculture Resilience Grant offers grants to agritech startups in Kenya.",
            },
        )
        for scenario in scenarios:
            with self.subTest(scenario=scenario["geography"]):
                searches = []
                def complete(task, payload):
                    if task == "plan":
                        self.assertNotIn(scenario["name"], payload["inventory"])
                        return {
                            "queries": [payload["request"], f'{payload["geography"]} capital pathways'],
                            "candidates": [{
                                "name": scenario["name"],
                                "query": f'"{scenario["name"]}" {payload["geography"]} funding',
                                "rationale": "Profile-grounded hypothesis",
                            }],
                        }
                    return {"leads": [{
                        "programme": scenario["name"], "instrument": scenario["instrument"],
                        "source_id": 0, "quote": scenario["content"],
                        "fit_quote": scenario["content"],
                    }]}
                def search(query, timeout):
                    searches.append(query)
                    return [{
                        "title": scenario["name"],
                        "url": "https://example.org/funding-route",
                        "content": scenario["content"],
                    }]
                result = scout.run_ai_discovery(
                    scenario["request"], search, complete,
                    exclusions=scenario["exclusions"], geography=scenario["geography"],
                )
                self.assertEqual(result[0]["programme"], scenario["name"])
                self.assertEqual(result[0]["instrument"], scenario["instrument"])
                self.assertTrue(any(scenario["name"] in query for query in searches))
                self.assertTrue(any(scenario["request"] == query for query in searches))

    def test_hypothesis_omitted_by_assessment_is_not_added_back(self):
        source = {
            "title": "Emerging Climate Capital Network",
            "url": "https://example.org/network",
            "content": "Emerging Climate Capital Network connects climate ventures with capital providers.",
        }
        result = scout.ai_discovery_assess(
            "Ghana circular economy funding", ("equity",), "Ghana", [source],
            lambda *args: {"leads": []},
            candidate_context=({"name": "Emerging Climate Capital Network", "rationale": "possible pathway"},),
        )
        self.assertEqual(result, [])

    def test_experimental_search_ceiling_can_be_lowered_not_expanded(self):
        searches = []
        def complete(task, payload):
            if task == "plan":
                return {"queries": ["one", "two", "three", "four"]}
            return {"leads": []}
        with patch.dict(os.environ, {"FUNDING_SCOUT_AI_MAX_SEARCH_CALLS": "2"}):
            scout.run_ai_discovery("funding", lambda query, timeout: searches.append(query) or [], complete)
        self.assertEqual(searches, ["one", "two"])

        searches.clear()
        with patch.dict(os.environ, {"FUNDING_SCOUT_AI_MAX_SEARCH_CALLS": "99"}):
            scout.run_ai_discovery("funding", lambda query, timeout: searches.append(query) or [], complete)
        self.assertEqual(searches, ["one", "two", "three", "four"])

    def test_acronym_matches_source_supported_long_name(self):
        content = "Climate Access Finance Network offers a grant programme for early-stage ventures."
        source = {"title": "Climate Access Finance Network grant programme", "url": "https://cafn.example.org/programmes/grants", "content": content}
        lead = {"programme": "CAFN", "instrument": "grant", "source_id": 0, "quote": content}
        result = scout.ai_discovery_assess("climate grants", (), "", [source], lambda *args: {"leads": [lead]})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["programme"], "CAFN")

    def test_duplicate_entity_prefers_substantive_provider_owned_source(self):
        article = {
            "title": "Green Growth Capital funding programme - Funding News Daily",
            "url": "https://fundingnews.example/article/green-growth-capital",
            "content": "Green Growth Capital operates a funding programme.",
        }
        official = {
            "title": "Green Growth Capital Funding Programme",
            "url": "https://greengrowthcapital.org/programmes/funding",
            "content": "Green Growth Capital Funding Programme provides loans to eligible growth businesses.",
        }
        result = scout.ai_discovery_assess(
            "growth finance", (), "", [article, official],
            lambda *args: {"leads": [
                {"programme": "Green Growth Capital", "instrument": "other", "source_id": 0, "quote": article["content"]},
            ]},
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["url"], official["url"])
        self.assertEqual(result[0]["source_type"], "official_candidate")

    def test_validated_terms_eligibility_geography_and_deadline_are_retained(self):
        content = (
            "Applications are open for grants from USD 20,000 to USD 50,000. "
            "Eligible applicants must be registered businesses operating in East Africa. "
            "The application deadline is December 31, 2099."
        )
        source = {"title": "Regional Innovation Grant Programme", "url": "https://regionalinnovation.org/grants/programme", "content": content}
        result = scout.ai_discovery_assess(
            "innovation grant", (), "East Africa", [source],
            lambda *args: {"leads": [{
                "programme": "Regional Innovation Grant Programme", "instrument": "grant", "source_id": 0,
                "quote": "Applications are open for grants from USD 20,000 to USD 50,000.",
                "fit_quote": "Eligible applicants must be registered businesses operating in East Africa.",
                "terms_quote": "Applications are open for grants from USD 20,000 to USD 50,000.",
                "eligibility_quote": "Eligible applicants must be registered businesses operating in East Africa.",
                "geography_quote": "Eligible applicants must be registered businesses operating in East Africa.",
                "deadline_quote": "The application deadline is December 31, 2099.",
            }]},
        )
        self.assertEqual(result[0]["availability"], "potentially_actionable")
        self.assertTrue(any(note.startswith("Deadline —") for note in result[0]["evidence_notes"]))
        self.assertTrue(any(note.startswith("Eligibility —") for note in result[0]["evidence_notes"]))
        self.assertFalse(any("unsupported" in note for note in result[0]["evidence_notes"]))

    def test_historical_transaction_is_not_current_opportunity(self):
        content = "Example Climate Capital invested equity in ExampleCo and led a USD 5 million financing round in 2022."
        source = {"title": "ExampleCo raises financing from Example Climate Capital", "url": "https://exampleclimatecapital.org/news/exampleco-round", "content": content}
        result = scout.ai_discovery_assess(
            "climate capital", (), "", [source],
            lambda *args: {"leads": [{
                "programme": "Example Climate Capital", "instrument": "equity", "source_id": 0,
                "quote": content, "fit_quote": content,
            }]},
        )
        self.assertEqual(result[0]["lead_kind"], "historical_transaction")
        self.assertTrue(result[0]["research_only"])
        self.assertEqual(result[0]["availability"], "unknown")

    def test_secondary_article_is_not_reclassified_from_model_entity_name(self):
        content = "The Innovation Access Challenge announced a future funding round."
        source = {
            "title": "Innovation Access Challenge announced - Business Daily",
            "url": "https://businessdaily.example/news/article/innovation-access",
            "content": content,
        }
        result = scout.ai_discovery_assess(
            "innovation funding", (), "", [source],
            lambda *args: {"leads": [{
                "programme": "Innovation Access Challenge", "instrument": "competition",
                "source_id": 0, "quote": content, "fit_quote": content,
            }]},
        )
        self.assertEqual(result[0]["source_type"], "secondary_report")
        self.assertNotEqual(result[0]["availability"], "potentially_actionable")

    def test_targeted_candidate_queries_keep_founder_specific_terms(self):
        queries = scout.ai_discovery_plan("growth-stage healthtech debt", ("equity",), "Senegal", lambda *args: {
            "queries": ["Senegal healthtech financing", "adjacent pathways"],
            "candidates": [
                {"name": "Example Capital Facility", "query": "Example Capital Facility Senegal healthcare debt facility growth stage", "rationale": "fit"},
                {"name": "Regional Health Lender", "query": "healthcare SME loan ticket size", "rationale": "fit"},
                {"name": "Emerging Health Fund", "query": "healthcare debt mandate", "rationale": "fit"},
            ],
        })
        self.assertEqual(len(queries), 4)
        self.assertEqual(queries[1], "Senegal healthtech financing")
        for index, name in [(0, "Example Capital Facility"), (2, "Regional Health Lender"), (3, "Emerging Health Fund")]:
            self.assertIn(f'"{name}"', queries[index])
            self.assertIn("Senegal", queries[index])
            self.assertIn("healthcare", queries[index])
            self.assertIn("eligibility", queries[index])
        self.assertIn("debt facility growth stage", queries[0])
        self.assertIn("loan ticket size", queries[2])
        self.assertNotIn("application deadline financing terms", queries[0])

    def test_assessment_preserves_fit_ranking_not_alphabetical_order(self):
        sources = [
            {"title": name, "url": f"https://example-{i}.org/fund",
             "content": f"{name} provides loans to healthcare ventures in Senegal."}
            for i, name in enumerate(["Zeta Health Capital", "Alpha Growth Finance"])
        ]
        def complete(task, payload):
            return {"leads": [
                {"programme": s["title"], "source_id": s["id"], "instrument": "loan",
                 "quote": s["content"], "fit_quote": s["content"]}
                for s in payload["sources"]
            ]}
        result = scout.ai_discovery_assess("Healthtech loans in Senegal", (), "Senegal", sources, complete)
        self.assertEqual([item["programme"] for item in result], ["Zeta Health Capital", "Alpha Growth Finance"])

    def test_explicitly_unsuitable_hypothesis_is_not_revived(self):
        sources = [{"title": "Generic Agriculture Capital", "url": "https://genericcapital.org/funding",
                    "content": "Generic Agriculture Capital offers agricultural grants."}]
        result = scout.ai_discovery_assess(
            "Fintech equity investors in Kenya", (), "Kenya", sources,
            lambda *args: {"leads": [], "rejected_candidates": ["Generic Agriculture Capital"]},
            candidate_context=[{"name": "Generic Agriculture Capital"}],
        )
        self.assertEqual(result, [])

    def test_chat_handler_passes_original_context_to_search_after_clarification(self):
        sender, session = "test-sender", uuid4()
        class Text:
            def __init__(self, text):
                self.text = text
        class Metadata:
            pass
        chat_module = SimpleNamespace(MetadataContent=Metadata)
        cards_module = SimpleNamespace(extract_card_response=lambda *_: None)
        stored = {}
        storage = SimpleNamespace(get=stored.get, set=stored.__setitem__, remove=lambda key: stored.pop(key, None))
        ctx = SimpleNamespace(send=AsyncMock(), logger=Mock(), session=session, storage=storage)
        first = SimpleNamespace(msg_id=uuid4(), content=[Text("I have a fintech startup raising $2.5M pre-Series A and need African investors.")])
        second = SimpleNamespace(msg_id=uuid4(), content=[Text("Kenya")])
        with patch.dict(sys.modules, {"uagents_core.contrib.protocols.chat": chat_module, "uagents_core.contrib.protocols.chat.cards": cards_module}), \
             patch.object(scout, "TextContent", Text), patch.object(scout, "ChatAcknowledgement", Mock()), \
             patch.object(scout, "create_chat", Mock(return_value="reply")), \
             patch.object(scout, "track_shipmas_user", Mock()), \
             patch.object(scout, "_search_sync", Mock(return_value="done")) as search:
            asyncio.run(scout.handle_chat(ctx, sender, first))
            search.assert_not_called()
            asyncio.run(scout.handle_chat(ctx, sender, second))
            search.assert_called_once()
            query, _, _, exclusions, geography, intent = search.call_args.args
            self.assertEqual(intent["types"], {"equity"})
            self.assertEqual(geography, "Kenya")
            for value in ["Kenya", "fintech", "$2.5M", "pre-Series A", "investors"]:
                self.assertIn(value, query)
            self.assertEqual(exclusions, ())

    def test_application_drafting_routes_to_one_bounded_model_call_without_search(self):
        class Text:
            def __init__(self, text):
                self.text = text

        chat_module = SimpleNamespace(MetadataContent=type("Metadata", (), {}))
        cards_module = SimpleNamespace(extract_card_response=lambda *_: None)
        ctx = SimpleNamespace(send=AsyncMock(), logger=Mock(), session=uuid4())
        sender = "draft-sender"
        initial = "I found a grant I want to apply for. What practical next steps should I take to prepare a strong application?"
        request = (
            "I want to draft the Summary section. The programme is GreenTech Innovation Fund "
            "(URL: https://greentechfund.example.com/apply). My business is a B2B SaaS platform "
            "for carbon tracking, at Series A with $500k ARR and 50 enterprise clients. "
            "We are asking for $1M to expand engineering and sales teams."
        )
        draft = (
            "Our Series A B2B SaaS platform provides carbon tracking for enterprises. "
            "We have $500k ARR and 50 enterprise clients, and seek $1M to expand engineering and sales teams."
        )
        response = Mock()
        response.json.return_value = {"choices": [{"finish_reason": "stop", "message": {
            "content": scout.json.dumps({"draft": draft, "question": ""})
        }}]}
        with patch.dict(scout.os.environ, {"ASI1_API_KEY": "offline-test"}), \
             patch.dict(sys.modules, {"uagents_core.contrib.protocols.chat": chat_module, "uagents_core.contrib.protocols.chat.cards": cards_module}), \
             patch.object(scout, "TextContent", Text), patch.object(scout, "ChatAcknowledgement", Mock()), \
             patch.object(scout, "create_chat", side_effect=lambda text, *args, **kwargs: text), \
             patch.object(scout, "track_shipmas_user", Mock()), \
             patch.object(scout, "_search_sync", Mock()) as search, \
             patch.object(scout.requests, "post", return_value=response) as post:
            asyncio.run(scout.handle_chat(ctx, sender, SimpleNamespace(msg_id=uuid4(), content=[Text(initial)])))
            self.assertIn("Practical steps", ctx.send.call_args.args[1])
            post.assert_not_called()
            asyncio.run(scout.handle_chat(ctx, sender, SimpleNamespace(msg_id=uuid4(), content=[Text(request)])))
            self.assertIn(draft, ctx.send.call_args.args[1])
            self.assertIn("have not been verified", ctx.send.call_args.args[1])
            self.assertNotIn("generic proposal skeleton", ctx.send.call_args.args[1])
            search.assert_not_called()
            post.assert_called_once()
            payload = post.call_args.kwargs["json"]
            self.assertEqual(payload["model"], "asi1-mini")
            self.assertEqual(payload["max_tokens"], 1200)
            self.assertEqual(payload["messages"][1]["content"], request)
            self.assertEqual(post.call_args.kwargs["timeout"], 12)

    def test_application_draft_failure_and_missing_facts_are_honest(self):
        response = Mock()
        response.json.return_value = {"choices": [{"finish_reason": "stop", "message": {
            "content": scout.json.dumps({"draft": "", "question": "What will the funding pay for?"})
        }}]}
        with patch.dict(scout.os.environ, {"ASI1_API_KEY": "offline-test"}), \
             patch.object(scout.requests, "post", return_value=response) as post:
            self.assertEqual(scout._application_draft_sync("Draft the impact section"), "What will the funding pay for?")
            response.json.return_value["choices"][0]["finish_reason"] = "length"
            self.assertEqual(scout._application_draft_sync("Draft the summary section"), scout._APPLICATION_DRAFT_UNAVAILABLE)
            post.reset_mock()
            self.assertIn("6,000 characters", scout._application_draft_sync("x" * 6001))
            post.assert_not_called()
        with patch.dict(scout.os.environ, {"ASI1_API_KEY": ""}):
            self.assertEqual(scout._application_draft_sync("Draft the summary section"), scout._APPLICATION_DRAFT_UNAVAILABLE)

    def test_a_usable_draft_is_never_thrown_away(self):
        request = ("Draft a 150-word summary for my Tony Elumelu Foundation application. We sell affordable solar kits to farmers in "
                   "Nigeria who rely on costly diesel pumps. We are pre-revenue.")
        response = Mock()
        prose = "We sell affordable solar kits to farmers in Nigeria. " * 5
        for content, finish, shown, note in (
            (scout.json.dumps({"draft": "Our solar kits.", "question": "How many farmers?"}), "stop", ("Our solar kits.", "**To finish it, add:**"), None),
            (scout.json.dumps({"draft": "Our solar kits."}), "stop", ("Our solar kits.",), None),
            (prose, "stop", ("We sell affordable solar kits",), "draft_as_text"),
            ('{"draft": "Our sol', "length", ("short draft in your own words", "We are pre-revenue."), "draft_cut_short"),
            ('{"draft": "Our sol', "stop", ("short draft in your own words",), "draft_unreadable"),
            (scout.json.dumps({"draft": "", "question": ""}), "stop", ("short draft in your own words",), "draft_empty"),
        ):
            with self.subTest(note=note, finish=finish), patch.dict(scout.os.environ, {"ASI1_API_KEY": "offline-test"}), \
                    patch.object(scout.requests, "post", return_value=response):
                response.json.return_value = {"choices": [{"finish_reason": finish, "message": {"content": content}}]}
                notes = []
                reply = scout._application_draft_sync(request, notes)
                for text in shown:
                    self.assertIn(text, reply)
                self.assertNotIn("couldn't generate", reply)
                self.assertEqual(notes[:1], [note] if note else [])  # Unreadable output also logs that the draft was empty.
        notes = []
        with patch.dict(scout.os.environ, {"ASI1_API_KEY": ""}):
            self.assertIn("costly diesel pumps", scout._application_draft_sync(request, notes))
        self.assertEqual(notes, ["no_model_key"])

    def test_a_draft_never_adds_facts_the_founder_did_not_give(self):
        request = ("Draft a 150-word summary for my Tony Elumelu Foundation application. We sell affordable solar kits to farmers in "
                   "Nigeria who rely on costly diesel pumps. We are pre-revenue.")
        # What the hosted model returned on December 18.
        invented = ("As a pre-revenue startup, we have developed a robust prototype validated through pilot programs with local farming cooperatives. "
                    "Our business model leverages a pay-as-you-go financing structure. We are seeking support to scale our production capabilities. "
                    "This investment will directly impact thousands of lives by empowering farmers.")
        true = "Many farmers in Nigeria rely on costly diesel pumps. We sell affordable solar kits that help them move away from diesel."
        response = Mock()
        with patch.dict(scout.os.environ, {"ASI1_API_KEY": "offline-test"}), patch.object(scout.requests, "post", return_value=response):
            for draft in (invented, true + " " + invented):
                notes = []
                response.json.return_value = {"choices": [{"finish_reason": "stop", "message": {"content": scout.json.dumps(
                    {"draft": draft, "question": "What milestones did you achieve in your pilot programs?"})}}]}
                reply = scout._application_draft_sync(request, notes)
                body = reply.split("I kept it to what you told me")[0]
                for claim in ("prototype", "pilot", "cooperatives", "pay-as-you-go", "production", "thousands"):
                    self.assertNotIn(claim, body)
                self.assertNotIn("milestones did you achieve", reply)
                self.assertIn("solar kits", body)
                self.assertIn("**Use of the money:**", reply)
                self.assertTrue(notes[0].startswith("unsupported_sentences_removed="))
        facts = ("Draft an executive summary for my application. We sell accounting software in Germany. We have $500k ARR and 50 customers. "
                 "We are raising $1M to hire engineers.")
        self.assertEqual(len(scout._supported_sentences("We sell accounting software in Germany. We have $500k ARR from 50 customers. We are raising $1M to hire engineers.", facts)), 3)
        self.assertEqual(scout._supported_sentences("We have 60 customers in Germany.", facts), [])

    def test_a_rejected_draft_gets_one_rewrite(self):
        request = ("Draft a summary for my application. We sell affordable solar kits to farmers in Nigeria who rely on costly diesel pumps. "
                   "We tested 20 kits in Kaduna and 15 farmers asked to buy.")
        bad = "Our proven kits significantly increase yields for thousands. Our partners will expand production."
        good = "Farmers in Nigeria rely on costly diesel pumps. We sell affordable solar kits. We tested 20 kits in Kaduna, and 15 farmers asked to buy."

        def reply_with(draft):
            response = Mock()
            response.json.return_value = {"choices": [{"finish_reason": "stop", "message": {"content": scout.json.dumps({"draft": draft})}}]}
            return response

        with patch.dict(scout.os.environ, {"ASI1_API_KEY": "offline-test"}):
            for replies, shown, note, calls in (
                ([reply_with(bad), reply_with(good)], "Draft based on the business facts", "asked_for_rewrite", 2),
                ([reply_with(bad), reply_with(bad)], "short draft in your own words", "asked_for_rewrite", 2),
                ([reply_with(bad), scout.requests.Timeout()], "short draft in your own words", "rewrite_failed=Timeout", 2),
                ([reply_with(good)], "Draft based on the business facts", None, 1),
            ):
                with self.subTest(shown=shown, note=note), patch.object(scout.requests, "post", side_effect=replies) as post:
                    notes = []
                    reply = scout._application_draft_sync(request, notes)
                    self.assertIn(shown, reply)
                    self.assertNotIn("thousands", reply)
                    self.assertEqual(post.call_count, calls)
                    if note:
                        self.assertIn(note, notes)
                        self.assertIn("proven", post.call_args.kwargs["json"]["messages"][-1]["content"])
            # Too late to ask again: the founder still gets an answer.
            with patch.object(scout.requests, "post", side_effect=[reply_with(bad)]) as post, \
                    patch.object(scout.time, "monotonic", side_effect=[0, 11, 11, 11]):
                notes = []
                self.assertIn("short draft in your own words", scout._application_draft_sync(request, notes))
                self.assertIn("no_time_to_rewrite", notes)
                self.assertEqual(post.call_count, 1)

    def test_explicit_application_draft_detection_preserves_guidance_and_research(self):
        for message in (
            "Draft the use of funds for my proposal",
            "Write the executive summary for our application",
            "I want to draft the Summary section.",
            "Rewrite the impact section of our grant application.",
        ):
            self.assertTrue(scout.explicit_application_draft_request(message), message)
        for message in (
            "How do I draft a grant application?",
            "How to write a proposal?",
            "Help me prepare a grant application",
            "Find the official application page for develoPPP Ventures in Kenya.",
            "I need equity investors for a fintech startup in Kenya.",
        ):
            self.assertFalse(scout.explicit_application_draft_request(message), message)
