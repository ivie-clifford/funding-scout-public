"""Funding intent, evidence association, outcomes and presentation.

All programmes are invented; nothing here names a real provider.
"""
import json
import unittest
from unittest.mock import Mock, patch
import os

import test_pending_context as harness

scout = harness.scout
REQUEST = "I'm looking for grants for a revenue-generating solar energy business in Kenya."


def source(title, content, url=None):
    slug = "-".join(title.casefold().split())[:40]
    return {"title": title, "content": content, "url": url or f"https://{slug[:12].strip('-')}.example/{slug}"}


ALPHA = source("Alpha Solar Grant Programme", "Alpha Solar Grant Programme provides grants of up to $50,000 to solar energy businesses in Kenya.")
BETA = source("Beta Solar Loans", "Beta Solar Loans offers loans to solar energy businesses in Kenya.")
GAMMA = source("Gamma Finance Advisory", "Gamma Finance Advisory provides free advisory services that help solar energy companies in Kenya apply for grants.")
DELTA = source("Delta Equity Partners", "Delta Equity Partners provides equity to solar energy businesses in Kenya.")
PRIZE = source("Epsilon Solar Challenge", "The Epsilon Solar Challenge awards prizes to solar energy businesses in Kenya.")
PRIZE_GRANT = source("Zeta Solar Accelerator", "Zeta Solar Accelerator provides grants of $20,000 to solar energy startups in Kenya.")
VAGUE = source("Eta Solar Facility", "Eta Solar Facility offers financing for solar energy businesses in Kenya.")
TELECOM = source("Namibia operator expands rural network",
                 "The operator will build 200 towers in northern Namibia. Related: Theta Solar Facility grant programme. "
                 "Solar power may be used. Theta Solar Facility attended the launch.")
ALL = [ALPHA, BETA, GAMMA, DELTA, PRIZE, PRIZE_GRANT, VAGUE, TELECOM]
NAMES = {"Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta"}


def shown(reply):
    return {name for name in NAMES if f"{name} " in reply}


def search(request, results, *, ai, proposals=None, seen=None):
    """Run the real pipeline for one request with mocked providers."""
    intent = scout._funding_intent(request)
    def complete(task, payload):
        if seen is not None:
            seen[task] = payload
        if task == "plan":
            return {"queries": ["solar funding"], "candidates": [
                {"name": "Theta Solar Facility", "query": "solar Kenya", "rationale": "x"}]}
        wanted = proposals or [
            {"programme": " ".join(item["title"].split()), "instrument": "grant", "source_id": item["id"], "quote": item["content"]}
            for item in payload["sources"]]
        return {"leads": wanted}
    response = Mock(status_code=200)
    response.json.return_value = {"results": results}
    cards = {}
    with patch.dict(os.environ, {"TAVILY_API_KEY": "offline", "FUNDING_SCOUT_AI_DISCOVERY": "1" if ai else "0"}), \
         patch.object(scout, "_FUNDERS", ()), \
         patch.object(scout, "_ai_completion", return_value=complete), \
         patch.object(scout.requests, "post", return_value=response) as post:
        reply = scout._search_sync(scout.search_query(request), [], cards, scout._effective_exclusions(request), "Kenya", intent)
    if cards.pop("ranked", None):
        reply += "\n\n" + scout.format_triage(cards, query=request, exclusions=scout._effective_exclusions(request), intent=intent, work="Evidence")
    if seen is not None:
        seen["queries"] = [call.kwargs["json"]["query"] for call in post.call_args_list]
    return reply, cards


