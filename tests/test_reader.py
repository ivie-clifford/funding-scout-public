"""Reading messages with ASI:One. The model is mocked everywhere in this file.

These tests prove what the code does with a reading: which facts it keeps, what
it refuses, and how it falls back. They do not prove that the model understands
people. ``evaluation/reader_live_check.py`` measures that with a real key.
"""
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))
import test_pending_context as harness
import test_page_evidence as pages
import page_cases as cases

scout = harness.scout


def reading(**facts):
    """A complete reading. Give facts as value, or (value, quote)."""
    base = {name: {"value": "", "quote": ""} for name in ("stage", "founders", "open_to_all", "programme_must_pay", "amount_usd", "within_days")}
    base.update(starts_over=False, wanted=[], only=[], ruled_out=[], allowed_again=[], needs=[])
    base["purpose"] = {"value": "business_funding", "quote": ""}
    base["place"] = {"value": "", "quote": "", "is_region": False, "countries": [], "sure": True}
    base["activity"] = {"value": "", "quote": "", "sector": ""}
    for name, value in facts.items():
        if isinstance(value, dict):
            base[name] = {**(base[name] if isinstance(base[name], dict) else {}), **value}
        elif isinstance(value, tuple):
            base[name] = {**base[name], "value": value[0], "quote": value[1]}
        else:
            base[name] = value
    return base


def kind(*pairs):
    return [{"kind": name, "quote": quote} for name, quote in pairs]


def check(messages, earlier=None, **facts):
    return scout._check_reading(reading(**facts), messages, earlier)


