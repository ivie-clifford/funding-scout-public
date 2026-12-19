"""Concurrent open-web and official-site searches, and official page acceptance.

Page wording, programmes and figures are invented. Some addresses use a reviewed
funder's domain because the agent treats those sites differently; no rule names a
funder, a country, a sector or a prompt. No test makes a live call.
"""
import asyncio
import time
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch
import os
import sys
from uuid import uuid4

import test_lead_evidence as evidence
import test_pending_context as harness

scout, api, source = evidence.scout, evidence.api, evidence.source
SOLAR = "I\u2019m looking for grants or business loans for a revenue-generating solar energy business in Kenya."
MOBILITY = ("Find grants and non-equity financing for a revenue-generating electric mobility business operating "
            "battery-swapping infrastructure in Nigeria. Exclude equity funding.")
FASHION = "Find loans for a growth-stage fashion business in Ghana"
CALL = source("Call for applications Ventures",
              "The current Ventures call for applications (November 15 to December 31, 2026) is available in Egypt, Kenya, "
              "Nigeria, Rwanda, South Africa and Tanzania. Apply now for growth funding for your start-up.",
              "https://www.developpp.de/synthetic/application/ventures/")
HOME = source("Backing young companies",
              "Start-ups can apply for 90,000 EUR of funding until December 31 in Egypt, Kenya, Nigeria, Rwanda, "
              "South Africa and Tanzania!", "https://www.developpp.de/synthetic/")
BRIGHT = source("BRIGHT Kenya", "Payment by Results (PBR). Open to companies from every county in Kenya. The funding requirement from the "
               "applicant is 0.3 for each 1 from the fund. Apply here.", "https://www.aecfafrica.org/synthetic/our-programmes/payment-by-results/")
OVERVIEW = source("Energy for Towns and Farms in Kenya", "The programme works by offering flexible, "
                  "concessional capital and technical assistance to growing companies.", "https://www.aecfafrica.org/synthetic/our-programmes/kenya/")
CLOSED = source("Call For Proposals - EEP Africa", "THE 2026 CALL FOR PROPOSALS IS NOW CLOSED FOR APPLICATIONS. Applicants can apply for "
                "grants between EUR 150,000 and 400,000 for clean energy across Southern and Eastern Africa.", "https://eepafrica.org/synthetic/call-for-proposals")
OLD = source("Entrepreneurship Programme applications", "Applications for the 2022 programme are now open to entrepreneurs across Africa: "
             "apply now for $3000 seed capital.", "https://www.tonyelumelufoundation.org/synthetic/apply-2022")
PORTFOLIO = source("Portfolio company", "Public Funding: EUR 100,000. Country: Kenya. Apply now for funding.",
                   "https://www.developpp.de/synthetic/startups/portfolio/example/")
TODAY = date(2026, 12, 18)


class Dated(date):
    @classmethod
    def today(cls):
        return TODAY


class OfficialCase(unittest.TestCase):
    def setUp(self):
        # The API imports its own copy of the module, so fix the date in both.
        modules = {id(m): m for m in (vars(scout), api._run_search_pipeline.__globals__)}
        for scope in modules.values():
            target = patch.dict(scope, {"date": Dated})
            target.start()
            self.addCleanup(target.stop)

    def run_both(self, message, opened, official):
        calls = []
        class Provider(api.MockQuickScoutProvider):
            def search(self, query, *, timeout, domains=None):
                calls.append((query, timeout, domains))
                return super().search(query, timeout=timeout, domains=domains)
        response = api.QuickScoutService(Provider([opened, official]), log=lambda _: None).execute({"message": message, "conversation": []})
        return response, {bool(domains): (query, domains) for query, _, domains in calls}, calls