class FundingIntentTests(unittest.TestCase):
    def check(self, request, types, strict=False, exclusions=None):
        intent = scout._funding_intent(request)
        self.assertEqual((intent["types"], intent["strict"]), (set(types), strict), request)
        if exclusions is not None:
            self.assertEqual(intent["exclusions"] & {"grant", "loan", "equity"}, set(exclusions), request)

    def test_natural_wording_is_a_preference_and_only_is_strict(self):
        for text in (REQUEST, "Find grants for my solar business in Kenya", "We need a grant for a school",
                     "What grant funding is available for farmers in Ghana?"):
            self.check(text, {"grant"}, exclusions=())
        self.check("Grants only for a solar business in Kenya", {"grant"}, True, {"loan", "equity"})
        self.check("grants or loans only for a farm", {"grant", "loan"}, True, {"equity"})
        self.check("We are raising equity for a fintech startup", {"equity"})
        self.check("Find grants. Exclude loans, equity and accelerator-only programmes.", {"grant"}, exclusions={"loan", "equity"})
        self.check("I need equity-free funding", set(), exclusions={"equity"})
        self.check("I need funding for a solar business", set())
        self.check("Grant funding, not loans, for a solar business", {"grant"})

    def test_business_description_and_history_are_not_requests(self):
        for text in ("We make loans to farmers and need grants", "Our lending platform needs grants",
                     "We raised equity last year and now need grants", "We have investors already and need grants"):
            self.check(text, {"grant"})

    def test_later_answers_update_the_same_record(self):
        base = REQUEST + "; funding preference: "
        self.check(base + "equity is fine too", {"grant", "equity"})
        self.check(base + "loans instead", {"loan"})
        self.check(base + "grants only", {"grant"}, True, {"loan", "equity"})
        self.check(base + "any funding type", set(), exclusions=())
        self.check(base + "up to $50k", {"grant"})
        self.check("grants only; funding preference: equity is fine too", {"grant", "equity"}, True, {"loan"})
        self.check("I need funding; funding preference: loans", {"loan"})