class CheckTests(unittest.TestCase):
    def test_facts_are_kept_only_with_the_founders_own_words(self):
        facts, guess, _ = check(["im runing a bakery in kampla, makin sales"], place=("Uganda", "kampla"), activity=("bakery", "bakery"),
                                stage=("revenue", "makin sales"), amount_usd=(50000, "50k"), wanted=kind(("grant", "grants please")))
        self.assertEqual((facts["place"], facts["activity"], facts["stage"], guess), ("Uganda", "bakery", "revenue", ""))
        self.assertEqual((facts["amount"], facts["wanted"]), (0, []))  # Never said.

    def test_accents_and_scripts_do_not_matter_in_quotes(self):
        facts, _, _ = check(["Je vends du café à Côte d’Ivoire"], place=("Côte d'Ivoire", "cote d'ivoire"), activity=("coffee sales", "café"))
        self.assertEqual((facts["place"], facts["activity"]), ("Ivory Coast", "coffee sales"))
        facts, _, _ = check(["ንግዴ በኢትዮጵያ ነው"], place=("Ethiopia", "በኢትዮጵያ"))
        self.assertEqual(facts["place"], "Ethiopia")

    def test_only_real_places_are_accepted(self):
        for name in ("Wakanda", "Kenyam we are", "", "x" * 90):
            facts, _, _ = check(["we are in wakanda"], place=(name, "wakanda"))
            self.assertEqual(facts["place"], "")
        facts, _, _ = check(["across the Sahel"], place={"value": "the Sahel", "quote": "Sahel", "is_region": True, "countries": ["Mali", "Niger", "Narnia"]})
        self.assertEqual((facts["place"], facts["countries"]), ("the Sahel", ["Mali", "Niger"]))

    def test_an_unsure_place_is_asked_about_and_changes_nothing(self):
        earlier = {**scout._empty_facts(), "place": "Ghana", "activity": "farming"}
        facts, guess, _ = check(["farming in Ghana", "or is it Nigr"], earlier, place={"value": "Niger", "quote": "Nigr", "sure": False})
        self.assertEqual((facts["place"], guess), ("Ghana", "Niger"))

    def test_old_facts_change_only_when_the_newest_message_says_so(self):
        earlier = {**scout._empty_facts(), "place": "Kenya", "activity": "dairy", "stage": "revenue"}
        messages = ["dairy in Kenya, we have sales, and I once visited Ghana", "about 20 cows"]
        facts, _, _ = check(messages, earlier, place=("Ghana", "Ghana"), stage=("idea", "visited"))
        self.assertEqual((facts["place"], facts["stage"]), ("Kenya", "revenue"))
        facts, _, _ = check([messages[0], "sorry, Ghana actually"], earlier, place=("Ghana", "Ghana actually"))
        self.assertEqual((facts["place"], facts["activity"], facts["stage"]), ("Ghana", "dairy", "revenue"))

    def test_a_refusal_lasts_until_the_founder_lifts_it(self):
        earlier = {**scout._empty_facts(), "ruled_out": ["equity"], "wanted": ["grant"]}
        facts, _, _ = check(["no equity, grants", "we are in Togo"], earlier, wanted=kind(("equity", "equity"), ("grant", "grants")))
        self.assertEqual((facts["ruled_out"], facts["wanted"]), (["equity"], ["grant"]))
        facts, _, _ = check(["no equity, grants", "fine, I'd sell a slice of the company too"], earlier,
                            allowed_again=kind(("equity", "sell a slice of the company")), wanted=kind(("grant", "grants")))
        self.assertEqual((facts["ruled_out"], facts["wanted"]), ([], ["equity", "grant"]))
        # A model that "lifts" a refusal the founder has just repeated is overruled.
        facts, _, _ = check(["grants", "no equity"], None, allowed_again=kind(("equity", "equity")), wanted=kind(("grant", "grants")))
        self.assertEqual(facts["ruled_out"], ["equity"])

    def test_an_accelerator_request_survives_later_answers(self):
        first, _, _ = check(["just accelerators that put money in"], only=kind(("accelerator", "just accelerators")), programme_must_pay=(True, "put money in"))
        self.assertEqual((first["only"], first["must_pay"]), (["accelerator"], True))
        facts, _, _ = check(["just accelerators that put money in", "Rwanda, health, grants only"], first,
                            place=("Rwanda", "Rwanda"), activity=("health", "health"), only=kind(("grant", "grants only")))
        self.assertEqual(facts["only"], ["accelerator", "grant"])
        self.assertTrue(facts["must_pay"])
        self.assertEqual(scout._facts_intent(facts)["forms"], {"accelerator"})

    def test_open_to_everything_clears_limits(self):
        earlier = {**scout._empty_facts(), "ruled_out": ["equity"], "wanted": ["grant"], "only": ["grant"]}
        facts, _, _ = check(["grants only", "honestly whatever money works"], earlier, open_to_all=(True, "whatever money works"))
        self.assertEqual((facts["ruled_out"], facts["wanted"], facts["only"]), ([], [], []))

    def test_a_new_request_starts_clean_only_if_it_is_complete(self):
        earlier = {**scout._empty_facts(), "place": "Kenya", "activity": "dairy", "ruled_out": ["equity"]}
        facts, _, _ = check(["dairy in Kenya no equity", "new one: a clinic in Benin"], earlier, starts_over=True, place=("Benin", "Benin"), activity=("clinic", "clinic"))
        self.assertEqual((facts["place"], facts["activity"], facts["ruled_out"]), ("Benin", "clinic", []))
        facts, _, _ = check(["dairy in Kenya no equity", "Benin"], earlier, starts_over=True, place=("Benin", "Benin"))
        self.assertEqual((facts["place"], facts["activity"], facts["ruled_out"]), ("Benin", "dairy", ["equity"]))

    def test_personal_money_is_out_of_scope_but_a_business_never_is(self):
        self.assertEqual(check(["money for my nursing diploma"], purpose=("other_money", "nursing diploma"))[2], "other")
        self.assertEqual(check(["my training school needs scholarship money"], purpose=("other_money", "scholarship money"), activity=("training school", "training school"))[2], "")

    def test_saying_who_you_are_is_not_running_a_business(self):
        for text, work in (("I'm a lab assistant in Togo, need a bursary for my PhD", "lab assistant"), ("i am a teacher in Malawi and need rent money", "teacher")):
            money = "bursary for my PhD" if "bursary" in text else "rent money"
            self.assertEqual(check([text], purpose=("other_money", money), activity=(work, work))[2], "other", text)
        for text, work in (("I repair phones in Togo, need rent money", "repair phones"), ("I'm a tailor, my shop in Togo needs rent money", "tailor")):
            self.assertEqual(check([text], purpose=("other_money", "rent money"), activity=(work, work))[2], "", text)

    def test_study_money_is_declined_even_without_a_reading(self):
        for text, declined in (("Need a bursary for my PhD in Togo", True), ("Our company in Togo offers scholarships and needs a loan", False)):
            found = scout._understand(text, [text], None, read=lambda *args: None)
            self.assertEqual(bool(found and found[1] == scout._NOT_BUSINESS_REPLY), declined)

    def test_what_the_business_makes_is_not_what_the_money_buys(self):
        form = {"activity": "freezer making", "activity_words": "building freezers for shops", "needs": ["equipment"], "funding_words": "equity"}
        self.assertFalse(scout._unpack({**form, "need_words": "building freezers"}).get("needs"))
        self.assertEqual(scout._unpack({**form, "need_words": "a new press"})["needs"], [{"kind": "equipment", "quote": "a new press"}])

    def test_named_kinds_of_capital_survive_a_reading_that_drops_them(self):
        first = "Find working capital for my growing business in Nigeria"
        facts = check([first, "sell fish"], place=("Nigeria", "Nigeria"), activity=("fish sales", "sell fish"))[0]
        self.assertEqual(facts["needs"], ["working_capital"])
        self.assertEqual(scout._facts_line(facts), "Nigeria · fish sales · any kind of funding · for working capital")
        self.assertEqual(check(["I run a shop and want patient capital"])[0]["needs"], ["patient_capital"])
        self.assertEqual(check(["I run a shop. I don't need working capital"])[0]["needs"], [])
        self.assertEqual(check(["We offer working capital to shops"], activity=("lending", "offer working capital to shops"))[0]["needs"], [])

    def test_the_request_text_matches_the_facts(self):
        facts = {**scout._empty_facts(), "place": "Ivory Coast", "activity": "boda rentals", "sector": "mobility", "stage": "pre_revenue",
                 "wanted": ["grant", "loan"], "ruled_out": ["equity"], "founders": "women", "needs": ["working_capital"], "amount": 75000}
        text = scout._facts_request(facts)
        self.assertEqual(text, "Find grants or loans for a women-led pre-revenue boda rentals mobility business in Ivory Coast, for working capital, about $75,000; funding preference: no equity")
        intent = scout._funding_intent(text)
        self.assertEqual((intent["types"], intent["exclusions"]), ({"grant", "loan"}, {"equity"}))
        self.assertEqual(scout.requested_geography(text), "Ivory Coast")
        self.assertEqual(scout._founder_stages(text), {"pre"})

    def test_bad_readings_are_rejected_or_ignored(self):
        for bad in (None, [], "text", 3):
            self.assertEqual(scout._check_reading(bad, ["x"])[0], None)
        odd = {"place": "Kenya", "wanted": ["grant"], "stage": {"value": "unicorn", "quote": "x"}, "amount_usd": {"value": True, "quote": "x"}, "activity": None}
        self.assertEqual(scout._check_reading(odd, ["x"])[0], scout._empty_facts())


