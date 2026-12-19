"""Evidence read from the full text of pages the two searches return.

No test makes a live call, and all page wording is invented; see page_cases.py.
"""
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import page_cases as cases
import test_official_search as official

scout, api = official.scout, official.api


class PageCase(official.OfficialCase):
    def run_chat(self, message, opened, funder, *, ai="0", pages=True, matched=False):
        """The hosted search path, with a stubbed provider. Returns (reply, card groups, log, request bodies).

        The checked funder list is off unless ``matched``, so these cases test the live search alone.
        """
        bodies, log, card = [], [], {}

        def post(url, json=None, **_):
            bodies.append(json)
            items = funder if json.get("include_domains") else opened
            items = [{key: value for key, value in item.items() if key != "page_requested" and (pages or key != "raw_content")} for item in items]
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"results": items})

        intent = scout._funding_intent(message)
        exclusions, place = scout._effective_exclusions(message), scout.requested_geography(message)
        query, _ = scout._bounded_search_query(scout._current_wording(message, scout._left_out(intent)), exclusions, place)
        with patch.object(scout.requests, "post", post), patch.dict(os.environ, {"TAVILY_API_KEY": "x", "FUNDING_SCOUT_AI_DISCOVERY": ai}), \
                patch.object(scout, "_FUNDERS", scout._FUNDERS if matched else ()):
            reply = scout._search_sync(query, log, card, exclusions, place, intent)
        self.ranked = card.pop("ranked", None)
        if self.ranked and not matched:
            # These cases check the evidence behind each lead, so read it in full as well as the short reply.
            reply += "\n\n" + scout.format_triage(card, query=query, exclusions=exclusions, intent=intent, work="Evidence")
        return reply, card, log, bodies

    def facts(self, text, query="", title="Call", own_site=True):
        return scout._page_facts(title, scout._page_sentences(text), query, own_site=own_site)

    def lead(self, card, part):
        return next(lead for group in card.values() for lead in group if part in lead["title"])


class LiveCaseTests(PageCase):
    def test_kenya_articles_reports_and_past_deals_are_not_opportunities(self):
        reply, card, log, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        self.assertEqual(card["candidates"], [])
        for text in ("Village sellers", "annual report", "Daily Power News", "12.6 billion"):
            self.assertNotIn(text, reply)
        self.assertIn("between KSh 15,000 and KSh 1,500,000", reply)
        self.assertIn("aimed at young people", reply)

    def test_nigeria_closed_round_is_stated_and_ranked_last(self):
        reply, card, _, _ = self.run_chat(cases.NIGERIA, cases.NIGERIA_OPEN, cases.NIGERIA_OFFICIAL)
        fund = self.lead(card, "TRANSPORT CHALLENGE")
        self.assertEqual(fund["availability"], "closed")
        self.assertIn("Closed January 9, 2026", reply)
        self.assertIn("2 years of operations", reply)
        self.assertIn("EUR 90,000 to EUR 700,000", reply)
        self.assertNotIn("25 million", reply)
        self.assertNotIn("Loanscholar", reply)  # A general list of loans is not an opportunity.
        self.assertLess(reply.index("BLOOM"), reply.index(scout._CLOSED_HEADING))
        self.assertLess(reply.index(scout._CLOSED_HEADING), reply.index("Closed January 9, 2026"))

    def test_nigeria_winners_page_is_a_past_round(self):
        reply, card, _, _ = self.run_chat(cases.NIGERIA, cases.NIGERIA_OPEN, cases.NIGERIA_OFFICIAL)
        winners = self.lead(card, "PREO")
        self.assertIn(winners, card["monitoring_leads"])
        self.assertIn("announces past winners, not an open call", reply)
        self.assertIn("€80,000 up to almost €250,000", reply)
        self.assertNotIn("3.15 million", reply)
        self.assertNotIn("does not say it covers Nigeria", " ".join(winners["uncertainties"]))

    def test_the_order_is_the_same_in_the_card(self):
        _, card, _, _ = self.run_chat(cases.NIGERIA, cases.NIGERIA_OPEN, cases.NIGERIA_OFFICIAL)
        headings = [item["value"] for item in scout.results_card(card)["root"]["children"] if item["type"] == "heading"]
        self.assertEqual(headings[-1], "Opportunities to monitor")
        short = scout.results_card({**card, "ranked": self.ranked})["root"]["children"]
        self.assertEqual([item["value"] for item in short if item["type"] == "heading"][-1], scout._CLOSED_HEADING)

    def test_without_page_text_the_reply_says_status_was_not_checked(self):
        reply, card, _, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL, pages=False)
        self.assertIn("nly a short excerpt could be read", reply)
        self.assertEqual(card["candidates"], [])
        self.assertNotIn("according to the page", reply)


