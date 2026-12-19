"""The checked funder list, matched before the live search. No test makes a live call."""
import os
import sys
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
import page_cases as cases
from test_page_evidence import PageCase, scout


def names(message):
    return [row[0] for row in scout._funder_matches(message, scout.requested_geography(message), scout._funding_intent(message))]


class ListTests(unittest.TestCase):
    def test_every_row_is_usable(self):
        countries = {name.casefold() for name in scout._AFRICAN_COUNTRIES}
        for name, url, kinds, places, stages, focus, people, size, offer, note in scout._FUNDERS:
            with self.subTest(name=name):
                self.assertTrue(urlsplit(url).hostname)
                self.assertLessEqual(set(kinds.split()), {"grant", "loan", "equity", "guarantee", "accelerator", "working", "patient"})
                self.assertTrue(set(kinds.split()) - {"working", "patient"})
                self.assertTrue(stages and set(stages.split()) <= {"pre", "early", "growth"})
                for place in places.casefold().split(", "):
                    self.assertIn(place.removeprefix("not "), countries)
                self.assertIn(focus, {"", *scout._FOCUS_WORDS})
                self.assertIn((people, size), {(p, s) for p in ("", "women", "youth") for s in ("", "big", "large")})
                self.assertTrue(offer.endswith("."))
                self.assertNotIn("@", offer + note)  # No personal contact details.
        self.assertEqual(len({row[0] for row in scout._FUNDERS}), len(scout._FUNDERS))


class FreeTypingTests(unittest.TestCase):
    """Typos, corrections and loose wording seen in live chats."""

    def route(self, *messages):
        pending = None
        for message in messages:
            text, reply, action = scout._route_chat_request(message, pending)
            pending = {"text": text, "ask": "details" if action == "save" else "refine"}
        return text, reply

    def test_a_mistyped_country_is_read_and_earlier_answers_are_kept(self):
        text, reply = self.route("I am a really early fintech at the ideation phase, i am looking at funding or accelerators",
                                 "I am in Kenyam we are pre revenue and I am open to all funding types")
        self.assertIsNone(reply)
        self.assertEqual(scout.requested_geography(text), "Kenya")
        self.assertIn("fintech", text)
        self.assertTrue(names(text))

    def test_a_corrected_country_replaces_the_first(self):
        first = "Find grants for my revenue-generating solar business in Nigeria"
        for correction in ("I meant Ghana", "sorry, I meant Ghana", "No, it's Ghana, not Nigeria", "Oops, I meant to say Ghana."):
            with self.subTest(correction=correction):
                text, reply = self.route(first, correction)
                self.assertIsNone(reply)
                self.assertEqual(scout.requested_geography(text), "Ghana")
                self.assertNotIn("Nigeria", text)

    def test_people_words_name_the_place(self):
        for message, place in (
            ("I am looking for accelerators that take african startups", "Africa"),
            ("Looking for investors for a Kenyan logistics company", "Kenya"),
            ("Funding for South African women-led startups", "South Africa"),
            ("Find grants for an African food business in France", "France"),
            ("Find grants for my African American owned bakery business in Ohio", "Ohio"),
        ):
            with self.subTest(message=message):
                self.assertEqual(scout.requested_geography(message), place)
        self.assertIn("MEST Africa", names("I am looking for accelerators that take african startups"))

    def test_real_places_and_ordinary_words_are_not_changed(self):
        for message in ("Find grants for a farm in Germany", "We sell Kenyan coffee in Niger", "Funding for a business in Guyana",
                        "Our malaria company in Mali needs a loan", "I run a Somali restaurant in Minnesota", "Funding in Georgia, Siberia or Austria"):
            self.assertEqual(scout._fix_country_typos(message), message)

    def test_a_stated_stage_is_not_asked_for_again(self):
        for stage in ("early-revenue", "at the ideation phase", "generating revenue", "pre-revenue"):
            message = f"Find grants for my agritech business in Kenya, {stage}"
            self.assertNotIn("What stage", scout.fallback_guidance(message, (), scout._funding_intent(message)))