FORM = {"place": "Chad", "place_words": "chad", "place_sure": True, "activity": "tiles", "activity_words": "tiles", "sector": "construction",
        "stage": "", "stage_words": "", "wanted": ["loan"], "ruled_out": [], "funding_words": "need a loan", "purpose": "business"}


class LookupTests(unittest.TestCase):
    def test_messages_at_the_same_moment_see_the_whole_country_list(self):
        """December 19 live run: four at once, and some found Zambia or Zimbabwe missing."""
        from concurrent.futures import ThreadPoolExecutor
        for _ in range(10):
            scout._COUNTRY_LOOKUP.clear()
            with ThreadPoolExecutor(8) as pool:
                found = list(pool.map(scout._known_country, ["Zimbabwe", "Zambia", "Côte d’Ivoire", "Cote d Ivoire", "Nigeria", "Ghana"] * 4))
            self.assertEqual(set(found), {"Zimbabwe", "Zambia", "Ivory Coast", "Nigeria", "Ghana"})


class CallTests(unittest.TestCase):
    def call(self, *responses, timeout=5):
        notes = []
        with patch.dict(os.environ, {"ASI1_API_KEY": "secret-key"}), patch.object(scout.requests, "post", side_effect=responses) as post:
            return scout._ask_reader(["solar in Kenya"], "", notes, timeout), notes, post

    def reply(self, content, status=200, **usage):
        response = Mock(status_code=status)
        response.raise_for_status.side_effect = scout.requests.HTTPError("secret-key") if status >= 400 else None
        response.json.return_value = {"choices": [{"message": {"content": content}}], "usage": usage}
        return response

    def test_one_bounded_call_that_logs_cost_and_field_names_but_no_text(self):
        result, notes, post = self.call(self.reply(json.dumps(FORM), prompt_tokens=900, completion_tokens=200))
        self.assertEqual(result, scout._unpack(FORM))
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs["json"]
        self.assertEqual((body["model"], body["temperature"], body["response_format"]["type"]), ("asi1", 0, "json_schema"))
        self.assertLessEqual(post.call_args.kwargs["timeout"], 9)
        self.assertIn("answered=place,place_words,", notes[0])
        self.assertIn("tokens_in=900 tokens_out=200", notes[-1])
        for private in ("solar", "Chad", "tiles"):
            self.assertNotIn(private, "".join(notes))

    def test_failures_return_nothing_and_never_leak_the_key(self):
        refused = self.reply("", 401)
        refused.raise_for_status.side_effect = scout.requests.HTTPError("secret-key", response=SimpleNamespace(status_code=401))
        self.assertIn("outcome=HTTPError_401 ", self.call(refused)[1][-1])
        for response in (self.reply("", 500), self.reply("", 401), self.reply("not json"), self.reply("[]"), scout.requests.Timeout("secret-key"), self.reply(None)):
            result, notes, post = self.call(response)
            self.assertIsNone(result)
            self.assertEqual(post.call_count, 1)
            self.assertNotIn("secret-key", "".join(notes))

    def test_a_server_without_schemas_gets_one_plain_retry(self):
        result, notes, post = self.call(self.reply("", 400), self.reply(json.dumps(FORM)))
        self.assertEqual(result["place"]["value"], "Chad")
        self.assertNotIn("response_format", post.call_args.kwargs["json"])

    def test_no_call_without_a_key_or_when_switched_off(self):
        with patch.dict(os.environ, {"ASI1_API_KEY": ""}):
            self.assertFalse(scout._reader_on())
        with patch.dict(os.environ, {"ASI1_API_KEY": "k", "FUNDING_SCOUT_AI_READING": "0"}):
            self.assertFalse(scout._reader_on())

    def test_the_main_questions_must_always_be_answered(self):
        """December 19 live run: with every field optional, the model answered with the funding type alone."""
        self.assertLessEqual({"place", "activity", "stage", "wanted", "ruled_out"}, set(scout._READER_SCHEMA["required"]))
        self.assertLessEqual(set(scout._READER_CORE), set(scout._READER_FIELDS))

    def test_an_answer_cut_off_midway_keeps_its_finished_facts(self):
        """December 19 live run: 900 of 900 tokens used, and the whole answer was thrown away."""
        full = json.dumps(FORM)
        result, notes, _ = self.call(self.reply(full[:full.index('"wanted"') + 12]))
        self.assertIn("outcome=cut_short_used", notes[-1])
        facts, _, _ = scout._check_reading(result, ["tiles in chad, need a loan"])
        self.assertEqual((facts["place"], facts["activity"], facts["wanted"]), ("Chad", "tiles", []))
        for wrapped in (f"Here you go:\n```json\n{full}\n```", full + " Hope that helps"):
            self.assertEqual(self.call(self.reply(wrapped))[0], scout._unpack(FORM))

    def test_a_tidied_spelling_is_still_a_quote_but_another_country_is_not(self):
        facts, _, _ = scout._check_reading(scout._unpack({**FORM, "place": "Burkina Faso", "place_words": "Ouagadougou", "wanted": [], "activity": ""}), ["we are in ouagadugu"])
        self.assertEqual(facts["place"], "Burkina Faso")
        facts, _, _ = scout._check_reading(scout._unpack({**FORM, "place": "Niger", "place_words": "Niger", "activity": ""}), ["tiles in Nigeria"])
        self.assertEqual(facts["place"], "")
        facts, _, _ = scout._check_reading(scout._unpack({**FORM, "place": "Ghana", "place_words": "Accra"}), ["tiles, need a loan"])
        self.assertEqual((facts["place"], facts["wanted"]), ("", ["loan"]))

    def test_the_rules_fill_in_a_country_the_model_left_out(self):
        form = scout._unpack({**FORM, "place": "", "place_words": ""})
        _, reply, _, facts, _ = scout._understand("x", ["tiles business in Chad, need a loan"], None, read=lambda *_: form)
        self.assertEqual((facts["place"], reply), ("Chad", None))

    def test_odd_forms_are_harmless(self):
        for form in ({"place": 3, "wanted": "loan", "amount_usd": True, "region_countries": [None]}, {"wanted": [None, 3, "gold"]}, {}):
            self.assertEqual(scout._check_reading(scout._unpack(form) or {}, ["x"])[0], scout._empty_facts())