class SecondLiveRunTests(PageCase):
    """What real pages did to the first version: menus, tables, other programmes and a missed date."""

    def test_kenya(self):
        reply, card, log, _ = self.run_chat(cases.KENYA, cases.KENYA_LIVE_2_OPEN, cases.KENYA_LIVE_2_OFFICIAL)
        bright = self.lead(card, "BRIGHT Kenya")
        self.assertEqual(bright["availability"], "closed")
        self.assertIn("Closed September 12, 2025", reply)
        self.assertIn("Matching Funds", reply)
        for text in ("LUMA", "Daily Power News", "Green Loans from Equity", "Lamps Program", "Good Streets", "Frozen Goods", "2 1 3 2 1", "180,000 COMPETITION"):
            self.assertNotIn(text, reply)

    def test_nigeria(self):
        reply, card, log, _ = self.run_chat(cases.NIGERIA, cases.NIGERIA_LIVE_2_OPEN, cases.NIGERIA_LIVE_2_OFFICIAL)
        window = self.lead(card, "WINDOW 2.4")
        self.assertIn("aimed at training or education institutions", " ".join(window["uncertainties"]))
        self.assertLess(reply.index("₦40,000"), reply.index("WINDOW 2.4"))  # A window for institutions is not the first choice.
        self.assertNotIn("young people", " ".join(window["uncertainties"]))
        self.assertIn("a grant of ₦40,000 to nano businesses", reply)
        for text in ("Open Portal", "610,000", "weekly revenue", "Chance Plaza", "lease-to-own", "Loanscholar", "tuition"):
            self.assertNotIn(text, reply)


class ThirdLiveRunTests(PageCase):
    def test_senegal_shows_no_project_papers_articles_or_lenders_elsewhere(self):
        reply, card, _, _ = self.run_chat(cases.SENEGAL, cases.SENEGAL_OPEN, cases.SENEGAL_OFFICIAL)
        self.assertEqual(sum(map(len, card.values())), 0)
        self.assertIn("I didn't find a useful source", reply)
        self.assertIn("**Also worth checking directly:** DER/FJ", reply)  # The national lender comes first.

    def test_rwanda_keeps_the_investors_and_drops_the_articles(self):
        reply, card, _, _ = self.run_chat(cases.RWANDA, cases.RWANDA_OPEN, cases.RWANDA_OFFICIAL)
        self.assertEqual(sum(map(len, card.values())), 2)
        madica, baobab = self.lead(card, "Madica"), self.lead(card, "Baobab")
        self.assertEqual((madica["availability"], baobab["availability"]), ("potentially_actionable",) * 2)
        self.assertEqual(madica["funding_types"], ["equity"])
        self.assertIn("covers Africa or several countries but does not name Rwanda", " ".join(madica["uncertainties"]))
        self.assertNotIn("existing revenue", reply)  # "Ideally a few paying customers" is not a requirement.
        self.assertIn("up to $150,000", reply)
        self.assertNotIn("Are non-profit", reply)