# The checked funder list has its own tests; here only the live search is under test.
@patch("quick_scout_api._named_funder", lambda query: None)
@patch("quick_scout_api._funder_matches", lambda *args, **kwargs: [])
class OfficialPageTests(OfficialCase):
    def test_official_pages_the_old_rules_rejected_are_kept(self):
        for request, items in ((SOLAR, (CALL, HOME, BRIGHT, OVERVIEW)), (MOBILITY, (CALL, HOME))):
            for item in items:
                with self.subTest(title=item["title"], request=request[:20]):
                    found, reason = evidence.assess(item, request, "Kenya" if request is SOLAR else "Nigeria")
                    self.assertIsNotNone(found, reason)
                    self.assertIn("the source does not confirm the funding type", found["uncertainties"])

    def test_open_call_leads_and_shows_whose_page_it_is(self):
        noise = [source(f"Orbit{i} Solar Grant Programme", f"Orbit{i} Solar Grant Programme provides grants to solar energy businesses in Kenya.") for i in range(6)]
        response, _, _ = self.run_both(SOLAR, noise, [CALL])
        first = response["results"]["research_pointers"][0]
        self.assertEqual(first["title"], "develoPPP: Call for applications Ventures")
        self.assertEqual((first["source_type"], first["availability"], first["funder"]), ("official_candidate", "potentially_actionable", "develoPPP"))
        self.assertTrue(any(note.startswith("Deadline") and "December 31, 2026" in note for note in first["evidence_notes"]))

    def test_an_official_site_is_not_enough_by_itself(self):
        base = "https://www.aecfafrica.org/"
        for item, reason in (
            (PORTFOLIO, "official_page_without_offer"),
            (source("Our team", "Meet the people behind our work in Kenya.", base + "about/people"), "official_page_without_offer"),
            (source("Annual results", "Our portfolio created 35,000 jobs in Kenya.", base + "impact"), "official_page_without_offer"),
            (source("News archive", "Apply for grants in Kenya.", base + "category/news"), "list_or_archive"),
        ):
            with self.subTest(title=item["title"]):
                self.assertEqual(evidence.assess(item, SOLAR), (None, reason))

    def test_country_type_and_exclusions_still_apply(self):
        self.assertEqual(evidence.assess(CALL, "Grants for a solar business in Ghana", "Ghana"), (None, "geography_conflict"))
        bank = source("SME loans", "We offer loans to registered businesses. Apply online.", "https://www.boi.ng/smes/")
        self.assertIsNotNone(evidence.assess(bank, "Loans for a fashion business in Nigeria", "Nigeria")[0])
        self.assertEqual(evidence.assess(bank, "Loans for a fashion business in Kenya", "Kenya"), (None, "geography_conflict"))
        self.assertEqual(evidence.assess(bank, "Grants only for a fashion business in Nigeria", "Nigeria"), (None, "type_not_requested"))
        self.assertEqual(evidence.assess(CALL, "Grants only for a solar business in Kenya"), (None, "type_unconfirmed_for_strict_request"))

    def test_regions_are_respected(self):
        for text, country, outside in (
            ("Grants across Southern and Eastern Africa.", "Nigeria", True), ("Grants across Southern and Eastern Africa.", "Kenya", False),
            ("Grants in West Africa.", "Ghana", False), ("Grants in West Africa.", "Egypt", True), ("Grants in North Africa and Nigeria.", "Nigeria", False),
            ("Grants in East Africa and across Africa.", "Ghana", False), ("Grants for South Africa.", "Ghana", False), ("Grants in sub-Saharan Africa.", "Mali", False),
        ):
            with self.subTest(text=text, country=country):
                self.assertEqual(scout._limited_to_other_regions(text, country), outside)
        self.assertEqual(evidence.assess(CLOSED, MOBILITY, "Nigeria"), (None, "geography_conflict"))

    def test_closed_call_with_no_fit_is_dropped(self):
        fintech = source("Innovation Fund", "Applications open until 17 December 2026. Grants for eligible fintechs across Africa.", "https://www.gsma.com/innovation-fund/")
        response, _, _ = self.run_both(SOLAR, [], [fintech, CLOSED])
        self.assertEqual([lead["funder"] for lead in response["results"]["monitoring_leads"]], ["EEP Africa"])

    def test_similar_host_names_are_not_official(self):
        for url in ("https://developpp.de.example/apply", "https://notifc.org/apply", "https://blog.example/aecfafrica.org"):
            with self.subTest(url=url):
                self.assertIsNone(scout._official_source(url))
        self.assertEqual(scout._official_source("https://hatana.brd.rw/")[1], "Rwanda")

    def test_status_is_read_from_the_stated_window(self):
        for text, status in (
            (CALL["content"], "potentially_actionable"), ("Call for applications (March 1 to April 30, 2026).", "closed"),
            ("Applications run from November 1 to January 15, 2027.", "potentially_actionable"),
            ("Call for applications January 10 to February 20, 2027.", "upcoming"), (CLOSED["content"], "closed"),
            ("COMPETITION CLOSED. Apply now for growth funding.", "closed"), ("Our programme ran from March 1 to April 30, 2026.", "unknown"),
        ):
            with self.subTest(text=text[:50]):
                self.assertEqual(scout.availability_status("Page", text), status)

    def test_an_old_round_is_flagged(self):
        found, _ = evidence.assess(OLD, SOLAR)
        self.assertTrue(any("2022" in reason for reason in found["uncertainties"]))

    def test_plain_wordings_for_grants(self):
        for text in ("US$5,000 non-refundable seed capital.", "Companies are eligible for milestone-based grants."):
            with self.subTest(text=text):
                self.assertEqual(scout._stated_funding_types([text]), {"grant"})

    def test_current_calls_rank_above_old_rounds(self):
        response, _, _ = self.run_both("Find grants for a farm business in Kenya", [], [OLD, CALL])
        self.assertEqual([lead["funder"] for lead in response["results"]["research_pointers"]], ["develoPPP", "Tony Elumelu Foundation"])

    def test_different_funders_come_before_a_second_page(self):
        response, _, _ = self.run_both(SOLAR, [], [CALL, HOME, BRIGHT])
        leads = response["results"]["candidates"] + response["results"]["research_pointers"]
        self.assertEqual([lead["funder"] for lead in leads], ["develoPPP", "AECF", "develoPPP"])

    def test_one_funder_cannot_fill_the_list(self):
        pages = [source(f"Funding window {i}", "Apply for grants for companies in Kenya.", f"https://www.aecfafrica.org/window-{i}") for i in range(5)]
        response, _, _ = self.run_both(SOLAR, [], pages)
        self.assertEqual(len(response["results"]["candidates"] + response["results"]["research_pointers"]), 3)