class ChatTests(harness.PendingContextTests):
    """Whole conversations through the hosted handler, with a scripted model."""

    def say(self, text, answer=None, **facts):
        result = facts.pop("result", None) or reading(**facts)
        self.reads = []

        def read(messages, asked="", notes=None, timeout=5):
            self.reads.append(messages)
            if isinstance(result, Exception):
                raise result
            return result if result != "down" else None
        real = harness.load

        def load():
            module = real()
            module._read_with_backup = read
            return module
        with patch.dict(os.environ, {"ASI1_API_KEY": "k"}), patch.object(harness, "load", load):
            return self.turn(text, **({"answer": answer} if answer else {}))

    def test_details_then_a_correction(self):
        first = self.say("wana start smth w recycld plastic", activity=("recycled plastic products", "recycld plastic", ), stage=("idea", "wana start"))
        self.assertIn("recycled plastic products", first)
        self.assertIn("1. Which country", first)
        self.assertNotIn("What your business does", first)
        self.assertIsNone(self.query)
        second = self.say("gahna", place=("Ghana", "gahna"))
        self.assertIn("**Looking for:** Ghana · recycled plastic products · idea stage", second)
        self.assertEqual(self.geography, "Ghana")
        self.say("no wait its actually togo", place=("Togo", "togo"))
        self.assertEqual(self.geography, "Togo")
        self.assertIn("recycled plastic", self.query)
        self.assertEqual(len(self.reads[0]), 3)

    def test_a_guess_is_confirmed_with_yes(self):
        reply = self.say("poultry farm in guinee or so", activity=("poultry farm", "poultry farm"), place={"value": "Guinea", "quote": "guinee", "sure": False})
        self.assertIn("did you mean **Guinea**", reply)
        self.say("yes")
        self.assertEqual(self.reads, [])  # No model call needed.
        self.assertEqual(self.geography, "Guinea")

    def test_a_refusal_then_a_change_of_mind(self):
        self.say("tailor shop Zambia, dont want to sell shares", place=("Zambia", "Zambia"), activity=("tailor shop", "tailor shop"), ruled_out=kind(("equity", "dont want to sell shares")))
        self.assertEqual(self.exclusions, ("equity",))
        self.say("ok selling a few shares is alright", allowed_again=kind(("equity", "selling a few shares is alright")))
        self.assertEqual(self.exclusions, ())

    def test_a_slow_or_broken_model_falls_back_to_the_rules(self):
        for failure in ("down", RuntimeError("x")):
            with self.subTest(failure=failure):
                self.setUp()
                self.say("Find grants for my solar business in Kenya, revenue-generating", result=failure)
                self.assertEqual(self.geography, "Kenya")

    def test_a_request_that_is_not_for_a_business(self):
        reply = self.say("who can pay for my phd", purpose=("other_money", "pay for my phd"))
        self.assertIn("I look for funding for businesses", reply)
        self.assertIsNone(self.query)
        self.assertEqual(self.storage.data, {})

    def test_greetings_drafts_and_cancel_do_not_use_the_model(self):
        for text in ("hi", "thanks"):
            self.say(text)
            self.assertEqual(self.reads, [])