class FourthLiveRunTests(PageCase):
    def test_rwanda_turns_investor_blogs_into_pointers(self):
        reply, card, _, _ = self.run_chat(cases.RWANDA, [], cases.RWANDA_4)
        self.assertEqual(sum(map(len, card.values())), 0)
        line = next(line for line in reply.split("\n") if line.startswith("**Also worth"))
        self.assertIn("Madica", line)
        self.assertIn("Baobab Network", line)
        self.assertNotIn("620M", reply)

    def test_kenya_reads_the_closing_date_and_drops_old_or_empty_leads(self):
        reply, card, _, _ = self.run_chat(cases.KENYA_MIX, cases.KENYA_4_OPEN, cases.KENYA_4_OFFICIAL)
        self.assertIn("Closed September 12, 2025", reply)
        for text in ("Daily Power News", "Lantern-Nuru"):
            self.assertNotIn(text, reply)

    def test_an_old_file_is_flagged_even_if_the_programme_runs_on(self):
        item = cases.page("BRIGHT Kenya MBG Termsheet", cases.KENYA_4_OFFICIAL[0]["url"], cases.KENYA_4_OFFICIAL[0]["content"],
                          "Grants for solar companies in Kenya. Length 5 years (from Q2 2025 to Q1 2030). Companies apply online and must have been in operation for at least two years, with audited accounts for both of them, and a short plan for the next year.")
        reply, _, _, _ = self.run_chat(cases.KENYA_MIX, [], [item])
        self.assertIn("refers to 2025, so it may describe an earlier round", reply)

    def test_senegal(self):
        reply, card, _, _ = self.run_chat(cases.SENEGAL, cases.SENEGAL_4_OPEN, cases.SENEGAL_4_OFFICIAL)
        self.assertIn("loan of €18,000 per company", reply)
        soleil = self.lead(card, "SOLEIL")
        self.assertEqual(soleil["availability"], "closed")
        self.assertIn("Closed October 30, 2026", reply)
        for text in ("PREO", "Overview of new", "Logistics Funding", "Rocket Accelerator", "[...]"):
            self.assertNotIn(text, reply)
        self.assertEqual(sum(map(len, card.values())), 2)


class RequestTests(PageCase):
    def test_page_text_adds_no_provider_call(self):
        _, _, _, bodies = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        self.assertEqual([body["include_raw_content"] for body in bodies], ["markdown", "markdown"])
        self.assertEqual({body["search_depth"] for body in bodies}, {"basic"})

    def test_one_setting_returns_to_excerpts(self):
        with patch.object(scout, "_READ_FULL_PAGES", False):
            _, _, _, bodies = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL, pages=False)
        self.assertEqual([body["include_raw_content"] for body in bodies], [False, False])

    def test_reading_stops_at_its_time_budget(self):
        with patch.object(scout, "_PAGE_READ_BUDGET", -1):
            reply, _, _, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        self.assertNotIn("pages", reply.split("\n")[0])
        self.assertIn("SUNRISE", reply)

    def test_twenty_large_pages_are_read_quickly(self):
        filler = ("The programme supports companies and offers grants up to EUR 50,000 to eligible applicants by 3 March 2024. " * 900)
        big = [cases.page(f"Solar Grant Programme {n}", f"https://site{n}.example/apply", "The programme offers grants to solar businesses in Kenya.",
                          filler) for n in range(20)]
        started = time.monotonic()
        self.run_chat(cases.KENYA, big[:10], big[10:])
        self.assertLess(time.monotonic() - started, scout._PAGE_READ_BUDGET + 2)

    def test_counts_are_measured(self):
        reply, card, _, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        kept = [lead for group in card.values() for lead in group]
        self.assertRegex(reply.split("\n")[0], rf"^🔎 \*\*Searched for \d+\.\ds: checked 5 search results, read 5 pages, kept {len(kept)} leads?, 1 from official funder sites\.\*\*$")

    def test_partial_coverage_is_said_first(self):
        def search(text, *, timeout, domains=None):
            if domains:
                raise scout.requests.Timeout()
            return [cases.page("Alpha Solar Fund", "https://alpha.example/apply", "Alpha Solar Fund provides grants to solar energy businesses in Kenya.", "")]
        reply = scout._run_search_pipeline("solar energy business in Kenya", search, geography="Kenya", intent=scout._funding_intent(cases.KENYA))
        self.assertTrue(reply.startswith("**Partial results.** The search of official funder sites didn't finish"))
        self.assertIn("come only from the open web. Treat them as preliminary", reply)
        self.assertNotIn("The search of official funder sites failed", reply)  # Said once, at the top.

    def test_first_result_has_no_website_link(self):
        reply, _, _, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        self.assertNotIn("lovable.app", reply)
        self.assertIn("(preview)", scout._WEBSITE_NOTE)  # The flow it opens is simulated.

    def test_funders_the_search_missed_are_pointers_only(self):
        reply, card, _, _ = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL)
        line = next(line for line in reply.split("\n") if line.startswith("**Also worth checking directly"))
        self.assertIn("I haven't checked whether they are open or cover Kenya", line)
        self.assertNotIn("Youth Enterprise", line)  # Already shown as a lead.
        self.assertEqual(line.count("https://"), 3)
        self.assertNotIn("Madica", line)  # An equity investor, and this founder wants none.
        self.assertEqual(sum(map(len, card.values())), 1)

    def test_website_also_asks_for_page_text(self):
        sent = {}
        with patch.object(api.requests, "post", side_effect=lambda url, json=None, **_: sent.update(json) or SimpleNamespace(
                raise_for_status=lambda: None, json=lambda: {"results": []})):
            api.TavilyQuickScoutProvider("x").search("q", timeout=7)
        self.assertEqual(sent["include_raw_content"], "markdown")
        self.assertEqual(sent["search_depth"], "basic")  # The price depends on this, not on page text.


