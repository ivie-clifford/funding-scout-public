"""Lead acceptance, search wording, excerpts, logging and API presentation.

Programmes, installers and addresses are invented; no test makes a live call.
"""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

import test_funding_relevance as relevance
import quick_scout_api as api

scout, source, search, REQUEST = relevance.scout, relevance.source, relevance.search, relevance.REQUEST
STRICT = "Grants only for a pre-revenue solar energy business operating in Kenya"

COMPANY_LIST = source(
    "Best Solar Energy Companies in Kenya 2025-2026",
    "# Best Solar Energy Companies in Kenya ## Why Solar The government supports off-grid initiatives for rural areas "
    "through grants and funding programs. ## Affordability Some corporations offer pay-as-you-go systems or reasonable "
    "financing plans to make solar energy available for everyone.", "https://installer.example/best-solar-energy-companies-in-kenya")
ARCHIVE = source(
    "solar energy companies in kenya - Sunny Installers",
    "## Solar Financing Options in Kenya Bank loans for solar system purchase in Kenya. Grants and subsidies. Rules and credit "
    "terms change, so we confirm current requirements for your project. A small 1kW backup system starts from around KES 120,000.",
    "https://installer.example/category/solar-energy-companies-in-kenya")
CUSTOMER = source("Sunny Installers Solar Loans",
                  "Sunny Installers offers solar loans to homeowners in Kenya. Pay monthly instalments for your solar system.")
BUYERS = source("Sunny Installers Solar Financing",
                "Sunny Installers provides loans for homes and businesses to buy solar energy systems in Kenya.")
PASSING = source("Solar power is changing rural Kenya",
                 "Solar energy businesses are growing in Kenya. The government supports the sector through grants and funding programs.")
VENDOR_ADVICE = source("Why Solar Financing Matters for Kenyan Families",
                       "Solar energy saves money in Kenya. Grants and loans are available from many institutions.")
PROGRAMME = source("Alpha Solar Grant Programme",
                   "Alpha Solar Grant Programme provides grants of up to $50,000 to solar energy businesses in Kenya. "
                   "Applicants must be registered in Kenya.")
BANK = source("Business lending | Baobab Bank",
              "Baobab Bank provides loans to small businesses in Kenya, including solar energy companies buying equipment.")
AFRICA_FUND = source("Savanna Climate Fund", "Savanna Climate Fund awards grants to solar energy businesses across Africa.")
CENTRE = source("Rift Innovation Centre", "Rift Innovation Centre provides grants to early-stage solar energy startups in Kenya.")
PAYGO_FUNDER = source("Savanna Access Facility",
                      "Savanna Access Facility provides grants to companies selling pay-as-you-go solar energy to households in Kenya.")
OWN_SITE = source("Apply for funding", "Savanna Trust invites applications. Grants of up to $20,000 for solar energy startups in Kenya.",
                  "https://www.savannatrust.example/apply")
FUNDER_VOICE = source("Home | Kijani Finance", "We back founders building solar energy companies in Kenya. We offer grants from $10,000.")
VENDOR_PAGE = source("Sunny Installers Solar Loans", "We partner with banks to provide loans in Kenya. Own your solar energy system today.")
PAST = source("Nu Solar secures funding", "Nu Solar, a solar energy business in Kenya, received a grant of $5m from a foundation.")
PROGRAMME_LIST = source(
    "Top 10 Grants for Solar Startups in Kenya",
    "## 1. Acacia Energy Challenge\nAcacia Energy Challenge awards grants to solar energy startups in Kenya.\n"
    "## 2. Baobab Loan Facility\nBaobab Loan Facility offers loans to businesses in Kenya.\n"
    "## 3. Namib Solar Fund\nNamib Solar Fund provides grants to businesses in Namibia.")


def assess(item, request=REQUEST, geography="Kenya"):
    return scout._assess_evidence(item["title"], item["title"], item["content"], request, geography,
                                  scout._funding_intent(request), url=item["url"])