# Run the inherited rule-only cases once, in their own file.
for _name in dir(harness.PendingContextTests):
    if _name.startswith("test_") and _name not in ChatTests.__dict__:
        setattr(ChatTests, _name, None)


class RankingTests(pages.PageCase):
    def rank(self, rows, leads, **intent):
        intent = {"types": set(), "strict": False, "exclusions": set(), **intent}
        return scout._rank(rows, {"candidates": [], "research_pointers": leads, "monitoring_leads": []}, "Find funding for a solar business in Kenya", "Kenya", intent)

    def lead(self, name, **extra):
        return {"title": name, "url": f"https://{name.split()[0].lower()}.example/apply", "relevance_summary": "The source says: Offers grants to solar companies in Kenya.",
                "evidence_notes": [], "funding_types": ["grant"], "requested_types": [], "uncertainties": [], "availability": "unknown", "source_authority": "unknown", **extra}

    def row(self, name):
        return next(row for row in scout._FUNDERS if row[0].startswith(name))

    def test_a_better_live_call_outranks_a_general_checked_funder(self):
        call = self.lead("Solar Kenya Fund", funder="Solar Kenya Fund", evidence_notes=["Deadline — Apply by March 30, 2099."])
        self.assertEqual([item["name"] for item in self.rank([self.row("Tony Elumelu")], [call])["top"]], ["Solar Kenya Fund", "Tony Elumelu Foundation"])
        weak = self.lead("Some Blog", uncertainties=["the source covers Africa or several countries but does not name Kenya", "the source does not confirm the funding type"], funding_types=[])
        self.assertEqual(self.rank([self.row("Tony Elumelu")], [weak])["top"][0]["name"], "Tony Elumelu Foundation")

    def test_the_nearer_deadline_breaks_a_tie(self):
        late, soon = (self.lead(name, evidence_notes=[f"Deadline — Apply by {day}, 2099."]) for name, day in (("Late Fund", "June 1"), ("Soon Fund", "May 1")))
        self.assertEqual([item["name"] for item in self.rank([], [late, soon])["more"]], ["Soon Fund", "Late Fund"])

    def test_other_sites_never_make_the_top_three(self):
        results = self.rank([], [self.lead("Mill Fund", funder="Mill Fund", url="https://millfund.example/a"), self.lead("Someone Else's Article")])
        self.assertEqual([[item["name"] for item in results[key]] for key in ("top", "more")], [["Mill Fund"], ["Someone Else's Article"]])

    def test_money_for_stock_or_machines_leads_with_lenders_and_not_investors(self):
        def kinds(need, sector, activity, types=()):
            intent = {"types": set(types), "strict": False, "exclusions": set(), "countries": [], "needs": {need} if need else set(), "sector": sector, "activity": activity}
            return [row[2] for row in scout._funder_matches(f"Find funding for a revenue-generating {activity} business in Ghana", "Ghana", intent)]
        for need, sector, activity in (("equipment", "food", "bakery"), ("working_capital", "services", "tailoring"), ("", "retail", "shop")):
            found = kinds(need, sector, activity)
            self.assertIn("loan", found[0])
            self.assertFalse([kind for kind in found if kind == "equity"], activity)
        self.assertIn("equity", " ".join(kinds("", "services", "repair", ["equity"])))

    def test_a_business_with_sales_sees_funders_for_its_stage_first(self):
        early, later = ((name, f"https://{name.lower()}.example", kind, "Kenya", at, "", "", "", "Offer.", "") for name, kind, at in (("Seedco", "equity", "pre early"), ("Growco", "grant", "early growth")))
        intent = {"types": set(), "strict": False, "exclusions": set()}
        none = {"candidates": [], "research_pointers": [], "monitoring_leads": []}
        for query, first in (("Find funding for a revenue-generating solar business in Kenya", "Growco"), ("Find funding for a solar business in Kenya", "Seedco")):
            self.assertEqual(scout._rank([early, later], none, query, "Kenya", intent)["top"][0]["name"], first)

    def test_whose_site_a_page_is_on(self):
        for title, url, own in (("Mill Fund \u2013 apply", "https://millfund.org/x", True), ("Matching Grants", "https://mill.go.ke/x", True),
                                ("Mill Fund grants", "https://grantfinder.com/x", False), ("Mill Fund opens its call", "https://dailynews.com/x", False),
                                ("Africa business funding", "https://africahub.com/x", False)):
            self.assertEqual(scout._own_site(title, url), own, url)

    def test_tenders_and_past_deals_are_not_funding(self):
        self.assertTrue(scout.is_procurement("Request for Proposals: Establishment of a Youth Fund", "https://x.example/a"))
        self.assertFalse(scout.is_procurement("Request for Proposals: Innovation Grants", "https://x.example/a"))
        self.assertTrue(scout._past_deal_page("https://bank.example/en/carte-des-projets/lender"))
        self.assertFalse(scout._past_deal_page("https://bank.example/en/projects/apply"))

    def test_long_text_stops_at_a_whole_sentence(self):
        short, long = "Grants are open.", "This sentence runs on " + "and on " * 30 + "until it ends."
        self.assertEqual(scout._whole(f"{short} {long}", 160), short)
        self.assertEqual(scout._whole(f"{short} {short} {long}", 160), f"{short} {short}")
        self.assertEqual(scout._whole(long, 160), "")
        self.assertEqual(scout._whole("Cut off mid\u2026", 160), "")
        self.assertEqual(scout._whole(short, 160), short)

    def test_sentences_lose_lead_ins_and_questions(self):
        self.assertEqual(scout._tidy("\u2026However, please note that the fund backs small firms. Who can apply?"), "The fund backs small firms.")

    def test_closed_calls_are_separate_and_never_listed_as_open_too(self):
        closed = self.lead("Grow Farms Programme (2026)", url="https://list.example/a", availability="closed", evidence_notes=["Status — Closed July 31, 2026, according to the page."])
        again = self.lead("Grow Farms decent work Programme", url="https://list.example/b")
        results = self.rank([], [closed, again])
        self.assertEqual((results["top"], len(results["closed"])), ([], 1))
        text = scout._short_answer(results, "", {})
        self.assertIn("## Closed opportunities — worth monitoring for future rounds", text)
        self.assertIn("(Closed July 31, 2026)", text)

    def test_other_sites_must_say_where_but_thin_funder_pages_stay(self):
        doubt = {"uncertainties": ["the source does not say it covers Kenya", "the source does not confirm the funding type"], "funding_types": []}
        results = self.rank([], [self.lead("What Is An Accelerator", **doubt), self.lead("Thin Capital", funder="Thin Capital", **doubt)])
        self.assertEqual([item["name"] for item in results["top"]], ["Thin Capital"])
        self.assertEqual(results["top"][0]["next"], "Contact them to confirm what they fund")

    def test_very_large_lenders_follow_for_everyday_trades_only(self):
        def names(**facts):
            facts = {**scout._empty_facts(), "place": "Nigeria", "stage": "revenue", "needs": ["working_capital"], **facts}
            query, intent = scout._facts_request(facts), scout._facts_intent(facts)
            ranked = scout._rank(scout._funder_matches(query, "Nigeria", intent), {}, query, "Nigeria", intent)
            return [item["name"] for item in ranked["top"]]
        big = {row[0] for row in scout._FUNDERS if row[7] == "big"}
        self.assertFalse(big & set(names(activity="fish selling", sector="food")[:2]))
        self.assertIn(names(activity="payments app", sector="finance")[0], big)

    def test_small_or_urgent_needs_lead_with_lenders(self):
        intent = {"types": set(), "strict": False, "exclusions": set(), "countries": [], "amount": 9000, "days": 21}
        rows = scout._funder_matches("Find funding for a revenue-generating cafe business in Kenya", "Kenya", intent)
        self.assertTrue(rows and all("loan" in row[2] for row in rows))
        self.assertIn("Be realistic about timing", scout._short_answer(scout._rank(rows, {}, "cafe", "Kenya", intent), "", intent))
        self.assertFalse(scout._pressed({"amount": 500000, "days": 0}))

    def test_a_region_uses_its_countries(self):
        intent = {"types": set(), "strict": False, "exclusions": set(), "countries": ["Senegal", "Mali", "Ivory Coast"]}
        rows = scout._funder_matches("Find funding for a revenue-generating logistics business", "the CFA zone", intent, limit=8)
        self.assertIn("DER/FJ", [row[0] for row in rows])
        self.assertNotIn("Uganda Development Bank (SME Kazi loan)", [row[0] for row in rows])
        self.assertEqual(scout._checked_item(self.row("DER/FJ"), "logistics", "the CFA zone", intent)["where"], "Works in Senegal")

    def test_entries_are_short_and_never_cut_mid_sentence(self):
        for message, opened, official in ((cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL), (cases.NIGERIA, cases.NIGERIA_OPEN, cases.NIGERIA_OFFICIAL)):
            reply, _, _, _ = self.run_chat(message, opened, official, matched=True)
            for entry in reply.split("\n### ")[1:]:
                entry = entry.split("\n## ")[0].split("\n\nI last reviewed")[0]
                self.assertLess(len(entry), 800)
                self.assertNotIn("…", entry)
                self.assertEqual(entry.count("https://"), 1)
            self.assertLess(len(reply), 3200)

    def test_the_card_carries_the_same_results_in_the_same_order(self):
        self.run_chat(cases.KENYA, cases.KENYA_OPEN, cases.KENYA_OFFICIAL, matched=True)
        urls, names = [], [item["name"] for key in ("top", "more") for item in self.ranked[key]]
        card = json.dumps(scout.results_card({"ranked": self.ranked}, card_id="x", source_urls=urls), ensure_ascii=False)
        self.assertEqual(urls, [item["url"] for key in ("top", "more") for item in self.ranked[key]])
        positions = [card.index(name) for name in names]
        self.assertEqual(positions, sorted(positions))