class StatusTests(PageCase):
    def test_dates(self):
        for text, status, shown in (
            ("The call will close on 31 January 2025 at 23:59 UTC.", "closed", "Closed January 31, 2025"),
            ("Deadline: Jan 15, 2027", "potentially_actionable", "closes January 15, 2027"),
            ("Application deadline\n2027-02-01", "potentially_actionable", "closes February 1, 2027"),
            ("Applications open on 5 January 2027 and close on 28 February 2027.", "upcoming", "Opens January 5, 2027"),
            ("The current call for applications runs from November 15 to December 31, 2026.", "potentially_actionable", "closes December 31, 2026"),
            ("The deadline is 18 December 2026.", "potentially_actionable", "closes December 18, 2026"),
        ):
            with self.subTest(text):
                facts = self.facts(text)
                self.assertEqual(facts["availability"], status)
                self.assertIn(shown, " ".join(facts["notes"]))

    def test_other_dates_are_not_deadlines(self):
        for text in (
            "Final reports are due by 31 March 2027.", "Questions must be submitted by 5 January 2027.",
            "Posted on 3 May 2026 by the team in Nairobi.", "The project must be completed by 30 June 2028.",
            "Deadline: 31 December", "Join the closing event on 4 March 2027 in Lagos for all partners.",
        ):
            with self.subTest(text):
                self.assertEqual(self.facts(text)["availability"], "")

    def test_wording_without_a_date(self):
        for text, status in (
            ("Applications are now closed for this programme.", "closed"), ("We are no longer accepting applications this year.", "closed"),
            ("The call is currently open to companies in Kenya.", "potentially_actionable"), ("Applications are accepted on a rolling basis all year.", "potentially_actionable"),
            ("Once applications are closed, we will contact everyone who applied.", ""), ("[Apply now](https://x.example)", ""),
        ):
            with self.subTest(text):
                self.assertEqual(self.facts(text)["availability"], status)

    def test_an_old_page_that_says_open_is_not_open(self):
        facts = self.facts("Applications are now open for the 2023 programme across Africa.")
        self.assertEqual(facts["availability"], "")
        self.assertIn("latest date is 2023", facts["concerns"][0])

    def test_conflicting_dates_are_reported(self):
        facts = self.facts("Round one: applications close on 1 March 2026.\nRound two: applications close on 1 March 2027.")
        self.assertEqual(facts["availability"], "potentially_actionable")
        self.assertIn("more than one closing date", facts["concerns"][0])

    def test_silence_stays_uncertain(self):
        self.assertIn("does not say whether applications are open", self.facts("We offer loans to small businesses in Ghana.")["concerns"][0])

    def test_related_posts_and_other_programmes_do_not_set_status(self):
        text = "This grant supports farms in Ghana with equipment and training each year, through local partners." * 2
        self.assertEqual(self.facts(text + "\n\n## Related posts\n\nDeadline: 3 March 2027\n", own_site=False)["availability"], "")
        self.assertEqual(self.facts("Acme Seed Fund applications close on 3 March 2027.", title="Beta Farm Grant", own_site=False)["availability"], "")

    def test_next_round_is_kept(self):
        facts = self.facts("The call closed on 31 January 2025.\nThe next call is expected in 2027.")
        self.assertIn("Next round — The next call is expected in 2027.", facts["notes"])


    def test_closed_calls_are_kept_on_the_radar(self):
        facts = self.facts("The call closed on 30 June 2026.\nThe call for applications takes place twice a year.")
        self.assertIn("Next round — The call for applications takes place twice a year.", facts["notes"])
        lead = {"availability": "closed", "evidence_notes": facts["notes"]}
        self.assertIn("keeping on your radar. Use the timing above", scout._lead_next_action(lead))
        self.assertIn("doesn't say if or when it reopens", scout._lead_next_action({"availability": "closed", "evidence_notes": []}))