class WebsiteTests(unittest.TestCase):
    """The website uses the same checked list as the chat agent."""

    def ask(self, message, responses):
        from quick_scout_api import MockQuickScoutProvider, QuickScoutService
        return QuickScoutService(MockQuickScoutProvider(responses), log=lambda record: None).execute({"message": message})

    def test_website_shows_the_same_funders_as_chat(self):
        for message in (
            "I run a revenue-generating solar energy business in Kenya. I'm open to a mix of equity, debt and grants.",
            "Find grants for a revenue-generating agritech business in Nigeria",
        ):
            with self.subTest(message=message):
                response = self.ask(message, [[], []])
                leads = response["results"]["candidates"] + response["results"]["monitoring_leads"]
                self.assertEqual(sorted(lead["title"] for lead in leads), sorted(names(message)))
                self.assertIn("from my checked list", response["message"])
                for lead in leads:
                    self.assertIn("from my checked list", lead["funding_type_label"])
                    self.assertNotIn("checked", lead)
                    self.assertTrue(lead["url"].startswith("https://"))

    def test_matches_survive_a_failed_search(self):
        import requests
        response = self.ask("Find grants for a revenue-generating solar business in Kenya", [requests.Timeout(), requests.Timeout()])
        self.assertEqual((response["status"], response["result_kind"]), ("partial", "funding_results"))
        self.assertTrue(response["results"]["candidates"])
        self.assertIn("didn't finish", response["message"])

    def test_named_funder_comes_first(self):
        response = self.ask("Find the official application page and eligibility requirements for develoPPP Ventures in Kenya.", [[], []])
        self.assertEqual([lead["title"] for lead in response["results"]["candidates"]], ["develoPPP Ventures"])

    def test_outside_africa_nothing_is_matched(self):
        response = self.ask("Find grants for a revenue-generating logistics business in Germany", [[], []])
        self.assertEqual(response["result_kind"], "empty")


class MatchTests(unittest.TestCase):
    def test_country_stage_sector_and_capital(self):
        cases_ = (
            ("Find working capital for a revenue-generating food processing business in Uganda", "Uganda Development Bank (SME Kazi loan)", "Kenya Industrial Estates"),
            ("Find funding for a pre-revenue climate startup in Ghana.", "Tony Elumelu Foundation", "Nithio"),
            ("Find debt for an established electric mobility company in Kenya", "Nithio", "Tony Elumelu Foundation"),
            ("Find grants for a solar business in South Africa", "develoPPP Ventures", "PREO"),
            ("Find a loan for my youth-led shop in Kenya", "Youth Enterprise Development Fund (Vuka loan)", "Kenya Industrial Estates"),
        )
        for message, expected, absent in cases_:
            with self.subTest(message=message):
                found = names(message)
                self.assertIn(expected, found)
                self.assertNotIn(absent, found)
                self.assertLessEqual(len(found), 3)

    def test_women_only_funds_need_a_woman_founder(self):
        self.assertEqual(names("women-led food processing business in Nigeria, find working capital")[0], "Bank of Industry (GLOW loan)")
        self.assertNotIn("Bank of Industry (GLOW loan)", names("food processing business in Nigeria, find working capital"))

    def test_exclusions_hold(self):
        for message in ("fintech startup in Nigeria, pre-revenue, no equity", "Find equity-free funding for an edtech startup in Rwanda"):
            rows = scout._funder_matches(message, scout.requested_geography(message), scout._funding_intent(message))
            self.assertTrue(rows)
            for row in rows:
                self.assertTrue({"grant", "loan"} & set(row[2].split()))

    def test_a_mix_shows_more_than_one_kind(self):
        message = "Find a mix of equity, debt and patient capital for a revenue-generating electric mobility company in Kenya"
        rows = scout._funder_matches(message, "Kenya", scout._funding_intent(message))
        self.assertTrue({"loan", "equity"} <= {kind for row in rows for kind in row[2].split()})

    def test_a_local_shop_is_not_sent_to_venture_capital(self):
        for message in ("I run a bakery in Ethiopia and need investors", "Find funding for my tailoring shop in Zambia"):
            rows = scout._funder_matches(message, scout.requested_geography(message), scout._funding_intent(message))
            self.assertFalse([row[0] for row in rows if row[5] == "tech"])

    def test_the_second_batch_fills_thin_countries(self):
        for message, expected in (("Find a loan for a revenue-generating bakery in Tanzania", "GroFin"),
                                  ("Find a loan for a revenue-generating clinic in Cameroon", "Sabou Capital"),
                                  ("I run a growth-stage logistics company in Senegal. I need working capital.", "Sabou Capital")):
            self.assertIn(expected, names(message))
        self.assertEqual(scout._covers("West Africa, Central Africa", "Kenya"), 0)
        self.assertEqual(scout._covers("West Africa, Central Africa", "Cameroon"), 1)

    def test_an_unstated_stage_or_closed_fund_ranks_below_a_clear_match(self):
        found = names("Find investors for an early-stage fintech in Kenya")
        self.assertNotIn("Renew Capital", found)
        self.assertNotIn("Voltron Capital", found)

    def test_outside_africa_or_unknown_place(self):
        self.assertEqual(names("fintech startup in Germany"), [])
        self.assertEqual(names("fintech startup looking for investors"), [])

    def test_north_africa_is_not_sub_saharan(self):
        self.assertEqual(scout._covers("Sub-Saharan Africa", "Egypt"), 0)
        self.assertEqual(scout._covers("Sub-Saharan Africa, not South Africa", "South Africa"), 0)
        self.assertEqual(scout._covers("Cote d'Ivoire, Egypt", "Côte d’Ivoire"), 2)

    def test_a_passed_deadline_is_not_shown_as_current(self):
        rows = [row for row in scout._FUNDERS if row[0] == "develoPPP Ventures"]
        self.assertIn("closes December 31, 2026", scout._matches_text(rows, "solar", "Kenya"))
        with patch.object(scout, "date", SimpleNamespace(today=lambda: date(2027, 1, 5))):
            later = scout._matches_text(rows, "solar", "Kenya")
        self.assertIn("The last call I saw closed December 31, 2026", later)
        self.assertNotIn("current call", later)