def run_api(message, responses, conversation=()):
    queries, records = [], []
    class Provider(api.MockQuickScoutProvider):
        def search(self, query, *, timeout, domains=None):
            queries.append(query)
            return super().search(query, timeout=timeout, domains=domains)
    response = api.QuickScoutService(Provider(list(responses)), log=records.append).execute(
        {"message": message, "conversation": list(conversation)})
    return response, queries, records


def abroad(value):
    """The same case outside Africa, where the second search is still a follow-up."""
    return json.loads(json.dumps(value).replace("Kenya", "Brazil"))


def titles(response):
    return {lead["title"] for group in response["results"].values() for lead in group}


# The checked funder list has its own tests; here only the live search is under test.
@patch("quick_scout_api._named_funder", lambda query: None)
@patch("quick_scout_api._funder_matches", lambda *args, **kwargs: [])
class AcceptanceTests(unittest.TestCase):
    def test_pages_that_are_not_funding_offers_are_rejected(self):
        for request in (REQUEST, STRICT, REQUEST + "; funding preference: loans are fine too"):
            for item, reason in ((COMPANY_LIST, "list_or_archive"), (ARCHIVE, "list_or_archive"), (PROGRAMME_LIST, "list_or_archive"),
                                 (CUSTOMER, "customer_finance"), (BUYERS, "customer_finance"), (VENDOR_PAGE, "customer_finance"),
                                 (PASSING, "no_programme_evidence"), (VENDOR_ADVICE, "no_programme_evidence")):
                with self.subTest(title=item["title"], request=request[-25:]):
                    self.assertEqual(assess(item, request), (None, reason))

    def test_customer_finance_in_plain_vendor_pages(self):
        for text in ("Bank loans for solar system purchase in Kenya.", "Get a loan to buy your solar system.",
                     "We offer loans to individuals for home improvements.", "Grants to households to install solar panels.",
                     "Flexible monthly payments and loans available."):
            with self.subTest(text=text):
                self.assertTrue(scout._is_customer_finance(text))
                self.assertEqual(scout._stated_funding_types([text]), set())

    def test_business_funding_is_not_mistaken_for_customer_finance(self):
        for text, kind in (("The fund provides grants to companies selling pay-as-you-go solar to households.", "grant"),
                           ("We offer loans to small businesses to buy equipment.", "loan"),
                           ("Grants of up to $20,000 are available to startups serving low-income customers.", "grant"),
                           ("The bank offers loans to SMEs for vehicle purchase.", "loan")):
            with self.subTest(text=text):
                self.assertFalse(scout._is_customer_finance(text))
                self.assertIn(kind, scout._stated_funding_types([text]))

    def test_real_offers_survive(self):
        for item, request, kind in ((PROGRAMME, REQUEST, "grant"), (PROGRAMME, STRICT, "grant"), (AFRICA_FUND, REQUEST, "grant"),
                                    (CENTRE, STRICT, "grant"), (PAYGO_FUNDER, STRICT, "grant"),
                                    (OWN_SITE, STRICT, "grant"), (FUNDER_VOICE, STRICT, "grant"),
                                    (BANK, "Find loans for a solar energy business in Kenya", "loan")):
            with self.subTest(title=item["title"]):
                found, reason = assess(item, request)
                self.assertIsNotNone(found, reason)
                self.assertIn(kind, found["types"])
        self.assertIn("the source covers Africa or several countries but does not name Kenya", assess(AFRICA_FUND)[0]["uncertainties"])

    def test_list_titles_are_recognised(self):
        for title in ("Top 10 Grants for Startups", "The 7 best funders in Africa", "Kenya's top solar companies", "Solar companies in Kenya",
                      "12 grants for women founders", "Funding opportunities for farmers", "Solar funding round-up"):
            with self.subTest(title=title):
                self.assertTrue(scout._is_list_page(title, "https://blog.example/post"))

    def test_past_transactions_stay_as_uncertain_research(self):
        awarded = source("Savanna Trust awards KES 60 million to solar firms",
                         "Savanna Trust awarded grants to 12 solar energy businesses in Kenya.")
        for item in (PAST, awarded):
            with self.subTest(title=item["title"]):
                found, _ = assess(item)
                self.assertIn("the source describes a past transaction, not a current offer", found["uncertainties"])
                response, _, _ = run_api(REQUEST, [[item], []])
                self.assertEqual(len(response["results"]["research_pointers"]), 1)
                self.assertEqual(response["results"]["candidates"], [])

    def test_list_detection_spares_programme_pages(self):
        for title in ("Alpha Solar Grant Programme 2027", "How to apply | Savanna Climate Fund", "Women in Energy Grants 2026",
                      "100 Founders Accelerator", "Top Up Grant Scheme", "Savanna Fund - Funding for startups",
                      "Savanna Trust awards KES 60 million to solar firms", "Savanna Fund backs solar companies in Kenya",
                      "Savanna Fund: supporting the best startups in Africa"):
            with self.subTest(title=title):
                self.assertFalse(scout._is_list_page(title, "https://fund.example/apply"))