class EligibilityTests(PageCase):
    EARLY = "pre-revenue electric mobility startup"

    def concerns(self, text, query=EARLY):
        return " ".join(self.facts(text, query)["concerns"])

    def test_track_record(self):
        for text in ("Applicants must have operated for a minimum of two (2) full accounting years.", "Companies should have been trading for at least 2 years.",
                     "Submit audited accounts for the last two years, with a track record."):
            with self.subTest(text):
                self.assertIn("2 years of operations", self.concerns(text))
                self.assertNotIn("rule out", self.concerns(text, "revenue-generating solar business"))

    def test_other_periods_are_not_a_track_record(self):
        for text in ("The team needs at least 5 years of experience in operating companies.", "Provide financial projections for at least 3 years for the registered company.",
                     "Loans are repaid over 2 years by registered businesses."):
            with self.subTest(text):
                self.assertNotIn("rule out", self.concerns(text))

    def test_revenue(self):
        self.assertIn("ask for existing revenue", self.concerns("Start-ups must show a proof of concept and initial revenues."))
        self.assertNotIn("existing revenue", self.concerns("Pre-revenue start-ups are eligible and no revenue is required."))

    def test_reserved_groups(self):
        text = "The loan is only for women-led businesses in Ghana."
        self.assertIn("women-led", self.concerns(text))
        self.assertNotIn("women-led", self.concerns(text, "women-led fashion business"))
        self.assertNotIn("women-led", self.concerns("Applications from women-led businesses are especially encouraged and eligible."))

    def test_co_funding_is_shown(self):
        self.assertIn("Financing terms — Applicants must raise matching funds of at least 50%", " ".join(
            self.facts("Applicants must raise matching funds of at least 50% of the budget.")["notes"]))


class AmountTests(PageCase):
    def amount(self, text):
        return next((note for note in scout.evidence_notes(text) if note.startswith("Reported amount")), "")

    def test_fund_size_is_never_an_award(self):
        for text in ("Kilima is a Ksh.12.6 billion private sector fund that provides loans.", "The programme will award €3.15 million in grants to 18 companies.",
                     "A €20 million initiative for clean energy businesses.", "The total budget is USD 5 million for grants.", "Electricity reached 120 million people."):
            with self.subTest(text):
                self.assertEqual(self.amount(text), "")

    def test_award_size_is_kept(self):
        for text in ("Grants range from EUR 90,000 to EUR 700,000 for each company.", "Maximum loan of KShs. 1,500,000 for each business.",
                     "Individual grants of up to €250,000 from the €6.5 million programme.", "Winners receive $5,000 in seed capital."):
            with self.subTest(text):
                self.assertIn(text.replace("KShs.", "KShs")[:30], self.amount(text))