class RoutingTests(OfficialCase):
    def test_two_searches_with_one_limited_to_reviewed_sites(self):
        for request in (SOLAR, MOBILITY, FASHION):
            with self.subTest(request=request[:30]):
                response, lanes, calls = self.run_both(request, [], [])
                self.assertEqual((len(calls), response["usage"]["search_calls"]), (2, 2))
                self.assertIsNone(lanes[False][1])
                self.assertIn("aecfafrica.org", lanes[True][1])

    def test_sites_follow_country_and_type_not_a_prompt(self):
        def sites(request, country):
            return set(scout._official_domains(country, scout._funding_intent(request)))
        self.assertIn("boi.ng", sites("loans for a farm", "Nigeria"))
        self.assertNotIn("boi.ng", sites("loans for a farm", "Uganda"))
        self.assertNotIn("launchafrica.vc", sites("grants for a farm", "Nigeria"))
        self.assertNotIn("launchafrica.vc", sites("funding for a farm, no equity", "Nigeria") - {"madica.vc"})
        self.assertIn("launchafrica.vc", sites("equity for a fintech startup", "Egypt"))
        self.assertEqual(sites("grants for a farm", "Germany"), set())

    def test_registry_is_broad_and_well_formed(self):
        rows = scout._OFFICIAL_SOURCES
        self.assertEqual(len({row[0] for row in rows}), len(rows))
        for domain, name, country, types in rows:
            with self.subTest(domain=domain):
                self.assertRegex(domain, r"^[a-z0-9.-]+\.[a-z]+$")
                self.assertTrue(name)
                self.assertTrue(set(types.split()) <= set(scout._FUNDING_TYPES))
                self.assertTrue(not country or country.casefold() in scout._AFRICAN_COUNTRIES)
        for kind in ("grant", "loan", "equity", "guarantee", "accelerator"):
            self.assertGreaterEqual(sum(kind in row[3].split() for row in rows), 4, kind)
        for country in ("Kenya", "Nigeria", "Zambia", "Egypt", "Mali", "C\u00f4te d\u2019Ivoire"):
            self.assertGreaterEqual(len(scout._official_domains(country, None)), 25, country)
        self.assertLessEqual(len(rows), 300)

    def test_outside_africa_keeps_the_previous_flow(self):
        _, lanes, calls = self.run_both(SOLAR.replace("Kenya", "Brazil"), [], [])
        self.assertEqual((len(calls), set(lanes)), (2, {False}))

    def test_non_equity_is_not_a_sector(self):
        intent = scout._funding_intent(MOBILITY)
        self.assertEqual(intent["types"], {"grant", "loan"})
        _, lanes, _ = self.run_both(MOBILITY, [], [])
        for query, _ in lanes.values():
            self.assertNotRegex(query, r"\bnon\b(?!-equity)|equity")
            for word in ("electric", "mobility", "battery", "Nigeria"):
                self.assertIn(word, query)
        only = "Non-dilutive funding for a fishing business in Ghana, equity-free please"
        query = scout._discovery_query(only, "Ghana", scout._funding_intent(only))
        self.assertIn("fishing", query)
        self.assertNotRegex(query, r"\b(?:non|free|dilutive)\b(?!-equity)")
        self.assertEqual(scout._funding_intent("Grants only for a farm in Kenya")["types"], {"grant"})
        self.assertIn("non", scout._activity_terms("grants for a non-invasive diagnostics startup", "Kenya"))