class RelevanceTests(unittest.TestCase):
    def test_grant_request_shows_grants_and_separates_uncertain_leads_on_both_paths(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, _ = search(REQUEST, ALL, ai=ai)
                self.assertEqual(shown(reply), {"Alpha", "Zeta", "Eta"})
                certain, uncertain = reply.split("\n\nEvidence\n")[-1].split("**Possible leads — key details uncertain**")
                self.assertEqual((shown(certain), shown(uncertain)), ({"Alpha", "Zeta"}, {"Eta"}))
                self.assertIn("**Funding type:** Not confirmed", uncertain)
                self.assertIn("does not confirm the funding type", uncertain)
                self.assertIn("**Funding type:** Grant (stated in the source)", certain)
                self.assertIn("To widen this search, reply", reply)

    def test_strict_request_shows_only_confirmed_grants_and_offers_no_widening(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, _ = search("Grants only for a solar energy business operating in Kenya", ALL, ai=ai)
                self.assertEqual(shown(reply), {"Alpha", "Zeta"})
                self.assertNotIn("To widen this search", reply)
                self.assertIn("grants only, as you asked", reply)

    def test_widening_only_with_agreement(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, _ = search(REQUEST + "; funding preference: loans are fine too", ALL, ai=ai)
                self.assertIn("Beta", shown(reply))
                self.assertNotIn("Delta", shown(reply))
                self.assertIn("**Funding type:** Loan or debt", reply)

    def test_no_matching_lead_is_reported_not_broadened(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, cards = search(REQUEST, [BETA, GAMMA, DELTA, PRIZE, TELECOM], ai=ai)
                self.assertEqual(shown(reply), set())
                self.assertIn("I didn't find a useful source", reply)
                self.assertIn("looked only for grants", reply)
                self.assertFalse(any(cards.values()))

    def test_ai_receives_intent_and_targeted_query_names_the_type(self):
        seen = {}
        search(REQUEST, ALL, ai=True, seen=seen)
        for task in ("plan", "assess"):
            self.assertEqual(seen[task]["funding_intent"], {"requested_types": ["grant"], "strict": False})
        self.assertTrue(any('"Theta Solar Facility"' in query and "grant" in query for query in seen["queries"]))

    def test_model_cannot_mislabel_or_misattribute(self):
        proposals = [
            {"programme": "Beta Solar Loans", "instrument": "grant", "source_id": 1, "quote": BETA["content"]},
            {"programme": "Theta Solar Facility", "instrument": "grant", "source_id": 2},
            {"programme": "Alpha Solar Grant Programme", "instrument": "grant", "source_id": 0,
             "eligibility_quote": "Open to every company worldwide", "fit_quote": "a perfect match"},
        ]
        reply, _ = search(REQUEST, [ALPHA, BETA, TELECOM], ai=True, proposals=proposals)
        self.assertEqual(shown(reply), {"Alpha"})
        for invented in ("worldwide", "perfect match"):
            self.assertNotIn(invented, reply)

    def test_quotes_come_only_from_text_about_the_programme(self):
        article = source("Solar funding round-up", "Iota Fund provides grants to solar energy businesses in Kenya. "
                         "Kappa Trust requires applicants to be registered charities. Kappa Trust closes on 30 June 2027.")
        lead = {"programme": "Iota Fund", "instrument": "grant", "source_id": 0,
                "eligibility_quote": "Kappa Trust requires applicants to be registered charities.",
                "deadline_quote": "Kappa Trust closes on 30 June 2027."}
        reply, _ = search(REQUEST, [article], ai=True, proposals=[lead])
        self.assertIn("Iota Fund", reply)
        self.assertNotIn("Kappa", reply)

    def test_geography(self):
        cases = (
            ("Solar Grants for Namibia", "Grants for solar energy businesses in Namibia.", "reject"),
            ("Lambda Fund", "Lambda Fund provides grants to solar energy projects in Namibia.", "reject"),
            ("Lambda Fund", "Lambda Fund provides grants to solar energy businesses across Africa.", "uncertain"),
            ("Lambda Fund", "Germany-based Lambda Fund provides grants to solar energy businesses.", "uncertain"),
            ("Lambda Fund", "Lambda Fund provides grants to solar energy businesses in Namibia and Kenya.", "relevant"),
        )
        intent = scout._funding_intent(REQUEST)
        for title, content, expected in cases:
            with self.subTest(content=content):
                name = title if title == "Lambda Fund" else "Solar Grants"
                found, _ = scout._assess_evidence(name, title, content, REQUEST, "Kenya", intent)
                outcome = "reject" if found is None else "uncertain" if found["uncertainties"] else "relevant"
                self.assertEqual(outcome, expected)

    def test_unverified_availability_is_not_irrelevance(self):
        reply, _ = search(REQUEST, [ALPHA], ai=True)
        self.assertIn("Alpha Solar Grant Programme", reply)
        self.assertNotIn("**Uncertain:**", reply)
        self.assertIn("current availability", reply.casefold())

    def test_mixed_or_umbrella_listing_is_not_a_strict_grant(self):
        mixed = source("Mu Solar Window", "Mu Solar Window supports solar energy businesses in Kenya through grants, prizes and loans.")
        umbrella = source("Agency Nu Various Programs", "Agency Nu Various Programs offers grants for solar energy businesses in Kenya.")
        specific = source("Xi Solar Challenge", "Xi Solar Challenge awards prizes each year. It provides grants of $30,000 to solar energy businesses in Kenya.")
        for ai in (False, True):
            with self.subTest(ai=ai):
                strict, _ = search("Grants only for a solar energy business operating in Kenya", [mixed, umbrella, specific], ai=ai)
                self.assertNotIn("Mu Solar", strict)
                self.assertNotIn("Agency Nu", strict)
                self.assertIn("**Funding type:** Grant (stated in the source, which also mentions: prize or competition)", strict)
                soft, cards = search(REQUEST, [mixed, umbrella, specific], ai=ai)
                certain, uncertain = soft.split("\n\nEvidence\n")[-1].split("**Possible leads — key details uncertain**")
                self.assertIn("Xi Solar", certain)
                for name, reason in (("Mu Solar", "several funding types"), ("Agency Nu", "general listing")):
                    self.assertNotIn(name, certain)
                    self.assertIn(name, uncertain)
                    self.assertIn(reason, uncertain)
                headings = [item["value"] for item in scout.results_card(cards)["root"]["children"] if item.get("type") == "heading"]
                self.assertEqual(headings[-1], "Possible leads — key details uncertain")

    def test_past_transaction_is_marked_uncertain_on_both_paths(self):
        news = source("Nu Solar secures funding", "Nu Solar, a solar energy business in Kenya, received a grant of $5m from a foundation.")
        for ai in (False, True):
            with self.subTest(ai=ai):
                reply, _ = search(REQUEST, [news], ai=ai)
                self.assertIn("past transaction, not a current offer", reply)

    def test_stated_types_ignore_denials_and_application_help(self):
        for text, types in (
            ("We do not provide grants.", set()), ("Grants are not offered.", set()), ("We help startups apply for grants.", set()),
            ("The fund offers loans rather than grants.", {"loan"}), ("Log in to grant access.", set()),
            ("The service connects companies with investors.", {"advisory"}),
            ("The challenge provides grants to winners.", {"grant", "competition"}),
        ):
            with self.subTest(text=text):
                self.assertEqual(scout._stated_funding_types([text]), types)


class PresentationCleanupTests(unittest.TestCase):
    RAW = ("# Alpha Solar Grant Programme\n## Overview\nSave\nSee What AI Writes For You\nMenu | Home\n"
           "Alpha Solar Grant Programme provides grants of up to $50,000 to solar energy businesses in Kenya.\n"
           "## Eligibility\nApplicants must be registered in Kenya.\nSubscribe\n**Deadline:** 30 June 2027\n[Read more](https://x.example)")

    def test_message_and_card_show_the_same_clean_evidence(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                item = dict(ALPHA, content=self.RAW)
                reply, assessment = search(REQUEST, [item], ai=ai)
                urls = []
                card = scout.results_card(assessment, card_id="x", source_urls=urls)
                text = json.dumps(card, ensure_ascii=False)
                self.assertEqual(urls, [ALPHA["url"]])
                reply = scout.re.sub(r"(?m)^#{2,3} ", "", reply)  # Our own headings.
                for output in (reply, text):
                    for junk in ("# ", "See What AI", "Save", "Menu", "Subscribe", "Read more"):
                        self.assertNotIn(junk, output)
                    for fact in ("Alpha Solar Grant Programme", "$50,000", "registered in Kenya", "30 June 2027", "Grant (stated in the source)"):
                        self.assertIn(fact, output)

    def test_card_shows_uncertainty(self):
        _, assessment = search(REQUEST, [VAGUE], ai=True)
        text = json.dumps(scout.results_card(assessment), ensure_ascii=False)
        self.assertIn("Possible leads — key details uncertain", text)
        self.assertIn("Not confirmed", text)

    def test_names_and_evidence_that_look_like_page_furniture_survive(self):
        for text in ("Save the Children awards grants.", "Join the programme: grants up to $5,000.", "Applications open in 3 days."):
            self.assertEqual(scout._clean_text(text), text)


class CardLogTests(unittest.TestCase):
    def test_success_is_not_logged_as_a_problem(self):
        logger = Mock()
        with patch.dict(scout._CARD_CONTEXT, {}, clear=True):
            scout.remember_card("card", "sender", "request", ["https://a.example"], logger)
            found = Mock(cancelled=False, card_id="card", selection={"action": "view_source", "source_index": 0})
            scout.resolve_card_selection("sender", found, logger)
            logger.warning.assert_not_called()
            scout.resolve_card_selection("someone-else", found, logger)
            logger.warning.assert_called_once()


class PreferenceConversationTests(harness.PendingContextTests):
    """Reuse the multi-turn harness without re-running its tests."""

    def test_duplicate_and_typo_preferences_do_not_accumulate(self):
        for first, second, expected in (
            ("Grants only", "Grants onl", "Grants only"), ("Grants only", "grants only", "Grants only"),
            ("Grants only", "only grants", "Grants only"), ("Grants onl", "Grants only", "Grants only"),
        ):
            with self.subTest(first=first, second=second):
                self.storage = harness.Storage()
                self.turn("I need funding"); self.turn(first)
                reply = self.turn(second)
                self.assertEqual(self.records()[0]["text"].count("funding preference:"), 1)
                self.assertIn(f"- **Funding preference:** {expected}\n", reply)
                self.assertTrue(scout._funding_intent(self.records()[0]["text"])["strict"])
        self.turn("up to $50k"); self.turn("up to $60k")
        self.assertIn("$50k", self.records()[0]["text"]); self.assertIn("$60k", self.records()[0]["text"])

    def test_live_prompt_is_not_asked_for_its_funding_type(self):
        reply = self.turn(REQUEST)
        self.assertNotIn("funding route", reply)
        self.assertIn("what would you use it for", reply)
        self.turn("any funding type")
        self.assertEqual(scout._funding_intent(REQUEST)["types"], {"grant"})
        self.assertEqual(self.search.call_args.args[5]["types"], set())

    def test_mentioning_an_unrequested_type_asks_before_widening(self):
        self.turn(REQUEST)
        reply = self.turn("what about equity")
        self.assertIn("currently covers only grants", reply)
        self.assertIsNone(self.query)


    def test_finished_search_can_still_be_changed_by_reply(self):
        self.turn("Grants only for a growth-stage solar business operating in Kenya, up to $50k")
        reply = self.turn("loans are fine too")
        self.assertEqual(self.search.call_args.args[5]["types"], {"grant", "loan"})
        self.assertNotIn("send a new request with a different funding type", reply)


for _name in dir(harness.PendingContextTests):
    if _name.startswith("test_"):
        setattr(PreferenceConversationTests, _name, None)
del _name

if __name__ == "__main__":
    unittest.main()