class ReplyTests(PageCase):
    def test_checked_and_live_results_share_one_short_list(self):
        reply, card, log, bodies = self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL, matched=True)
        self.assertIn(f"last reviewed the checked funders on {scout._FUNDERS_CHECKED}", reply)
        self.assertLessEqual(len(self.ranked["top"]) + len(self.ranked["more"]), 5)
        self.assertEqual(len(bodies), 2)
        self.assertTrue(any("matched funders=" in note for note in log))
        self.assertNotIn("Also worth checking directly", reply)

    def test_old_news_about_a_matched_funder_is_not_repeated(self):
        reply, card, _, _ = self.run_chat(cases.NIGERIA, cases.NIGERIA_OPEN, cases.NIGERIA_OFFICIAL, matched=True)
        self.assertIn("PREO", [item["name"] for item in self.ranked["closed"]])
        self.assertNotIn("announces winners", reply)

    def test_live_section_keeps_only_leads_that_add_something(self):
        old = cases.page("[PDF] Guidelines: Call for Proposals 2025", "https://eepafrica.org/synthetic/2025/Guidelines.pdf",
                         "The fund offers grants to clean energy companies in Africa.", "The fund offers grants to clean energy companies in Africa. Call for Proposals 2025.")
        named = cases.page("Step-by-Step Grants - AECF", "https://www.aecfafrica.org/synthetic/step-by-step-grants", "Supports solar companies in Kenya.",
                           "This programme hopes to help solar companies in Kenya grow. Applicants submit a proposal. "
                           "Companies that meet the selection criteria will be asked to bid for the funding, and a local team will answer questions by phone each week.")
        closed = cases.KENYA_4_OFFICIAL[0]
        reply, card, _, _ = self.run_chat(cases.KENYA_MIX, [], [old, named, closed], matched=True)
        self.assertNotIn("Guidelines", reply)
        self.assertIn("Step-by-Step Grants - AECF", reply)
        radar = reply.split(scout._CLOSED_HEADING)[1]
        self.assertIn("Closed September 12, 2025", radar)
        self.assertIn(closed["url"], radar)

    def test_a_thin_page_stays_with_advice_to_contact_the_funder(self):
        thin = cases.page("Green Growth Programme - AECF", "https://www.aecfafrica.org/synthetic/green-growth", "Supports solar companies in Kenya.",
                          "This programme hopes to help solar companies in Kenya grow. Applicants submit a proposal. "
                          "Companies that meet the selection criteria will be asked to bid for the funding, and a local team will answer questions by phone each week.")
        reply, _, _, _ = self.run_chat(cases.KENYA_MIX, [], [thin], matched=True)
        self.assertIn("Green Growth Programme", reply)
        self.assertIn("Contact them to confirm what they fund", reply)

    def test_windows_for_institutions_and_old_catalogues_are_left_out(self):
        window = cases.page("CTCF WINDOW 2.4 TERM SHEET", "https://www.aecfafrica.org/synthetic/uploads/2026/11/Term-sheet_CTCF-Window-2.4.pdf", "Nigeria Clean Transport Challenge Fund (CTCF) grants for solar training.",
                            "Nigeria Clean Transport Challenge Fund (CTCF) offers grants for solar energy training. Eligible organizations: accredited private and public training institutions. Apply now.")
        snapshots = cases.page("Investor Forum Project Snapshots", "https://www.afdb.org/synthetic/Project_Snapshots.pdf", "The project would deploy 25 solar installations in Nigeria. Seeking equity and grants.", "")
        reply, card, _, _ = self.run_chat("Operating in Nigeria; I need funding; business activity: solar kits for farmers; additional business stage: pre-revenue", [], [window, snapshots], matched=True)
        self.assertEqual(sum(map(len, card.values())), 0)
        self.assertIn("Delta40", reply)

    def test_old_news_from_other_sites_is_left_out(self):
        lead = {"title": "Firms receive Sh275 million", "url": "https://radionews.example/business/2022/06/firms-receive", "uncertainties": [], "funder": ""}
        new = dict(lead, url=f"https://news.example/{date.today().year}/06/open-call")
        funder = dict(lead, url="https://www.aecfafrica.org/synthetic/uploads/2022/06/guide.pdf", funder="AECF")
        kept = scout._only_useful_leads({"candidates": [], "research_pointers": [lead, new, funder], "monitoring_leads": []})
        self.assertEqual(kept["research_pointers"], [new, funder])

    def test_only_closed_calls_found(self):
        reply, _, _, _ = self.run_chat(cases.KENYA_MIX, [], [cases.KENYA_4_OFFICIAL[0]], matched=True)
        self.assertNotIn("found live", reply.split(scout._CLOSED_HEADING)[0])

    def test_matches_survive_a_failed_live_search(self):
        def down(*_, **__):
            raise scout.requests.RequestException("down")
        log = []
        with patch.object(scout, "_search_both", down):
            reply = scout._run_search_pipeline(cases.KENYA, None, diagnostics=log, geography="Kenya", intent=scout._funding_intent(cases.KENYA))
        self.assertIn("### 1. ", reply)
        self.assertIn("**Live search didn't finish**", reply)
        self.assertTrue(any("live search failed type=RequestException" in note for note in log))