class ListDiscoveryTests(unittest.TestCase):
    def test_list_names_a_programme_for_the_follow_up_without_being_a_lead(self):
        official = source("Acacia Energy Challenge", "Acacia Energy Challenge awards grants to solar energy startups in Kenya.")
        response, queries, _ = run_api(abroad(REQUEST), abroad([[PROGRAMME_LIST, COMPANY_LIST], [official]]))
        self.assertTrue(queries[1].startswith('"Acacia Energy Challenge"'), queries[1])
        self.assertEqual(titles(response), {"Acacia Energy Challenge"})

    def test_names_follow_the_requested_type_and_country(self):
        def names(request):
            return scout._named_programmes(PROGRAMME_LIST["content"], request, "Kenya", scout._funding_intent(request))
        self.assertIn("Acacia Energy Challenge", names(REQUEST))
        self.assertNotIn("Namib Solar Fund", names(REQUEST)[:1])
        self.assertEqual(names("Find loans for a solar business in Kenya")[0], "Baobab Loan Facility")

    def test_generic_headings_are_not_programme_names(self):
        text = "## Solar Financing Options in Kenya\n## Kenya Solar Grants\nBest Solar Fund\nThe Government Programme offers funding."
        self.assertEqual(scout._named_programmes(text, REQUEST, "Kenya", scout._funding_intent(REQUEST)), [])

    def test_follow_up_never_searches_for_a_page_title(self):
        _, queries, _ = run_api(abroad(REQUEST), abroad([[COMPANY_LIST, ARCHIVE], []]))
        self.assertNotIn('"', queries[1])
        self.assertIn("grants", queries[1])


class SearchWordingTests(unittest.TestCase):
    TURNS = [{"role": "user", "content": text} for text in ("I need funding", "Pre-revenue", "Kenya", "Grants only", "Solar energy business")]

    def test_live_conversation_becomes_a_short_funding_query(self):
        _, queries, _ = run_api("Loans are fine too", [[], []], self.TURNS)
        self.assertIn("grants or business loans for pre-revenue solar energy businesses in Kenya funding programme apply", queries)
        for label in ("additional business stage", "funding preference", "fine", "too"):
            self.assertNotIn(label, " ".join(queries))
        _, queries, _ = run_api("Solar energy business", [[], []], self.TURNS[:-1])
        self.assertIn("grants for pre-revenue solar energy businesses in Kenya funding programme apply", queries)

    def test_founder_details_survive(self):
        for request, words in (
            ("Grants for a women-led early-stage cassava processing business in Nigeria", ("women-led", "early-stage", "cassava", "processing", "Nigeria")),
            ("Equity for an AI health startup in Ghana", ("equity", "AI", "health", "Ghana")),
            ("Loans for working capital for a fashion business in Rwanda", ("loans", "working capital", "fashion", "Rwanda")),
        ):
            with self.subTest(request=request):
                query = scout._discovery_query(request, scout.requested_geography(request), scout._funding_intent(request))
                for word in words:
                    self.assertIn(word, query)
                self.assertLessEqual(len(query), 240)

    def test_unrecognised_sector_keeps_the_founders_wording(self):
        self.assertEqual(scout._discovery_query("I need funding for my business in Kenya", "Kenya", None), "I need funding for my business in Kenya")

    def test_labels_and_preferences_do_not_count_as_sector_fit(self):
        self.assertEqual(scout._activity_terms(
            "I need funding; additional business stage: Pre-revenue; business activity: Solar energy business; funding preference: Loans are fine too", "Kenya"),
            ["solar", "energy"])