class WebsiteTests(unittest.TestCase):
    """The website reads, matches and ranks as the chat does, without storing anything."""

    LIVE = [{"title": "Solar Kenya Fund call for applications", "url": "https://solarkenyafund.example/apply",
             "content": "Solar Kenya Fund offers grants to solar companies in Kenya. Applications close March 30, 2099."}]

    def ask(self, message, turns=(), read=None, log=None):
        import quick_scout_api as api
        seen = []

        def reader(messages, asked="", notes=None):
            seen.append(messages)
            notes.append("Funding Scout reader outcome=ok elapsed=0.10s tokens_in=1 tokens_out=1")
            return read
        records = log if log is not None else []
        response = api.QuickScoutService(api.MockQuickScoutProvider([self.LIVE, []]), log=records.append, reader=reader if read != "off" else None).execute(
            {"message": message, "conversation": [{"role": role, "content": text} for role, text in turns]})
        return response, seen

    def test_the_same_facts_give_the_same_answer_as_chat(self):
        facts = dict(place=("Kenya", "kenia"), activity={"value": "solar installer", "quote": "fit solar", "sector": "energy"}, stage=("revenue", "we sell"))
        response, _ = self.ask("we fit solar in kenia n we sell alredy", read=reading(**facts))
        self.assertIn("Looking for: Kenya · solar installer · revenue generating", response["message"])
        facts = scout._check_reading(reading(**facts), ["we fit solar in kenia n we sell alredy"])[0]
        query, _ = scout._bounded_search_query(scout._facts_request(facts), (), "Kenya")
        rows = {row[0] for row in scout._funder_matches(query, "Kenya", scout._facts_intent(facts))}
        shown = {lead["title"] for group in response["results"].values() for lead in group}
        self.assertTrue(rows and rows <= shown)
        self.assertNotIn("**", response["message"])

    def test_corrections_and_refusals_across_resubmitted_turns(self):
        turns = [("user", "solar kits in Kenya, no equity"), ("assistant", "What stage is the business at: still an idea, not selling yet, or already making sales?"),
                 ("user", "oops its Uganda"), ("assistant", "ok")]
        response, seen = self.ask("we have customers", turns, reading(place=("Uganda", "Uganda"), activity=("solar kits", "solar kits"), stage=("revenue", "have customers")))
        self.assertEqual(seen, [["solar kits in Kenya, no equity", "oops its Uganda", "we have customers"]])
        self.assertIn("Looking for: Uganda · solar kits · revenue generating · any kind of funding · no equity", response["message"])
        self.assertFalse([lead for lead in response["results"]["candidates"] if lead["funding_types"] == ["equity"]])

    def test_out_of_scope_and_missing_details(self):
        response, _ = self.ask("fees for my masters", read=reading(purpose=("other_money", "my masters")))
        self.assertEqual((response["result_kind"], response["usage"]["search_calls"]), ("guidance", 0))
        response, _ = self.ask("need cash for a kiosk", read=reading(activity=("kiosk", "kiosk")))
        self.assertEqual(response["status"], "needs_clarification")
        self.assertIn("Which country", response["message"])

    def test_without_a_reading_the_rules_answer_and_nothing_private_is_logged(self):
        log = []
        for read in (None, "off"):
            response, _ = self.ask("Find grants for a revenue-generating solar business in Kenya", read=read, log=log)
            self.assertEqual(response["result_kind"], "funding_results")
        self.assertNotIn("solar", json.dumps(log))

    def test_public_use_has_its_own_daily_cap(self):
        import importlib.util
        path = os.path.join(os.path.dirname(__file__), "..", "api", "quick-scout.py")
        spec = importlib.util.spec_from_file_location("http_api", path)
        http = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(http)
        guard, notes = Mock(), []
        with patch.dict(os.environ, {"ASI1_API_KEY": ""}):
            self.assertIsNone(http._guarded_reader(guard))
        with patch.dict(os.environ, {"ASI1_API_KEY": "k", "QUICK_SCOUT_AI_READING": ""}):
            self.assertIsNone(http._guarded_reader(guard))
        with patch.dict(os.environ, {"ASI1_API_KEY": "k", "QUICK_SCOUT_AI_READING": "1"}), patch.object(http, "_read_with_backup", return_value={"a": 1}) as call:
            guard.allow_read.return_value = True
            self.assertEqual(http._guarded_reader(guard)(["x"], "", notes), {"a": 1})
            guard.allow_read.side_effect = [False, RuntimeError("down")]
            self.assertIsNone(http._guarded_reader(guard)(["x"], "", notes))
            self.assertIsNone(http._guarded_reader(guard)(["x"], "", notes))
            self.assertEqual(call.call_count, 1)
            self.assertIn("daily_cap", notes[-1])