def replies(*turns):
    """Route several turns as the chat does. Returns (request, reply, action) of the last one."""
    pending = None
    for text in turns:
        request, reply, action = scout._route_chat_request(text, pending)
        if action == "save":
            pending = {"text": request, "ask": "details"}
    return request, reply, action


class ConversationTests(unittest.TestCase):
    """Built from replies seen in live testing."""

    def test_a_typo_still_gets_all_four_questions(self):
        for text in ("I need funding for my cpmpany", "I need funding for my bussiness", "Help me find funding for my business."):
            with self.subTest(text=text):
                _, reply, action = replies(text)
                self.assertEqual(action, "save")
                for question in ("1. Which country", "2. What your business does", "3. Its stage", "4. Optionally"):
                    self.assertIn(question, reply)

    def test_asking_for_advice_is_not_a_business_activity(self):
        for text in ("Help me figure out what funding is right for my business.", "Which kinds of funding would suit my company?",
                     "Tell me about funding options that fit a new business", "Help me find funding for my business. Grants only, no equity."):
            with self.subTest(text=text):
                _, reply, action = replies(text)
                self.assertEqual(action, "save")
                self.assertIn("What your business does", reply)

    def test_country_alone_still_asks_for_the_rest(self):
        _, reply, action = replies("I need funding for my cpmpany", "Nigeria")
        self.assertEqual(action, "save")
        self.assertIn("**Country:** Nigeria", reply)
        for question in ("1. What your business does", "2. Its stage", "3. Optionally"):
            self.assertIn(question, reply)

    def test_real_sectors_are_not_read_as_typos(self):
        for sector in ("grains", "farming", "gaming", "composting", "fishing", "trading"):
            self.assertTrue(scout._has_activity(f"I need funding for {sector}"), sector)

    def test_labelled_listed_and_plain_answers_are_filed(self):
        answers = (
            ("Country: United States. Sector: SaaS for small business accounting. Stage: Pre-revenue. Preference: Grants only.", "United States", "SaaS for small business accounting"),
            ("Nigeria. Solar kits. Pre-revenue. Grants only.", "Nigeria", "Solar kits"),
            ("1. Kenya\n2. Solar installation\n3. Pre-revenue\n4. Grants only", "Kenya", "Solar installation"),
            ("Country: Kenya\nSector: agritech\nStage: pre-revenue\nFunding: grants only", "Kenya", "agritech"),
        )
        for text, country, activity in answers:
            with self.subTest(text=text):
                request, reply, action = replies("Help me find funding for my business.", text)
                self.assertEqual((reply, action), (None, "merged"))
                self.assertEqual(scout.requested_geography(request), country)
                self.assertIn(f"business activity: {activity};", request)
                self.assertRegex(request.casefold(), "stage: pre-revenue")
                self.assertEqual(scout._funding_intent(request)["types"], {"grant"})

    def test_country_inside_a_sentence_is_found(self):
        request, reply, _ = replies("I need funding", "We sell solar kits across Kenya and make revenue")
        self.assertIsNone(reply)
        self.assertEqual(scout.requested_geography(request), "Kenya")
        self.assertEqual(scout._country_mentioned("We work in Kenya and Uganda"), "")
        self.assertEqual(scout._country_mentioned("We trade across South Sudan"), "South Sudan")

    def test_exclusion_then_only_keeps_the_wanted_type(self):
        for text, wanted in (("no equity investors, grants only", "grant"), ("Help me narrow my funding search \u2014 no equity investors, grants only.", "grant"),
                             ("no loans, only grants", "grant"), ("no equity, loans only", "loan"), ("no equity or grants but only loans", "loan"), ("Grants only, no equity", "grant")):
            with self.subTest(text=text):
                intent = scout._funding_intent(text)
                self.assertEqual(intent["types"], {wanted})
                self.assertNotIn(wanted, intent["exclusions"])

    def test_the_public_starter_prompt_asks_for_what_is_missing(self):
        _, reply, action = replies("Help me narrow my funding search \u2014 no equity investors, grants only.")
        self.assertEqual(action, "save")
        self.assertIn("**Funding preference:** Grants only", reply)
        for question in ("1. Which country", "2. What your business does", "3. Its stage"):
            self.assertIn(question, reply)

    def test_a_short_funder_name_is_recognised(self):
        self.assertEqual(scout._named_funder("Help me understand the eligibility requirements for develoPPP.")[0], "develoPPP Ventures")
        for text in ("Find programmes my startup can apply to in Kenya", "Launch a programme and apply in Ghana", "Am I eligible for grants to renew capital equipment?"):
            self.assertIsNone(scout._named_funder(text), text)

    def test_a_first_message_with_labels_searches(self):
        request, reply, _ = replies("Country: Kenya. Sector: agritech. Stage: early revenue. Funding: loans")
        self.assertIsNone(reply)
        self.assertEqual(scout.requested_geography(request), "Kenya")