class ExcerptTests(unittest.TestCase):
    def test_unsupported_excerpts_are_dropped(self):
        for text in ("Rules and credit terms change, so we confirm current requirements for your project.",
                     "A small 1kW backup system starts from around KES 120,000.", "A net-metering agreement is required for your system.",
                     "Prices start at $500 per kW."):
            with self.subTest(text=text):
                self.assertEqual(scout.evidence_notes(text), [])

    def test_supported_excerpts_are_kept(self):
        for text, label in (("Applicants must be registered in Kenya.", "Eligibility"), ("Open to startups with two years of trading.", "Eligibility"),
                            ("Eligibility: at least 40% match funding.", "Eligibility"), ("Grants of up to $50,000 are available.", "Reported amount"),
                            ("The deadline is 30 June 2027.", "Deadline")):
            with self.subTest(text=text):
                self.assertTrue(any(note.startswith(label) for note in scout.evidence_notes(text)))


# The checked funder list has its own tests; here only the live search is under test.
@patch("quick_scout_api._named_funder", lambda query: None)
@patch("quick_scout_api._funder_matches", lambda *args, **kwargs: [])
class ApiPresentationTests(unittest.TestCase):
    V1 = {"schema_version", "status", "result_kind", "message", "progress", "results", "next_steps", "context", "failure", "usage"}

    def test_message_summarises_and_leads_stay_structured(self):
        response, _, _ = run_api(REQUEST, [[PROGRAMME], []])
        self.assertEqual(set(response), self.V1)
        self.assertEqual(titles(response), {"Alpha Solar Grant Programme"})
        for repeated in ("Alpha Solar", "https://", "Why it may be relevant", "Funding type:", "**"):
            self.assertNotIn(repeated, response["message"])
        self.assertIn("need confirmation", response["message"])
        self.assertEqual(len(response["next_steps"]), 2)

    def test_empty_result_has_no_generic_next_steps(self):
        response, _, _ = run_api(REQUEST, [[COMPANY_LIST, ARCHIVE], []])
        self.assertEqual((response["result_kind"], response["next_steps"]), ("empty", []))
        self.assertIn("didn't find a useful source", response["message"])

    def test_short_message_still_supports_the_next_turn(self):
        first, _, _ = run_api(REQUEST, [[PROGRAMME], []])
        conversation = [{"role": "user", "content": REQUEST}, {"role": "assistant", "content": first["message"]}]
        second, queries, _ = run_api("loans are fine too", [[], []], conversation)
        self.assertEqual(second["context"]["requested_funding_types"], ["grant", "loan"])
        self.assertIn("solar", queries[0])

    def test_failed_follow_up_is_still_reported(self):
        response, _, _ = run_api(REQUEST, [[PROGRAMME], RuntimeError("down")])
        self.assertEqual((response["status"], response["failure"]["code"]), ("partial", "followup_unavailable"))
        self.assertIn("incomplete", response["message"])

    def test_clarification_uses_no_markdown_markers(self):
        response, _, _ = run_api("Kenya", [], [{"role": "user", "content": "I need funding"}])
        self.assertEqual(response["result_kind"], "clarification")
        self.assertNotRegex(response["message"], r"(?m)^\s*(?:[-*#>]\s)|\*\*|`")

    def test_log_holds_counts_and_reasons_but_no_request_or_source_text(self):
        request = "Grants only for a pre-revenue zebrafish hatchery business in Kenya"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            api.QuickScoutService(api.MockQuickScoutProvider([[COMPANY_LIST, ARCHIVE, PROGRAMME], []])).execute(
                {"message": request, "conversation": []})
            api.QuickScoutService(api.MockQuickScoutProvider([RuntimeError("secret detail")] * 2)).execute({"message": request, "conversation": []})
        lines = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([line["outcome"] for line in lines][1], "failed")
        self.assertIn("list_or_archive", output.getvalue())
        for private in ("zebrafish", "hatchery", "Kenya", "installer", "Alpha", "http", "grant", "secret"):
            self.assertNotIn(private, output.getvalue())