class BackupReaderTests(unittest.TestCase):
    """A slow or failed reading falls back to the faster model before the rules."""

    def run_with(self, main, backup):
        import time
        asked = []

        def ask(messages, asked_before="", notes=None, timeout=0, model=None):
            delay, value = backup if model else main
            asked.append(model or "main")
            time.sleep(delay)
            return value
        with patch.object(scout, "_ask_reader", ask), patch.object(scout, "_BACKUP_AFTER", 0.05), patch.object(scout, "_READER_TIMEOUT", 0.4):
            return scout._read_with_backup(["x"]), asked

    def test_a_quick_answer_needs_no_backup(self):
        self.assertEqual(self.run_with((0, {"a": 1}), (0, {"b": 1})), ({"a": 1}, ["main"]))

    def test_a_failed_or_hung_reading_uses_the_backup(self):
        for main in ((0, None), (3, {"a": 1})):
            found, asked = self.run_with(main, (0, {"b": 1}))
            self.assertEqual((found, asked), ({"b": 1}, ["main", "asi1-mini"]))

    def test_a_slow_answer_that_arrives_wins(self):
        self.assertEqual(self.run_with((0.15, {"a": 1}), (0.2, {"b": 1}))[0], {"a": 1})

    def test_both_failing_returns_nothing(self):
        self.assertIsNone(self.run_with((0, None), (0, None))[0])

if __name__ == "__main__":
    unittest.main()