class CapitalMixTests(PageCase):
    def query(self, text, official=False):
        return scout._discovery_query(text, scout.requested_geography(text), scout._funding_intent(text), official=official)

    def test_kinds_of_capital_are_not_a_sector(self):
        for need in ("a mix of equity, debt and grants", "working capital", "patient capital", "blended finance"):
            with self.subTest(need):
                self.assertEqual(scout._activity_terms(f"I run a solar business in Kenya. I need {need}", "Kenya"), ["solar"])
        self.assertIn("patient", scout._activity_terms("I run a patient care app in Uganda", "Uganda"))

    def test_no_preference_searches_every_kind(self):
        text = "I run a revenue-generating solar business in Kenya. I need funding"
        self.assertIn("grants or business loans or equity investors", self.query(text))
        self.assertNotIn("equity", self.query(text + ", no equity"))
        self.assertIn("working capital", self.query(text.replace("funding", "working capital")))

    def test_investors_are_pitched_not_applied_to(self):
        self.assertIn("pitch", self.query("I'm raising equity for a fintech in Rwanda", official=True))
        self.assertIn("call for applications", self.query("I need grants for a fintech in Rwanda", official=True))

    def test_one_kind_of_capital_does_not_fill_the_list(self):
        def found(name, kind):
            return cases.page(f"{name} Solar Fund", f"https://{name.lower()}.example/apply", f"{name} Solar Fund provides {kind} to solar energy businesses in Kenya.", "")
        results = [found(name, "grants") for name in ("Alpha", "Beta", "Gamma", "Delta", "Zeta")] + [found("Omega", "loans"), found("Sigma", "equity")]
        _, card, _, _ = self.run_chat("I run a revenue-generating solar energy business in Kenya. I need funding", results, [])
        kinds = [kind for group in card.values() for lead in group for kind in lead["funding_types"]]
        self.assertEqual(len(kinds), 5)
        self.assertLessEqual({"grant", "loan", "equity"}, set(kinds))


class OpenCallTests(PageCase):
    def test_open_official_call_leads_and_an_entry_barrier_lowers_it(self):
        call = cases.page("Call for applications Ventures", "https://www.developpp.de/synthetic/application/ventures/", "Send your start-up's application for growth funding in Nigeria. Apply now.",
                          "The current call for applications runs from November 15 to December 31, 2026 in Egypt, Kenya, Nigeria and Tanzania. We offer grants of up to "
                          "100,000 euros to start-ups. Start-ups need a working product and initial revenues. Matching funds of at least the same amount must be raised.")
        reply, card, _, _ = self.run_chat("I run a revenue-generating solar business in Nigeria. I want grants, no equity.", [], [call, *cases.NIGERIA_OFFICIAL])
        first = card["research_pointers"][0]  # It names no sector, so it is listed as an official page to confirm.
        self.assertEqual((first["availability"], first["funder"]), ("potentially_actionable", "develoPPP"))
        self.assertLess(reply.index("Call for applications"), reply.index(scout._CLOSED_HEADING))
        self.assertIn("Open; closes December 31, 2026", reply)
        self.assertIn("100,000 euros", reply)
        self.assertIn("Matching funds", reply)
        reply, card, _, _ = self.run_chat(cases.NIGERIA, [], [call, *cases.NIGERIA_OFFICIAL])
        self.assertEqual(card["candidates"], [])
        self.assertIn("you said you are pre-revenue", reply)

    def test_build_marker_matches_line_one(self):
        self.assertEqual(open(scout.__file__, encoding="utf-8").readline().strip(), f"# FUNDING SCOUT BUILD: {scout._BUILD}")

    def test_rules_name_no_funder_country_or_sector(self):
        source = open(scout.__file__, encoding="utf-8").read()
        rules = source[source.index("_MONTHS = r"):source.index("def _assess_evidence")]
        for name in ("preo", "develoPPP", "kenya", "nigeria", "solar", "mobility", "youthfund"):
            self.assertNotIn(name.casefold(), rules.casefold())


if __name__ == "__main__":
    unittest.main()