class NamedFunderTests(PageCase):
    ASK = "Can you help me find the official application page and current eligibility requirements for develoPPP Ventures in Kenya?"
    ARTICLE = cases.page("develoPPP Ventures Calls for Applications \u2014 Business Gazette", "https://gazette.example/developpp-ventures-calls-for-applications",
                         "A new cohort of the develoPPP Ventures program starts in Kenya.", "To be eligible for funding, startups must have made their first sales.")

    def test_official_page_comes_first_with_timing_and_next_step(self):
        reply, _, _, bodies = self.run_chat(self.ASK, [self.ARTICLE], [], matched=True)
        self.assertTrue(reply.startswith("\U0001f50e **Searched for"))
        self.assertIn("**Official page: develoPPP Ventures**", reply)
        self.assertNotIn(self.ARTICLE["url"], reply)  # Another site's article adds nothing to the funder's own page.
        for text in ("**What it offers:**", "**How sure this is:**", "I haven't confirmed that your business qualifies", "**Next:** Open the official page."):
            self.assertIn(text, reply)
        self.assertNotIn("Let's narrow your search", reply)
        self.assertEqual(len(bodies), 2)
        self.assertEqual([body.get("include_domains") for body in bodies if body.get("include_domains")], [["developpp.de"]])

    def test_the_reply_does_not_contradict_the_official_page(self):
        page = cases.page("develoPPP Ventures \u2013 Support for growing start-ups", "https://www.developpp.de/synthetic/startups",
                          "develoPPP Ventures is open in Kenya and Nigeria.",
                          "develoPPP Ventures is open in C\u00f4te d'Ivoire, Ghana, Kenya, Nigeria and Tanzania. Rules for taking part in develoPPP Ventures. "
                          "The programme provides non-dilutive capital of 90,000 euros for growing young companies. Apply before December 31! Teams hear back within eight weeks.")
        for official in ([page], []):
            reply, card, _, _ = self.run_chat(self.ASK, [], official, matched=True)
            self.assertNotIn("couldn't confirm a current official application route", reply)
            self.assertNotIn("Contact them directly", reply)
            self.assertIn("Countries can change with each call", reply)
        reply, card, _, _ = self.run_chat(self.ASK, [], [page], matched=True)
        lead = next(lead for group in card.values() for lead in group)
        self.assertEqual(lead["funding_types"], ["grant"])
        self.assertNotIn("does not confirm the funding type", reply)

    def test_a_country_outside_the_list_is_said(self):
        reply, _, _, _ = self.run_chat(self.ASK.replace("Kenya", "Ghana"), [], [], matched=True)
        self.assertIn("Ghana is not on the list I have", reply)

    def test_outside_africa_says_so_and_asks_what_next(self):
        answer = "Here are the details for my business: 1. Country: United States. 2. Sector: AI-powered SaaS for healthcare administration. 3. Stage: Pre-revenue, seed stage. 4. Preference: Grants only, seeking $50,000."
        request, reply, _ = replies("Help me find funding for my business.", answer)
        self.assertIsNone(reply)
        self.assertEqual(scout.requested_geography(request), "United States")
        reply, _, _, _ = self.run_chat(request, [], [], matched=True)
        self.assertIn("I specialise in funding across Africa", reply)
        self.assertIn("For the United States, I only have the live search", reply)
        self.assertIn("Would loans or equity also work for you?", reply)
        self.assertEqual(scout._followup_question(reply), "refine")
        merged, asked, action = scout._route_chat_request("loans are fine too", {"text": request, "ask": "refine"})
        self.assertEqual((asked, action), (None, "merged"))
        self.assertIn("loan", scout._funding_intent(merged)["types"])
        reply, _, _, _ = self.run_chat(cases.KENYA, [], [], matched=True)
        self.assertNotIn("I specialise in funding across Africa", reply)

    def test_every_search_shows_how_long_it_took(self):
        for message in ("Find the official application page and eligibility requirements for Acme Growth Programme in Kenya.",
                        "Operating in United States; I need funding; business activity: accounting software; funding preference: Grants only"):
            reply, _, _, _ = self.run_chat(message, [], [])
            self.assertIn("**Searched for", reply)


if __name__ == "__main__":
    unittest.main()