class AgentPathTests(unittest.TestCase):
    """The hosted agent shares these rules on both of its search paths."""

    def test_chat_reply_still_lists_every_lead_in_full(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, cards = search(REQUEST, [PROGRAMME, CUSTOMER], ai=ai)
                self.assertIn("**1. Alpha Solar Grant Programme**", reply)
                self.assertIn("**Eligibility (source excerpt):** Applicants must be registered in Kenya.", reply)
                self.assertNotIn("Sunny", reply)
                self.assertEqual(sum(map(len, cards.values())), 1)

    def test_ai_path_can_use_a_list_as_evidence_for_a_named_programme_only(self):
        proposals = [{"programme": "Acacia Energy Challenge", "instrument": "grant", "source_id": 0},
                     {"programme": PROGRAMME_LIST["title"], "instrument": "grant", "source_id": 0}]
        reply, cards = search(REQUEST, [PROGRAMME_LIST], ai=True, proposals=proposals)
        self.assertEqual([lead["title"] for group in cards.values() for lead in group], ["Acacia Energy Challenge"])
        self.assertNotIn("Baobab", reply)


class FinalRetestTests(unittest.TestCase):
    """The five faults seen in the last live test, with invented pages."""
    ASK = "I\u2019m looking for grants or business loans for a revenue-generating solar energy business in Kenya."
    LISTING = source(
        "Climate protection funding 2026: grants and loans for SMEs",
        "Investments like solar panels and battery storage cut costs, and there is climate funding from the federal states. "
        "Landesbank 293, climate offensive for businesses: loans, applications possible through the bank. "
        "Upland region programme: last deadline passed, no further applications possible.",
        "https://neobank.example/blog/climate-protection-funding/")
    ADOPTION = source(
        "Solar Financing in Kenya: Green Loans from Equity, KCB, Umoja, & Coastal Bank",
        "Rather than paying for a solar system upfront, businesses and homeowners can spread the investment over several years. "
        "Kenyan banks now offer financing solutions that support renewable energy projects. "
        "Coastal Bank offers green loans to SMEs adopting solar.", "https://installer.example/solar-financing-kenya/")
    TERMS = ("Companies seeking finance are eligible for milestone-based grants for solar systems. Company Size (Turnover, USD) : \u2264 200,000. "
             "Business \u2013 Stage of Development : Early stage. Funding Range (USD): 100,000 \u2013 250,000.")
    LISTED = source("LUMEN 2.0 Kenya Programme Results-Based Finance - Grant Republisher", "**Deadline:** 11 May 2025\n" + TERMS,
                    "https://republisher.example/grant/lumen-2-0-kenya-programme")
    OFFICIAL = source("LUMEN Kenya", "LUMEN Kenya. The programme provides grants to companies offering solar energy solutions in Kenya.",
                      "https://www.funder.example/programmes/lumen-kenya")

    def test_general_listing_without_the_country_is_rejected(self):
        self.assertEqual(assess(self.LISTING, self.ASK), (None, "general_listing_without_country"))
        for extra in (" It covers Kenya.", " It is open to SMEs across Africa."):
            with self.subTest(extra=extra):
                found, _ = assess(dict(self.LISTING, content=self.LISTING["content"] + extra), self.ASK)
                self.assertIn("this is a general listing, not one specific opportunity", found["uncertainties"])

    def test_specific_programme_without_the_country_is_still_only_uncertain(self):
        item = source("Savanna Climate Fund", "Savanna Climate Fund awards grants to solar energy businesses.")
        self.assertIn("the source does not say it covers Kenya", assess(item, self.ASK)[0]["uncertainties"])

    def test_article_about_buying_solar_is_rejected(self):
        self.assertEqual(assess(self.ADOPTION, self.ASK), (None, "customer_finance"))

    def test_adoption_finance_depends_on_what_the_founder_sells(self):
        text = "Coastal Bank offers green loans to SMEs adopting solar."
        self.assertTrue(scout._is_adoption_finance(text, self.ASK, "Kenya"))
        self.assertFalse(scout._is_adoption_finance(text, "Loans for a bakery in Kenya", "Kenya"))
        self.assertFalse(scout._is_adoption_finance("The fund provides grants to companies installing solar systems.", self.ASK, "Kenya"))

    def test_topic_title_does_not_hide_a_named_lenders_own_offer(self):
        item = source("Solar Finance in Kenya | Baobab Bank", "Baobab Bank offers loans to solar energy companies in Kenya.")
        self.assertIn("loan", assess(item, self.ASK)[0]["types"])

    def test_equity_the_bank_is_not_equity_funding(self):
        for text, types in (("Equity Bank offers loans to small businesses.", {"loan"}), ("Green loans available from Equity, KCB and others.", {"loan"}),
                            ("The fund provides equity to startups.", {"equity"}), ("Equity funding is available to startups.", {"equity"})):
            with self.subTest(text=text):
                self.assertEqual(scout._stated_funding_types([text]), types)
        self.assertFalse(scout._excluded_result("Equity Bank", "https://bank.example/", "Funding for firms.", ("equity",)))
        self.assertTrue(scout._excluded_result("Delta Equity Partners", "https://vc.example/", "Funding for firms.", ("equity",)))

    def test_turnover_is_not_a_funding_amount(self):
        def amount(text):
            return next((note for note in scout.evidence_notes(text) if note.startswith("Reported amount")), "")
        for text in ("Company Size (Turnover, USD) : \u2264 200,000.", "Applicants need annual revenue of at least $50,000.",
                     "Eligible firms have $1 million in annual turnover.", "Grants are for companies with turnover below USD 200,000."):
            with self.subTest(text=text):
                self.assertEqual(amount(text), "")
        self.assertEqual(amount(self.TERMS), "Reported amount \u2014 Funding Range (USD): 100,000 \u2013 250,000.")
        for text in ("Companies with turnover up to USD 200,000 may receive between USD 100,000 and 250,000.",
                     "Grants of up to $50,000 are available.", "The fund has awarded $5 million."):
            with self.subTest(text=text):
                self.assertTrue(amount(text))

    def test_marked_up_deadlines_are_read(self):
        for text in ("**Deadline:** 11 May 2025", "Deadline : 11 May 2025", "__Deadline__: May 11, 2025", "Deadline Date: 11 May 2025"):
            with self.subTest(text=text):
                self.assertEqual(scout.availability_status("Lumen Fund", text), "closed")
        self.assertEqual(scout.availability_status("Lumen Fund", "**Deadline:** 11 May 2099"), "unknown")

    def test_follow_up_goes_to_the_best_supported_programme(self):
        response, queries, _ = run_api(abroad(self.ASK), abroad([[self.LISTING, self.ADOPTION, PAST, self.LISTED], [self.OFFICIAL]]))
        self.assertTrue(queries[1].startswith('"LUMEN 2.0 Brazil Programme'), queries[1])
        shown = " ".join(titles(response))
        self.assertIn("LUMEN Brazil", shown)
        self.assertNotIn("Climate protection", shown)
        self.assertNotIn("Solar Financing", shown)
        self.assertEqual([lead["title"][:9] for lead in response["results"]["monitoring_leads"]], ["LUMEN 2.0"])

    def test_general_listing_or_past_deal_is_never_the_follow_up(self):
        listing = dict(self.LISTING, content=self.LISTING["content"] + " It covers Kenya.")
        _, queries, _ = run_api(abroad(self.ASK), abroad([[listing, PAST], []]))
        self.assertNotIn('"', queries[1])
        self.assertIn("grants or business loans", queries[1])


if __name__ == "__main__":
    unittest.main()