class ConcurrencyTests(OfficialCase):
    def timed(self, open_seconds, official_seconds, *, deadline=None, failing=()):
        def search(query, *, timeout, domains=None):
            name = "official" if domains else "open"
            time.sleep(official_seconds if domains else open_seconds)
            if name in failing:
                raise RuntimeError("down")
            return [CALL] if domains else [evidence.PROGRAMME]
        cards, notes = {}, []
        started = time.monotonic()
        with patch.object(scout, "_LANE_DEADLINE", deadline or scout._LANE_DEADLINE):
            reply = scout._run_search_pipeline(scout.search_query(SOLAR), search, diagnostics=notes, card_results=cards,
                                               geography="Kenya", intent=scout._funding_intent(SOLAR))
        return time.monotonic() - started, reply, cards, notes

    def test_searches_overlap(self):
        elapsed, reply, _, notes = self.timed(0.5, 0.5)
        self.assertLess(elapsed, 0.9)
        self.assertIn("develoPPP", reply)
        self.assertIn("Alpha Solar", reply)
        self.assertTrue(any("concurrent lanes=2" in note for note in notes))

    def test_one_slow_or_failed_search_keeps_the_other(self):
        for options, shown, missing in (
            (dict(open_seconds=0, official_seconds=1.5, deadline=0.3), "Alpha Solar", "search of official funder sites didn't finish"),
            (dict(open_seconds=1.5, official_seconds=0, deadline=0.3), "develoPPP", "search of the open web didn't finish"),
            (dict(open_seconds=0, official_seconds=0, failing=("official",)), "Alpha Solar", "search of official funder sites didn't finish"),
            (dict(open_seconds=0, official_seconds=0, failing=("open",)), "develoPPP", "search of the open web didn't finish"),
        ):
            with self.subTest(missing=missing, options=options):
                elapsed, reply, _, notes = self.timed(**options)
                self.assertLess(elapsed, 1.2)
                self.assertIn(shown, reply)
                self.assertIn(missing, reply)
                self.assertTrue(any("follow-up unavailable" in note for note in notes))

    def test_both_failing_is_an_honest_failure(self):
        with patch.object(scout, "_FUNDERS", ()):
            with self.assertRaises(RuntimeError):
                self.timed(0, 0, failing=("open", "official"))
            with self.assertRaises(RuntimeError):
                self.timed(1, 1, deadline=0.1)

    def test_chat_acknowledges_first_and_replies_while_a_search_hangs(self):
        module = harness.load()
        events = []
        async def send(_, message):
            events.append((time.monotonic() - started, message))
        def post(url, headers, json, timeout):
            time.sleep(1.5 if "include_domains" in json else 0.1)
            return Mock(status_code=200, raise_for_status=lambda: None, json=lambda: {"results": [evidence.PROGRAMME]})
        chat = SimpleNamespace(MetadataContent=type("Metadata", (), {}))
        cards = SimpleNamespace(extract_card_response=lambda *_: None)
        ctx = SimpleNamespace(send=send, logger=harness.StorageLogger(), storage=harness.Storage(), session=uuid4())
        async def handle():
            await module.handle_chat(ctx, "agent1q", SimpleNamespace(msg_id=uuid4(), content=[harness.Text("@funding-scout " + SOLAR)]))
            return time.monotonic() - started
        started = time.monotonic()
        with patch.dict(sys.modules, {"uagents_core.contrib.protocols.chat": chat, "uagents_core.contrib.protocols.chat.cards": cards}), \
             patch.dict(os.environ, {"TAVILY_API_KEY": "offline", "FUNDING_SCOUT_AI_DISCOVERY": "0"}), \
             patch.object(module, "TextContent", harness.Text), patch.object(module, "_LANE_DEADLINE", 0.4), \
             patch.object(module, "ChatAcknowledgement", Mock(return_value="ack")), \
             patch.object(module, "create_chat", side_effect=lambda text, *a, **kw: text), \
             patch.object(module, "track_shipmas_user") as telemetry, patch.object(module.requests, "post", side_effect=post):
            elapsed = asyncio.run(handle())
        self.assertEqual(events[0][1], "ack")
        self.assertLess(events[0][0], 0.1)
        self.assertLess(elapsed, 1.2)
        self.assertIn("Alpha Solar", events[-1][1])
        telemetry.assert_called_once()


