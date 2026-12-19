"""Multi-turn continuity through Agent Storage, with hosted-style global resets."""
import asyncio
import importlib.util
from itertools import permutations
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py"
KEY = "fs_pending_requests_v1"
SOLAR = "I run a solar energy startup in Kenya. We're looking for grant funding to expand into rural areas."
OPEN = "I run a solar energy startup in Kenya. We're looking for funding to expand into rural areas."
STAGE = "The business is in the growth stage and is already generating revenue."
FOUND = "I found these leads to investigate.\n\n**Funding leads**\n\n**1. Example**"


def load():
    with patch.dict(os.environ, {"FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE": "1"}):
        spec = importlib.util.spec_from_file_location("pending_context_fixture", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


scout = load()


class Storage:
    """JSON round trip; survives while module globals do not."""
    def __init__(self):
        self.data = {}

    def get(self, key):
        return json.loads(self.data[key]) if key in self.data else None

    def set(self, key, value):
        self.data[key] = json.dumps(value)

    def remove(self, key):
        self.data.pop(key, None)


class AsyncStorage(Storage):
    async def get(self, key):
        return Storage.get(self, key)

    async def set(self, key, value):
        Storage.set(self, key, value)

    async def remove(self, key):
        Storage.remove(self, key)


class StorageLogger:
    """Agentverse contract: exactly one argument."""
    def __init__(self):
        self.lines = []

    def info(self, message):
        self.lines.append(message)

    warning = info


class Text:
    def __init__(self, text):
        self.text = text


def real_reply(query, *args):
    """The actual no-strong-result reply, including its real follow-up question."""
    return scout.format_triage(
        {"candidates": [], "monitoring_leads": [], "research_pointers": []}, query=query,
        intent=args[4] if len(args) > 4 else None)


class PendingContextTests(unittest.TestCase):
    def setUp(self):
        self.storage, self.logger, self.now = Storage(), StorageLogger(), 1_000_000
        self.sender, self.session = "agent1qrawsender", uuid4()

    def turn(self, text, *, answer=real_reply, mention="@funding-scout ", sender=None,
             session=None, msg_id=None):
        """One message handled by a freshly loaded module."""
        module = load()
        chat = SimpleNamespace(MetadataContent=type("Metadata", (), {}))
        cards = SimpleNamespace(extract_card_response=lambda *_: None)
        ctx = SimpleNamespace(send=AsyncMock(), logger=self.logger, storage=self.storage,
                              session=self.session if session is None else session)
        effect = answer if callable(answer) or isinstance(answer, Exception) else lambda *_: answer
        with patch.dict(sys.modules, {"uagents_core.contrib.protocols.chat": chat,
                                      "uagents_core.contrib.protocols.chat.cards": cards}), \
             patch.object(module, "TextContent", Text), \
             patch.object(module, "ChatAcknowledgement", Mock(return_value="ack")), \
             patch.object(module, "create_chat", side_effect=lambda text, *a, **kw: text), \
             patch.object(module, "track_shipmas_user"), \
             patch.object(module.time, "time", side_effect=lambda: self.now), \
             patch.object(module.requests, "post", side_effect=AssertionError("network")), \
             patch.object(module, "_search_sync", side_effect=effect) as self.search:
            asyncio.run(module.handle_chat(ctx, sender or self.sender, SimpleNamespace(
                msg_id=msg_id or uuid4(), content=[Text(mention + text)])))
        self.replies = [call.args[1] for call in ctx.send.call_args_list][1:]
        self.query = self.search.call_args.args[0] if self.search.called else None
        self.geography = self.search.call_args.args[4] if self.search.called else None
        self.exclusions = self.search.call_args.args[3] if self.search.called else None
        return self.replies[-1] if self.replies else None

    def records(self):
        return list((self.storage.get(KEY) or {}).values())

    # Continuity -----------------------------------------------------------
    def test_reported_kenya_solar_followup_continues(self):
        first = self.turn(SOLAR)
        self.assertIn("What stage is the business at", first)
        self.assertIn("temporarily saved", first)
        self.assertNotIn("does not store", first)
        self.turn(STAGE, answer=FOUND)
        for fact in ("Kenya", "solar", "grant", "growth stage", "generating revenue"):
            self.assertIn(fact, self.query)
        self.assertEqual(self.geography, "Kenya")
        self.assertEqual(self.storage.data, {})  # Finished: nothing retained.

    def test_context_survives_every_clarification_step(self):
        self.turn("I need funding; no equity.")
        self.assertIsNone(self.query)
        self.turn("pre-revenue")
        self.assertIsNone(self.query)
        self.assertEqual(len(self.records()), 1)
        self.turn("Kenya")
        self.assertIsNone(self.query)
        reply = self.turn("We run a solar installation business")
        self.assertIn("How much do you need, or", reply)  # Stage was not asked twice.
        self.assertEqual(len(self.records()), 1)
        self.turn("Grants only, up to $50k", answer=FOUND)
        for fact in ("Kenya", "pre-revenue", "solar installation", "Grants only", "$50k"):
            self.assertIn(fact, self.query)
        self.assertEqual(self.geography, "Kenya")
        self.assertIn("equity", self.exclusions)
        self.assertEqual(self.storage.data, {})

    def test_post_search_stage_then_preference(self):
        self.turn(OPEN)
        self.assertIn("How much do you need, or", self.turn("already generating revenue"))
        final = self.turn("we need grants up to $50k")
        for fact in ("solar", "Kenya", "generating revenue", "$50k"):
            self.assertIn(fact, self.query)
        self.assertIn("send a new request", final)  # No endless question.
        self.assertIn("To widen this search", final)
        self.turn("no")
        self.assertIsNone(self.query)
        self.assertEqual(self.storage.data, {})

    def test_ported_clarification_cases(self):
        self.turn("I have a fintech startup and am raising a pre series A $2.5M. I need investors who focus on Africa.")
        self.turn("Kenya", answer=FOUND)
        for fact in ("Kenya", "fintech", "pre series A", "$2.5M", "investors"):
            self.assertIn(fact, self.query)
        self.assertIn("include your business activity", self.turn("Kenya"))  # Consumed.
        self.turn("I need funding for a business in Ghana; no equity.")
        self.turn("Plastic recycling technology", answer=FOUND)
        self.assertEqual(self.geography, "Ghana")
        self.assertIn("Plastic recycling", self.query)
        self.assertIn("equity", self.exclusions)

    def test_new_request_replaces_pending_request(self):
        self.turn(SOLAR)
        new = "Find equity investors for a growth-stage healthtech company in Senegal."
        self.turn(new, answer=FOUND)
        self.assertNotIn("solar", self.query)
        self.assertEqual(self.geography, "Senegal")
        self.assertEqual(self.storage.data, {})

    def test_unrelated_messages_keep_context_without_searching(self):
        self.turn(SOLAR)
        for text in ("thanks", "hello", "try again", "What about Ghana?", "We moved to Ghana",
                     "Help me prepare a grant application"):
            with self.subTest(text=text):
                self.turn(text)
                self.assertIsNone(self.query)
                self.assertEqual(self.records()[0]["text"], SOLAR)
        self.turn("Registered in Kenya, pre-revenue", answer=FOUND)  # Same country: an answer.
        self.assertIn("solar", self.query)

    def test_failed_search_keeps_complete_context_for_retry(self):
        failures = (ValueError("provider"), "Funding Scout: AI research was incomplete. No opportunities were verified.")
        for failure in failures:
            for resend in ("try again", STAGE):
                with self.subTest(failure=failure, resend=resend):
                    self.turn(SOLAR)
                    self.assertIn("try again", self.turn(STAGE, answer=failure))
                    self.turn("thanks")
                    self.assertIsNone(self.query)
                    self.turn(resend, answer=FOUND)
                    for fact in ("solar", "growth stage"):
                        self.assertEqual(self.query.count(fact), 1)
                    self.assertEqual(self.storage.data, {})

    def test_first_failed_search_can_be_retried(self):
        self.assertIn("try again", self.turn(SOLAR, answer=ValueError("provider")))
        self.turn("try again", answer=FOUND)
        self.assertIn("solar", self.query)
        self.assertEqual(self.storage.data, {})

    # Short replies ----------------------------------------------------------
    def to_preference_question(self, request=OPEN):
        self.storage = Storage()
        self.turn(request)
        # A stated type is not asked for again; the amount still can be.
        expected = "what would you use it for" if scout._funding_intent(request)["types"] else "How much do you need, or"
        self.assertIn(expected, self.turn("growth stage"))

    def test_no_preference_continues_the_search(self):
        for text in ("no preference", "No strong preference.", "I don’t have a funding preference", "none", "no", "any funding type", "open to anything"):
            with self.subTest(text=text):
                self.to_preference_question()
                self.turn(text, answer=FOUND)
                for fact in ("solar", "Kenya", "growth stage"):
                    self.assertIn(fact, self.query)
                self.assertEqual(self.exclusions, ())

    def test_no_preference_before_details_are_complete_keeps_collecting(self):
        self.turn("I need funding")
        self.turn("no preference")
        self.assertIsNone(self.query)
        self.turn("Kenya")
        self.turn("solar installation", answer=FOUND)
        self.assertIn("Kenya", self.query)
        self.assertEqual(self.storage.data, {})

    def test_acknowledgement_and_retry_keep_context_without_searching(self):
        for text in ("thanks", "ok", "no thanks", "not sure", "try again"):
            with self.subTest(text=text):
                self.to_preference_question()
                before = self.records()
                self.assertIn("still open", self.turn(text))
                self.assertIsNone(self.query)
                self.assertEqual(self.records(), before)

    def test_cancel_deletes_at_every_step(self):
        for text in ("cancel", "never mind", "Please cancel my request"):
            for request in ("I need funding", SOLAR):
                with self.subTest(text=text, request=request):
                    self.turn(request)
                    self.assertIn("cancelled", self.turn(text))
                    self.assertIsNone(self.query)
                    self.assertEqual(self.storage.data, {})

    def test_short_replies_without_a_request_never_search(self):
        for text in ("thanks", "cancel", "try again", "no preference", "keep it"):
            with self.subTest(text=text):
                self.assertIn("don't have an open request", self.turn(text))
                self.assertIsNone(self.query)

    # Changed preferences ------------------------------------------------------
    def test_explicit_change_replaces_earlier_exclusion(self):
        grants = "I run a solar startup in Kenya. Grants only."
        cases = (
            (grants, "equity is fine too", {"loan"}, set(), {"equity"}),
            (grants, "we need equity too", {"loan"}, set(), {"equity"}),
            (grants, "we're open to loans", {"equity"}, set(), {"loan"}),
            (grants, "loans and equity are fine", set(), set(), {"loan", "equity"}),
            (grants, "loans only", {"grant", "equity"}, {"grant"}, {"loan"}),
            (grants, "any funding type", set(), set(), {"loan", "equity"}),
            ("I run a solar startup in Kenya seeking equity-free funding", "equity is ok now", set(), set(), {"equity"}),
            (grants, "non-dilutive only", {"loan", "equity"}, set(), set()),
            ("I run a solar startup in Kenya seeking funding, no loans", "non-dilutive only", {"loan", "equity"}, set(), {"grant"}),
            ("I run a solar startup in Kenya seeking funding, no loans", "no equity either", {"loan", "equity"}, set(), set()),
        )
        for request, change, kept, added, lifted in cases:
            with self.subTest(change=change):
                self.to_preference_question(request)
                self.turn(change, answer=FOUND)
                self.assertTrue(kept <= set(self.exclusions), self.exclusions)
                self.assertTrue(added <= set(self.exclusions), self.exclusions)
                self.assertFalse(lifted & set(self.exclusions), self.exclusions)
                for stale in (["Grants only", "equity-free"] if lifted and "only" not in change else []):
                    self.assertNotIn(stale, self.query)

    def test_change_applies_at_every_question_and_latest_wins(self):
        self.turn("I need funding, grants only")
        self.turn("equity is fine too")
        self.turn("Kenya")
        self.turn("solar installation")
        self.assertNotIn("equity", self.exclusions)
        self.turn("loans are fine too")  # Answering the stage question with a choice.
        self.assertIn("What stage", self.turn("equity is fine too") or "")
        self.turn("grants only", answer=FOUND)
        self.assertTrue({"loan", "equity"} <= set(self.exclusions))

    def test_ambiguous_change_asks_and_changes_nothing(self):
        for text in ("maybe equity", "equity", "up to 10% equity", "equity depends on the terms",
                     "equity is not ideal", "no preference", "not only grants", "no grants",
                     "grants or loans only", "only grants and loans", "drop the no equity rule", "no restrictions"):
            with self.subTest(text=text):
                self.to_preference_question("I run a solar startup in Kenya. Grants only.")
                before = self.records()
                self.assertIn("not sure which funding types", self.turn(text))
                self.assertIsNone(self.query)
                self.assertEqual(self.records(), before)
        self.turn("keep it", answer=FOUND)
        self.assertTrue({"loan", "equity"} <= set(self.exclusions))
        self.assertIn("solar", self.query)

    def test_earlier_exclusion_survives_unrelated_answers(self):
        self.to_preference_question("I run a solar startup in Kenya seeking funding, no equity")
        self.turn("up to $50k", answer=FOUND)
        self.assertEqual(self.exclusions, ("equity",))

    # Combined with the readable lead layout ------------------------------------
    def search_with(self, results):
        """Use the real search, filtering and layout with a fake provider response."""
        def run(query, diagnostics, cards, exclusions, geography, intent=None):
            response = Mock(status_code=200)
            response.json.return_value = {"results": results}
            with patch.dict(os.environ, {"TAVILY_API_KEY": "offline-test", "FUNDING_SCOUT_AI_DISCOVERY": "0"}), \
                 patch.object(scout.requests, "post", return_value=response):
                return scout._search_sync(query, diagnostics, cards, exclusions, geography, intent)
        return run

    def test_question_follows_research_leads_but_not_funding_leads(self):
        lead = {"title": "Example Fund", "url": "https://example.org/a", "source_type": "unclassified"}
        for group, asked in (("research_pointers", "stage"), ("monitoring_leads", "stage"), ("candidates", None)):
            with self.subTest(group=group):
                result = scout.format_triage({"candidates": [], "monitoring_leads": [], "research_pointers": [], group: [lead]},
                                             query="solar grants for a business operating in Kenya")
                self.assertIn("**1. Example Fund**", result)
                self.assertEqual(scout._followup_question(result), asked)

    def test_kenya_solar_continues_after_readable_research_leads(self):
        results = [{"title": "Kenya Solar Grant Programme — directory", "url": "https://startuphub.example/directory/solar",
                    "content": "Grants for solar energy startups in Kenya."}]
        first = self.turn(SOLAR, answer=self.search_with(results))
        self.assertIn("Your top 3", first)
        self.assertIn("What stage is the business at", first)
        self.assertIn("temporarily saved", first)
        self.assertNotIn("does not store", first)
        self.turn("@funding-scout " + STAGE, answer=self.search_with(results))
        for fact in ("solar", "Kenya", "growth stage"):
            self.assertIn(fact, self.query)

    def test_changed_preference_is_consistent_in_wording_and_filtering(self):
        results = [
            {"title": f"{name} Solar {kind} Programme — directory", "url": f"https://startuphub.example/directory/{name}",
             "content": f"{kind} for solar energy startups in Kenya."}
            for name, kind in (("Acacia", "Grants"), ("Baobab", "Equity investment"), ("Cedar", "Loans"))
        ]
        base = "I run a solar startup in Kenya and am looking for grant funding"
        cases = (
            (base + ", grants only.", "equity is fine too", {"Acacia", "Baobab"}, "grants only"),
            (base, "loans only", {"Cedar"}, "grant"),
        )
        for request, change, shown, stale in cases:
            with self.subTest(change=change):
                self.storage = Storage()
                search = self.search_with(results)
                self.turn(request, answer=search)
                self.turn("growth stage", answer=search)
                reply = self.turn(change, answer=search)
                self.assertEqual({name for name in ("Acacia", "Baobab", "Cedar") if name in reply}, shown)
                self.assertNotIn(stale, self.query.casefold())

    # Clarification reflects what is already known -----------------------------
    ASKS = {
        "country": "Which country your business operates in",
        "activity": "What your business does (its main activity or sector)",
        "stage": "its stage, and whether",
        "preference": "any funding preference",
    }
    LEADS = [
        {"title": f"{name} Solar {kind} Programme — directory", "url": f"https://startuphub.example/directory/{name}",
         "content": f"{kind} for solar installation startups. Applicants must be based in {place}."}
        for name, kind, place in (("Acacia", "Grants", "Kenya"), ("Baobab", "Equity investment", "Kenya"),
                                  ("Cedar", "Loans", "Kenya"), ("Dogwood", "Grants", "India"))
    ]

    def assert_asks_only(self, reply, missing):
        for name, wording in self.ASKS.items():
            (self.assertIn if name in missing else self.assertNotIn)(wording.casefold(), reply.casefold())

    def test_exact_live_sequence_asks_only_for_missing_details(self):
        self.assertIn("Happy to help", self.turn("I need funding"))
        self.assertIsNone(self.query)
        for text, missing, known in (
            ("Pre-revenue", {"country", "activity", "preference"}, ["**Stage:** Pre-revenue"]),
            ("Kenya", {"activity", "preference"}, ["**Country:** Kenya", "**Stage:** Pre-revenue"]),
            ("Grants only", {"activity"}, ["**Country:** Kenya", "**Stage:** Pre-revenue", "**Funding preference:** Grants only"]),
        ):
            with self.subTest(text=text):
                reply = self.turn(text)
                self.assertIsNone(self.query)
                self.assert_asks_only(reply, missing)
                for fact in known:
                    self.assertIn(fact, reply)
                self.assertIn("temporarily saved", reply)
        reply = self.turn("Solar installation", answer=self.search_with(self.LEADS))
        self.assertEqual(self.geography, "Kenya")
        self.assertTrue({"loan", "equity"} <= set(self.exclusions))
        self.assertIn("Acacia", reply)

    def test_every_answer_order_reaches_search_and_filtering(self):
        answers = {"country": "Kenya", "activity": "Solar installation", "stage": "Pre-revenue", "preference": "Grants only"}
        for order in permutations(answers):
            with self.subTest(order=order):
                self.storage, given = Storage(), set()
                self.turn("I need funding")
                for name in order:
                    reply = self.turn(answers[name], answer=self.search_with(self.LEADS))
                    given.add(name)
                    if {"country", "activity"} <= given:
                        self.assertIsNotNone(self.query)
                    else:
                        self.assertIsNone(self.query)
                        self.assert_asks_only(reply, set(answers) - given)
                for fact in answers.values():
                    self.assertIn(fact.casefold(), self.query.casefold())
                self.assertEqual(self.geography, "Kenya")
                self.assertTrue({"loan", "equity"} <= set(self.exclusions))
                self.assertEqual([n for n in ("Acacia", "Baobab", "Cedar", "Dogwood") if n in reply], ["Acacia"])

    def test_accumulated_details_reach_the_ai_research_path(self):
        seen = []
        def complete(task, payload):
            seen.append((task, payload))
            return {"queries": ["Kenya solar grants"]} if task == "plan" else {"leads": []}
        def run(query, diagnostics, cards, exclusions, geography, intent=None):
            response = Mock(status_code=200)
            response.json.return_value = {"results": self.LEADS}
            with patch.dict(os.environ, {"TAVILY_API_KEY": "offline-test", "FUNDING_SCOUT_AI_DISCOVERY": "1"}), \
                 patch.object(scout, "_ai_completion", return_value=complete), \
                 patch.object(scout.requests, "post", return_value=response):
                return scout._search_sync(query, diagnostics, cards, exclusions, geography, intent)
        for text in ("I need funding", "Pre-revenue", "Kenya", "Grants only"):
            self.turn(text)
        self.turn("Solar installation", answer=run)
        self.assertEqual([task for task, _ in seen], ["plan", "assess"])
        for _, payload in seen:
            self.assertEqual(payload["geography"], "Kenya")
            self.assertTrue({"loan", "equity"} <= set(payload["excluded_instruments"]))
            sent = json.dumps(payload).casefold()
            for fact in ("kenya", "solar installation", "pre-revenue", "grants only"):
                self.assertIn(fact, sent)

    def test_stage_or_preference_is_never_taken_as_activity(self):
        for text in ("Pre-revenue", "already generating revenue", "growth stage", "Grants only", "up to $50k", "no preference",
                     "Kenya, pre-revenue", "pre-revenue, grants only"):
            with self.subTest(text=text):
                self.storage = Storage()
                self.turn("I need funding")
                self.assertIn(self.ASKS["activity"], self.turn(text))
                self.assertIsNone(self.query)

    def test_listed_answer_is_filed_by_detail(self):
        for text in ("Kenya, solar installation, pre-revenue, grants only, up to $50k",
                     "1. Kenya\n2. Solar installation\n3. Pre-revenue\n4. Grants only, up to $50k"):
            with self.subTest(text=text):
                self.storage = Storage()
                self.turn("I need funding")
                reply = self.turn(text, answer=self.search_with(self.LEADS))
                self.assertEqual(self.geography, "Kenya")
                self.assertIn("$50k", self.query)
                self.assertIn("Acacia", reply)
                self.assertNotIn("Baobab", reply)
        # One kind of detail stays exactly as written.
        self.assertEqual(scout._merge_answer("I need funding", "details", "solar kits, batteries and lamps"),
                         "I need funding; business activity: solar kits, batteries and lamps")

    def test_first_message_details_are_not_asked_again(self):
        self.assert_asks_only(self.turn("I need grants, we are pre-revenue"), {"country", "activity"})
        self.assert_asks_only(self.turn("Find funding for my registered company in Kenya"), {"activity", "stage", "preference"})

    def test_ruled_out_type_leaves_business_description_alone(self):
        request = "We make loans to farmers in Kenya and need grants; funding preference: no loans"
        self.assertIn("make loans to farmers", scout._current_wording(request, scout._effective_exclusions(request)))

    def test_every_real_followup_question_is_recognised(self):
        cases = {
            "solar lamps": "country",
            "funding for a company operating in Kenya": "activity",
            "solar grants for a business operating in Kenya": "stage",
            "growth-stage solar business operating in Kenya": "preference",
            "unregistered solar business operating in Kenya": "preference",
        }
        for query, ask in cases.items():
            with self.subTest(query=query):
                self.assertEqual(scout._followup_question(scout.fallback_guidance(query)), ask)
        self.assertIn(scout._RESTATE_SENTENCE, scout.fallback_guidance("solar lamps"))

    # Length ---------------------------------------------------------------
    def test_request_at_limit_is_saved_whole_and_over_limit_is_not_saved(self):
        base = SOLAR + " "
        exact = base + "x" * (1000 - len(base))
        self.assertIn("temporarily saved", self.turn(exact))
        self.assertEqual(self.records()[0]["text"], exact)
        reply = self.turn(exact + "x")
        self.assertIn("over 1,000 characters", reply)
        self.assertNotIn("temporarily saved", reply)
        self.assertEqual(self.storage.data, {})  # No stale shorter version.

    def test_answer_that_crosses_limit_is_used_now_but_not_saved(self):
        self.turn(SOLAR + " " + "x" * 850)
        reply = self.turn("growth stage, generating revenue, " + "with rural customers " * 4)
        self.assertIn("growth stage", self.query)
        self.assertIn("over 1,000 characters", reply)
        self.assertEqual(self.storage.data, {})

    def test_search_limit_keeps_answers_country_and_says_it_shortened(self):
        long = ("We install panels and batteries for rural clinics, schools and small shops, train local "
                "technicians, and want grant funding to expand into three more counties next year with "
                "cooperatives, women-led savings groups and county health teams. No equity. We are operating in Kenya")
        self.turn(long)
        reply = self.turn("pre-revenue, growth stage", answer=FOUND)
        self.assertLessEqual(len(self.query), 240)
        for fact in ("Kenya", "pre-revenue, growth stage", "panels"):
            self.assertIn(fact, self.query)
        self.assertIn("equity", self.exclusions)
        self.assertIn("shortened", reply)
        self.assertIn(self.query, reply)
        self.assertNotIn("shortened", self.turn(SOLAR))

    # Expiry ---------------------------------------------------------------
    def test_expiry_boundary_and_fallback(self):
        self.turn(SOLAR)
        self.now += 599
        self.turn("thanks")
        self.assertEqual(len(self.records()), 1)  # And not extended by "thanks".
        self.now += 1
        self.assertIn("Please include your country", self.turn(STAGE))
        self.assertIsNone(self.query)
        self.assertEqual(self.storage.data, {})

    def test_expired_record_is_erased_by_another_persons_message(self):
        self.turn(SOLAR)
        self.now += 601
        self.turn("hello", sender="someone-else", session=uuid4())
        self.assertEqual(self.storage.data, {})

    # Isolation ------------------------------------------------------------
    def test_other_chat_and_other_person_cannot_use_context(self):
        self.turn(SOLAR)
        for sender, session in ((self.sender, uuid4()), ("agent1qother", self.session),
                                (self.sender, "not-a-uuid"), (self.sender, "00000000-0000-0000-0000-000000000000")):
            with self.subTest(sender=sender, session=session):
                self.assertIn("Please include your country", self.turn(STAGE, sender=sender, session=session))
                self.assertIsNone(self.query)
        self.turn(STAGE, answer=FOUND)
        self.assertIn("solar", self.query)

    def test_two_conversations_stay_separate(self):
        other = uuid4()
        self.turn(SOLAR)
        self.turn("I run a fintech startup in Ghana looking for grant funding.", session=other)
        self.turn(STAGE, answer=FOUND)
        self.assertIn("solar", self.query)
        self.assertNotIn("fintech", self.query)
        self.turn(STAGE, answer=FOUND, session=other)
        self.assertIn("fintech", self.query)

    def test_capacity_is_bounded(self):
        for _ in range(66):
            self.now += 1
            self.turn(SOLAR, session=uuid4())
        self.assertEqual(len(self.records()), 64)

    # Failures -------------------------------------------------------------
    def test_storage_failures_fall_back_without_claiming_a_save(self):
        for method in ("get", "set"):
            with self.subTest(method=method):
                self.storage = Storage()
                setattr(self.storage, method, Mock(side_effect=RuntimeError("raw detail")))
                reply = self.turn(SOLAR)
                self.assertIn("couldn't save", reply)
                self.assertNotIn("temporarily saved", reply)
                self.assertIn("Please include your country", self.turn(STAGE))
        self.assertNotIn("raw detail", str(self.logger.lines))

    def test_failed_deletion_is_disclosed_and_expired_context_is_never_used(self):
        silent, loud = Mock(), Mock(side_effect=RuntimeError("raw detail"))
        for remove in (silent, loud):
            for final in (STAGE, "cancel"):
                with self.subTest(remove=remove, final=final):
                    self.storage, self.session = Storage(), uuid4()
                    first = self.turn(SOLAR)
                    self.assertIn("or a deletion fails", first)
                    self.storage.remove = remove
                    reply = self.turn(final, answer=FOUND)
                    self.assertIn("couldn't confirm", reply)
                    self.assertEqual(len(self.records()), 1)
                    self.now += 600  # Still undeletable, and still unusable.
                    self.assertIn("Please include your country", self.turn(STAGE))
                    self.assertIsNone(self.query)
                    self.assertEqual(len(self.records()), 1)
                    del self.storage.remove
                    self.turn("hello", session=uuid4())
                    self.assertEqual(self.storage.data, {})

    def test_successful_deletion_adds_no_warning_and_silent_save_failure_is_disclosed(self):
        self.turn(SOLAR)
        self.assertEqual(self.turn(STAGE, answer=FOUND), FOUND)
        self.storage.set = Mock()
        self.assertIn("couldn't save", self.turn(SOLAR))

    def test_logger_failure_and_awaitable_storage(self):
        module_logger = self.logger
        self.storage = AsyncStorage()
        self.turn(SOLAR)
        self.turn(STAGE, answer=FOUND)
        self.assertIn("solar", self.query)
        original = module_logger.info
        module_logger.info = lambda message: (_ for _ in ()).throw(RuntimeError()) if message.startswith("pending") else original(message)
        self.assertIn("temporarily saved", self.turn(SOLAR))

    def test_repeated_delivery_does_not_search_twice(self):
        self.turn(SOLAR)
        msg_id = uuid4()
        self.turn("already generating revenue", msg_id=msg_id)
        self.assertIsNotNone(self.query)
        self.assertIsNone(self.turn("already generating revenue", msg_id=msg_id))
        self.assertIsNone(self.query)

    def test_message_is_marked_before_the_search_starts(self):
        self.turn(SOLAR)
        before = self.records()[0]["message"]
        seen = []
        self.turn(STAGE, answer=lambda *_: seen.append(self.records()[0]) or FOUND)
        self.assertNotEqual(seen[0]["message"], before)
        self.assertEqual(seen[0]["text"], SOLAR)

    # Mentions -------------------------------------------------------------
    def test_repeated_mentions(self):
        for mention in ("", "@funding-scout ", "@funding-scout @funding-scout ", "@agent1qabc @funding-scout  ", "@funding-scout @agent1qabc "):
            with self.subTest(mention=mention):
                self.turn(SOLAR, mention=mention)
                self.assertNotIn("@", self.query)
                self.turn(STAGE, mention=mention, answer=FOUND)
                self.assertIn("solar", self.query)
                self.assertNotIn("@", self.query)
        self.turn(SOLAR)
        self.turn("We are growth stage @funding-scout", mention="", answer=FOUND)
        self.assertIn("solar", self.query)
        self.assertEqual(scout._strip_mentions("write to team@funding-scout.org"), "write to team@funding-scout.org")

    # Privacy and disclosure -------------------------------------------------
    def test_record_and_logs_contain_only_what_is_disclosed(self):
        msg_id = uuid4()
        self.turn(SOLAR, msg_id=msg_id)
        self.assertEqual(list(self.storage.data), [KEY])
        self.assertEqual(set(self.records()[0]), {"text", "ask", "message", "expires", "failed", "messages", "asked"})
        self.assertEqual(self.records()[0]["expires"], self.now + 600)
        raw = str(self.storage.data) + str(self.logger.lines)
        for value in (self.sender, str(self.session), self.session.hex, str(msg_id), msg_id.hex):
            self.assertNotIn(value, raw)
        self.assertNotIn("solar", str(self.logger.lines))

    def test_disclosure_matches_configured_limits(self):
        self.assertEqual(scout._PENDING_TTL, 600)
        self.assertIn("10 minutes", scout._SAVED_NOTE)
        self.assertEqual(scout._PENDING_TEXT_LIMIT, 1000)
        self.assertIn("1,000 characters", scout._TOO_LONG_NOTE)


if __name__ == "__main__":
    unittest.main()