class SearchLimitTests(unittest.TestCase):
    """The whole-search limit, with a search that never answers in time."""

    def reply(self, flag, search=None):
        module = harness.load()
        sent, logger = [], harness.StorageLogger()
        async def send(_, message):
            sent.append(message)
        chat = SimpleNamespace(MetadataContent=type("Metadata", (), {}))
        cards = SimpleNamespace(extract_card_response=lambda *_: None)
        ctx = SimpleNamespace(send=send, logger=logger, storage=harness.Storage(), session=uuid4())
        async def handle():
            started = time.monotonic()
            await module.handle_chat(ctx, "agent1q", SimpleNamespace(msg_id=uuid4(), content=[harness.Text("@funding-scout " + SOLAR)]))
            return time.monotonic() - started
        def slow(*_):
            time.sleep(0.6)
            return "late answer"
        with patch.dict(sys.modules, {"uagents_core.contrib.protocols.chat": chat, "uagents_core.contrib.protocols.chat.cards": cards}), \
             patch.dict(os.environ, {"FUNDING_SCOUT_AI_DISCOVERY": flag}), patch.object(module, "_SEARCH_LIMIT", 0.2), \
             patch.object(module, "TextContent", harness.Text), patch.object(module, "ChatAcknowledgement", Mock(return_value="ack")), \
             patch.object(module, "create_chat", side_effect=lambda text, *a, **kw: text), \
             patch.object(module, "track_shipmas_user"), patch.object(module, "_search_sync", side_effect=search or slow):
            return asyncio.run(handle()), sent

    def test_both_searches_stalling_still_gets_a_reply(self):
        """The pair raises RuntimeError at its own deadline, before the whole-search limit."""
        _, sent = self.reply("0", RuntimeError("search_timeout"))
        self.assertEqual(sent[0], "ack")
        self.assertIn("stopped instead of keeping you waiting", sent[-1])
        _, sent = self.reply("0", RuntimeError("other"))
        self.assertIn("Live search is temporarily unavailable", sent[-1])  # Not every failure is a timeout.

    def test_limit_leaves_room_for_the_twenty_second_rule(self):
        self.assertEqual(scout._SEARCH_LIMIT, 12)
        self.assertLess(scout._LANE_DEADLINE, scout._SEARCH_LIMIT)
        self.assertLessEqual(scout._LANE_TIMEOUT + 4, scout._SEARCH_LIMIT)  # First search plus follow-up.

    def test_a_stalled_search_gets_an_honest_reply_at_the_limit(self):
        elapsed, sent = self.reply("0")
        self.assertLess(elapsed, 0.5)
        self.assertEqual(sent[0], "ack")
        self.assertIn("stopped instead of keeping you waiting", sent[-1])
        self.assertIn("Narrow it to one sector", sent[-1])
        self.assertIn("try again", sent[-1])

    def test_the_limit_applies_only_when_ai_discovery_is_off(self):
        elapsed, sent = self.reply("1")
        self.assertGreater(elapsed, 0.5)
        self.assertIn("late answer", sent[-1])


class PresentationTests(OfficialCase):
    def test_chat_and_card_group_official_pages_before_other_uncertain_leads(self):
        found = scout.triage_results([CALL, evidence.CENTRE, source("Eta Facility", "Eta Facility offers financing for solar energy businesses in Kenya.")],
                                     query=SOLAR, geography="Kenya", intent=scout._funding_intent(SOLAR))
        reply = scout.format_triage(found, query=SOLAR, intent=scout._funding_intent(SOLAR))
        self.assertLess(reply.index("Official funder pages"), reply.index("Possible leads"))
        card = scout.results_card(found)
        headings = [item["value"] for item in card["root"]["children"] if item.get("type") == "heading"]
        self.assertEqual(headings[0], "Official funder pages \u2014 details to confirm")
        self.assertIn("Official page \u2014 details to confirm", str(card))


if __name__ == "__main__":
    unittest.main()
