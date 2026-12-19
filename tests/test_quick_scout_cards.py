"""Offline card regressions; extract helpers without starting hosted agent."""
import ast
import json
import logging
import hashlib
import re
from pathlib import Path
import unittest
import time
from uuid import uuid4
from unittest.mock import patch
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

SOURCE = Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py"
NAMES = {
    "remember_card", "resolve_card_selection", "parse_text_card_response",
    "resembles_card_action",
    "create_chat", "results_card", "_clean_candidate_url", "readable_title",
    "_fully_unquote", "_safe_redirect_value", "_filtered_query", "_source_label",
    "_uncertainty_text", "_lead_next_action", "evidence_notes", "_is_customer_finance", "_source_segments", "_readable", "_around", "_clean_text", "_funding_type_text", "_sentence",
}
CONSTANTS = {
    "_BUSINESS_STAGES", "_CARD_CONTEXT", "_SEARCH_LIMIT", "_BUILD",
    "_CARD_CONTEXT_TTL", "_CARD_CONTEXT_LIMIT","_TRACKING_QUERY_KEYS", "_REDIRECT_QUERY_KEYS", "_DISPLAY_RESULT_LIMIT",
    "_BUSINESS_RECIPIENT", "_CONSUMER", "_CUSTOMER_FINANCE", "_CURRENCY", "_WHOLE_FUND", "_PAGE_FURNITURE", "_PROMOTION", "_SUBSTANCE", "_FUNDING_TYPE_LABELS"}
NODES = [n for n in ast.parse(SOURCE.read_text()).body
         if (isinstance(n, ast.FunctionDef) and n.name in NAMES)
         or (isinstance(n, ast.Assign) and any(
             isinstance(target, ast.Name) and target.id in CONSTANTS for target in n.targets
         ))]
SCOPE = dict(hashlib=hashlib, time=time, json=json, logging=logging, re=re, unquote_plus=unquote_plus,
             urlsplit=urlsplit, urlunsplit=urlunsplit,
             ChatMessage=ChatMessage, TextContent=TextContent)
exec(compile(ast.Module(body=NODES, type_ignores=[]), str(SOURCE), "exec"), SCOPE)

def lead(i=1):
    return {"title": f"Example {i}", "url": f"https://example.org/apply/{i}"}


def result_sections(card):
    return [
        section
        for child in card["root"]["children"]
        if child.get("type") == "group"
        for section in child["children"]
    ]


class CardTests(unittest.TestCase):
    def test_message_and_labels(self):
        result = SCOPE["create_chat"]("Original", {
            "candidates": [lead()],
            "research_pointers": [lead(2)],
        })

        self.assertEqual(len(result.content), 2)
        self.assertEqual(result.content[0].text, "Original")

        meta = result.content[1].metadata
        self.assertEqual(meta["card_kind"], "custom")

        card = json.loads(meta["card_payload"])
        children = card["root"]["children"]
        sections = result_sections(card)

        self.assertEqual(card["root"]["title"], "Your funding leads")
        self.assertEqual(children[0]["value"], "Funding leads")
        self.assertEqual(children[1]["direction"], "column")
        self.assertEqual(children[1]["gap"], 12)
        self.assertEqual(len(sections), 2)

        for section, item, category in (
            (sections[0], lead(), "Potential opportunity"),
            (sections[1], lead(2), "Research lead"),
        ):
            details = section["children"]

            self.assertEqual(details[0]["type"], "heading")
            self.assertEqual(details[1]["label"], category)

            self.assertTrue(any(
                child.get("label") == "Fit not yet confirmed"
                for child in details
            ))

            self.assertTrue(any(
                child.get("value") == "Evidence: " + item["url"]
                for child in details
            ))

        # Pinned SDK validates the base card, but cannot parse the
        # client-supported redirect extension added in MetadataContent.
        from uagents_core.contrib.protocols.chat.cards import validate_card_payload

        baseline = json.loads(json.dumps(card))
        for section in result_sections(baseline):
            section["children"] = [
                child for child in section["children"]
                if child.get("label") != "View source"
            ]
        self.assertIsNotNone(validate_card_payload("custom", baseline))
        self.assertIsNotNone(meta["card_id"])

        self.assertFalse(any(child["type"] in ("input", "button") for child in children))
        self.assertTrue(any(
            child.get("value") == "To refine this search, reply in this chat."
            for child in children
        ))
        for section, item in zip(sections, (lead(), lead(2))):
            self.assertTrue(any(
                child.get("label") == "View source"
                and child.get("action", {}).get("redirect") == item["url"]
                for child in section["children"]
            ))

    def test_compact_card_availability_labels(self):
        for availability, expected in (
            ("closed", "Closed now — watch for reopening"),
            ("upcoming", "Upcoming — opening unconfirmed"),
            ("unknown", "Fit not yet confirmed"),
        ):
            with self.subTest(availability=availability):
                item = lead()
                item["availability"] = availability
                card = SCOPE["results_card"]({
                    "monitoring_leads": [item]
                })
                details = result_sections(card)[0]["children"]
                self.assertTrue(any(
                    child.get("label") == expected
                    for child in details
                ))

    def test_supported_excerpt_details_are_preserved(self):
        item = lead()
        item["evidence_notes"] = ["Amount in search excerpt: Up to USD 50,000."]
        card = SCOPE["results_card"]({"candidates": [item]})
        details = result_sections(card)[0]["children"]
        self.assertTrue(any("USD 50,000" in detail.get("value", "") for detail in details))

    def test_evidence_cleaning(self):
        notes = SCOPE["evidence_notes"](
            "### Leave a Comment Cancel reply\n1 Reply\n"
            "Spiro secured $50 million in historical financing. "
            "Applicants must operate in Nigeria. Deadline: 30 June."
        )
        self.assertFalse(any("$50 million" in n for n in notes))  # Money a company raised is not an award.
        self.assertTrue(any("Applicants must operate in Nigeria" in n for n in notes))
        self.assertTrue(any("30 June" in n for n in notes))
        self.assertFalse(any(re.search(r"#|Leave a Comment|Cancel reply|1 Reply", n) for n in notes))

    def test_flattened_markdown_evidence(self):
        notes = SCOPE["evidence_notes"](
            "## Financing update ### Spiro secured $50 million. "
            "| --- | --- | Applicants must operate in Nigeria. Deadline: 30 June."
        )
        self.assertFalse(any("$50 million" in n for n in notes))
        self.assertTrue(any("Applicants must operate in Nigeria" in n for n in notes))
        self.assertTrue(any("30 June" in n for n in notes))
        self.assertFalse(any("#" in n or "---" in n for n in notes))

    def test_cap(self):
        card = SCOPE["results_card"]({"candidates": [lead(i) for i in range(7)]})
        self.assertEqual(len(result_sections(card)), 5)

    def test_empty_and_unsafe(self):
        for assessment in ({}, {"candidates": []}, {"candidates": [
            {"title": "Unsafe", "url": "file:///private/doc"}]}):
            with self.subTest(assessment=assessment):
                self.assertEqual(len(SCOPE["create_chat"]("Fallback", assessment).content), 1)

    def test_url_validation(self):
        clean = SCOPE["_clean_candidate_url"]
        url = lead()["url"]
        self.assertEqual(clean(url), url)
        for bad in (f"[{url}]({url})", "javascript:alert(1)", "file:///private/doc"):
            self.assertIsNone(clean(bad))

    def test_meaningful_query_and_fragment_routes_are_preserved(self):
        clean = SCOPE["_clean_candidate_url"]
        cases = (
            "https://apply.funder.org/application?id=APP-2048",
            "https://funder.org/calls/view?programme=climate&round=2027",
            "https://funder.org/opportunities#apply-now",
            "https://portal.funder.org/#/applications/ABC-42",
            "https://funder.org/apply?application_id=A%2FB+2027",
        )
        for url in cases:
            with self.subTest(url=url):
                self.assertEqual(clean(url), url)

    def test_tracking_is_removed_without_losing_semantic_parameters(self):
        clean = SCOPE["_clean_candidate_url"]
        self.assertEqual(
            clean("https://funder.org/apply?utm_source=newsletter&tracking=1"),
            "https://funder.org/apply",
        )
        self.assertEqual(
            clean("https://funder.org/apply?call_id=77&utm_source=partner&lang=en"),
            "https://funder.org/apply?call_id=77&lang=en",
        )

    def test_external_redirect_parameters_are_removed(self):
        clean = SCOPE["_clean_candidate_url"]
        for redirect in (
            "https%3A%2F%2Fevil.example",
            "%2F%2Fevil.example%2Fapply",
            "https%253A%252F%252Fevil.example",
            "https%25253A%25252F%25252Fevil.example",
            "javascript%3Aalert%281%29",
        ):
            with self.subTest(redirect=redirect):
                self.assertEqual(
                    clean(f"https://funder.org/apply?call_id=77&redirect={redirect}"),
                    "https://funder.org/apply?call_id=77",
                )
        self.assertEqual(
            clean("https://funder.org/apply?call_id=77&%2572edirect=https%253A%252F%252Fevil.example"),
            "https://funder.org/apply?call_id=77",
        )
        same_host = "https://funder.org/apply?redirect=https%3A%2F%2Ffunder.org%2Fapplication%2F77"
        self.assertEqual(clean(same_host), same_host)
        relative = "https://funder.org/apply?next=%2Fapplication%2F77"
        self.assertEqual(clean(relative), relative)

    def test_card_evidence_preserves_semantic_locator(self):
        url = "https://funder.org/apply?call_id=77#requirements"
        card = SCOPE["results_card"]({
            "candidates": [{"title": "Call 77", "url": url}]
        })
        details = result_sections(card)[0]["children"]
        self.assertTrue(any(
            child.get("value") == "Evidence: " + url
            for child in details
        ))

    def test_card_failure_preserves_text(self):
        with patch.dict(SCOPE, {"results_card": lambda _: 1 / 0}):
            reply = SCOPE["create_chat"]("Fallback", {"candidates": [lead()]})
        self.assertEqual(len(reply.content), 1)
        self.assertEqual(reply.content[0].text, "Fallback")

    def test_oversized_payload_falls_back(self):
        with patch.dict(SCOPE, {"results_card": lambda _: {"large": "x" * 70000}}):
            reply = SCOPE["create_chat"]("Fallback", {"candidates": [lead()]})
        self.assertEqual(len(reply.content), 1)

class CardInteractionTests(unittest.TestCase):
    def setUp(self):
        SCOPE["_CARD_CONTEXT"].clear()
        self.addCleanup(SCOPE["_CARD_CONTEXT"].clear)
        self.card_id = uuid4()
        self.query = (
            "Find working capital in Nigeria "
            "for electric mobility, excluding equity"
        )
        SCOPE["remember_card"](
            self.card_id, "sender-a", self.query
        )

    def response(self, stage="generating_revenue",
                 action="refine_search", cancelled=False):
        from uagents_core.contrib.protocols.chat.cards import (
            create_card_response_content,
            extract_card_response,
        )
        return extract_card_response(
            create_card_response_content(
                card_id=self.card_id,
                selection={
                    "action": action,
                    "business_stage": stage,
                },
                cancelled=cancelled,
            )
        )

    def test_refinement_preserves_original_request(self):
        query, error = SCOPE["resolve_card_selection"](
            "sender-a", self.response()
        )
        self.assertIsNone(error)
        self.assertEqual(
            query,
            self.query + "; business stage: Generating revenue"
        )

    def test_refinement_replaces_prior_stage(self):
        SCOPE["remember_card"](
            self.card_id, "sender-a",
            "Find grants for a pre-revenue agritech business in Kenya, excluding equity",
        )
        query, error = SCOPE["resolve_card_selection"]("sender-a", self.response())
        self.assertIsNone(error)
        self.assertNotIn("pre-revenue", query)
        self.assertIn("Generating revenue", query)
        for term in ("grants", "agritech", "Kenya", "excluding equity"):
            self.assertIn(term, query)

    def test_context_diagnostics_distinguish_lookup_outcomes(self):
        resolve = SCOPE["resolve_card_selection"]
        with self.assertLogs(level="INFO") as logs:
            resolve("sender-b", self.response())
            with patch.object(time, "monotonic", return_value=time.monotonic() + 1801):
                resolve("sender-a", self.response())
            resolve("sender-a", self.response())
            resolve("sender-a", self.response())
        for outcome in ("sender_mismatch", "expired", "ok", "missing"):
            self.assertTrue(any("lookup=" + outcome in line for line in logs.output))
            level = "INFO" if outcome == "ok" else "WARNING"
            self.assertTrue(any(line.startswith(level) and "lookup=" + outcome in line for line in logs.output))
        self.assertFalse(any("sender-a" in line or self.query in line for line in logs.output))

    def test_duplicate_submission_rejected(self):
        resolve = SCOPE["resolve_card_selection"]
        resolve("sender-a", self.response())
        query, error = resolve("sender-a", self.response())
        self.assertIsNone(query)
        self.assertIsNotNone(error)

    def test_sender_isolation(self):
        resolve = SCOPE["resolve_card_selection"]
        query, error = resolve("sender-b", self.response())
        self.assertIsNone(query)
        self.assertIsNotNone(error)

        query, error = resolve("sender-a", self.response())
        self.assertIsNotNone(query)
        self.assertIsNone(error)

    def test_expired_selection(self):
        with patch.object(
            time, "monotonic",
            return_value=time.monotonic() + 1801
        ):
            query, error = SCOPE["resolve_card_selection"](
                "sender-a", self.response()
            )
        self.assertIsNone(query)
        self.assertIsNotNone(error)

    def test_invalid_stage(self):
        query, error = SCOPE["resolve_card_selection"](
            "sender-a", self.response(stage="invalid")
        )
        self.assertIsNone(query)
        self.assertIsNotNone(error)

    def test_invalid_action(self):
        query, error = SCOPE["resolve_card_selection"](
            "sender-a", self.response(action="unknown")
        )
        self.assertIsNone(query)
        self.assertIsNotNone(error)

    def test_cancelled_selection(self):
        query, error = SCOPE["resolve_card_selection"](
            "sender-a", self.response(cancelled=True)
        )
        self.assertIsNone(query)
        self.assertIsNotNone(error)

    def test_context_store_is_bounded(self):
        for i in range(300):
            SCOPE["remember_card"](
                uuid4(), "sender-a", self.query
            )
        self.assertLessEqual(
            len(SCOPE["_CARD_CONTEXT"]),
            SCOPE["_CARD_CONTEXT_LIMIT"],
        )


class CardSourceTests(unittest.TestCase):
    def setUp(self):
        SCOPE["_CARD_CONTEXT"].clear()
        self.addCleanup(SCOPE["_CARD_CONTEXT"].clear)
        self.sender = "sender-a"
        self.card_id = uuid4()
        self.urls = (
            "https://example.org/apply/1",
            "https://example.org/apply/2",
        )
        SCOPE["remember_card"](
            self.card_id, self.sender, "Find funding",
            source_urls=self.urls,
        )

    def response(self, index=0, card_id=None):
        from uagents_core.contrib.protocols.chat.cards import (
            create_card_response_content,
            extract_card_response,
        )
        return extract_card_response(
            create_card_response_content(
                card_id=card_id or self.card_id,
                selection={
                    "action": "view_source",
                    "source_index": index,
                    "card_id": str(card_id or self.card_id),
                },
            )
        )

    def test_source_button_returns_correct_url(self):
        for index, url in enumerate(self.urls):
            with self.subTest(index=index):
                result, message = SCOPE[
                    "resolve_card_selection"
                ](self.sender, self.response(index))
                self.assertIsNone(result)
                self.assertEqual(message, "Source: " + url)

    def test_source_lookup_does_not_consume_refinement(self):
        resolve = SCOPE["resolve_card_selection"]
        resolve(self.sender, self.response(0))

        from uagents_core.contrib.protocols.chat.cards import (
            create_card_response_content,
            extract_card_response,
        )
        refinement = extract_card_response(
            create_card_response_content(
                card_id=self.card_id,
                selection={
                    "action": "refine_search",
                    "business_stage": "generating_revenue",
                },
            )
        )

        request, error = resolve(self.sender, refinement)
        self.assertIsNone(error)
        self.assertIn("Generating revenue", request)

    def test_unauthorized_or_invalid_source(self):
        resolve = SCOPE["resolve_card_selection"]

        for sender, response in (
            ("sender-b", self.response(0)),
            (self.sender, self.response(99)),
            (self.sender, self.response(-1)),
            (self.sender, self.response(True)),
            (self.sender, self.response(
                0, card_id=uuid4()
            )),
        ):
            request, message = resolve(sender, response)
            self.assertIsNone(request)
            self.assertNotIn("https://", message)

    def test_direct_metadata_source_redirects_preserve_rich_card(self):
        from uagents_core.contrib.protocols.chat.cards import validate_card_payload

        reply = SCOPE["create_chat"](
            "Results",
            {"candidates": [lead(1), lead(2)]},
            sender=self.sender,
            request_text="Find funding",
        )
        self.assertEqual(reply.content[0].text, "Results")
        metadata = reply.content[1]
        card = json.loads(metadata.metadata["card_payload"])
        baseline = json.loads(json.dumps(card))
        for section in result_sections(baseline):
            section["children"] = [
                child for child in section["children"]
                if child.get("label") != "View source"
            ]
        self.assertIsNotNone(validate_card_payload("custom", baseline))

        for index, section in enumerate(result_sections(card)):
            buttons = [
                child for child in section["children"]
                if child.get("type") == "button"
                and child.get("label") == "View source"
            ]
            self.assertEqual(len(buttons), 1)
            self.assertEqual(
                buttons[0]["action"],
                {"redirect": lead(index + 1)["url"]},
            )
            self.assertTrue(any(
                item.get("value") == "Evidence: " + lead(index + 1)["url"]
                for item in section["children"]
            ))

        # Source redirects do not require runtime-local card context.
        SCOPE["_CARD_CONTEXT"].clear()
        self.assertEqual(
            json.loads(metadata.metadata["card_payload"])
                ["root"]["children"][1]["children"][0]["children"][-1]
                ["action"]["redirect"],
            lead(1)["url"],
        )

    def test_oversized_evidence_is_bounded_in_the_card(self):
        oversized = lead()
        oversized["evidence_notes"] = ["A" * 70000]
        reply = SCOPE["create_chat"](
            "Results", {"candidates": [oversized]},
            sender=self.sender, request_text="Find funding",
        )
        self.assertEqual(reply.content[0].text, "Results")
        self.assertEqual(len(reply.content), 2)
        self.assertLess(len(reply.content[1].metadata["card_payload"]), 65536)

    def test_text_json_source_response(self):
        payload = json.dumps({
            "selection": {
                "action": "view_source",
                "source_index": 1,
                "card_id": str(self.card_id),
            },
            "approved": True,
        })
        response = SCOPE["parse_text_card_response"](payload)
        request, message = SCOPE[
            "resolve_card_selection"
        ](self.sender, response)

        self.assertIsNone(request)
        self.assertEqual(message, "Source: " + self.urls[1])


class TextCardResponseTests(unittest.TestCase):
    def setUp(self):
        SCOPE["_CARD_CONTEXT"].clear()
        self.addCleanup(SCOPE["_CARD_CONTEXT"].clear)
        self.card_id = uuid4()
        self.original = (
            "Find working capital in Nigeria, excluding equity"
        )
        SCOPE["remember_card"](
            self.card_id, "sender-a", self.original
        )

    def text_response(self, card_id=None, stage="generating_revenue",
                      approved=True):
        return json.dumps({
            "selection": {
                "action": "refine_search",
                "business_stage": stage,
                "card_id": str(card_id or self.card_id),
            },
            "approved": approved,
        })

    def test_legacy_text_selection(self):
        response = SCOPE["parse_text_card_response"](
            self.text_response()
        )
        self.assertEqual(response.card_id, self.card_id)
        result, error = SCOPE["resolve_card_selection"](
            "sender-a", response
        )
        self.assertIsNone(error)
        self.assertEqual(
            result,
            self.original + "; business stage: Generating revenue"
        )

    def test_wrong_sender(self):
        response = SCOPE["parse_text_card_response"](
            self.text_response()
        )
        result, error = SCOPE["resolve_card_selection"](
            "sender-b", response
        )
        self.assertIsNone(result)
        self.assertIsNotNone(error)

    def test_forged_card_id(self):
        response = SCOPE["parse_text_card_response"](
            self.text_response(card_id=uuid4())
        )
        result, error = SCOPE["resolve_card_selection"](
            "sender-a", response
        )
        self.assertIsNone(result)
        self.assertIsNotNone(error)

    def test_duplicate_text_selection(self):
        response = SCOPE["parse_text_card_response"](
            self.text_response()
        )
        resolve = SCOPE["resolve_card_selection"]
        self.assertIsNotNone(resolve("sender-a", response)[0])
        self.assertIsNone(resolve("sender-a", response)[0])

    def test_missing_or_invalid_id(self):
        bad = json.dumps({
            "selection": {
                "action": "refine_search",
                "business_stage": "generating_revenue",
            }
        })
        with self.assertRaises(ValueError):
            SCOPE["parse_text_card_response"](bad)

        with self.assertRaises(ValueError):
            SCOPE["parse_text_card_response"](
                self.text_response(card_id="invalid")
            )

    def test_unrelated_chat_and_invalid_stage(self):
        self.assertIsNone(
            SCOPE["parse_text_card_response"](
                "Find grants for a startup in Kenya"
            )
        )
        self.assertIsNone(
            SCOPE["parse_text_card_response"](
                '{"hello":"world"}'
            )
        )
        response = SCOPE["parse_text_card_response"](
            self.text_response(stage="not-a-stage")
        )
        result, error = SCOPE["resolve_card_selection"](
            "sender-a", response
        )
        self.assertIsNone(result)
        self.assertIsNotNone(error)

    def test_unapproved_selection(self):
        response = SCOPE["parse_text_card_response"](
            self.text_response(approved=False)
        )
        self.assertTrue(response.cancelled)
        self.assertIsNone(
            SCOPE["resolve_card_selection"](
                "sender-a", response
            )[0]
        )


class CardActionSafetyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        SCOPE["_CARD_CONTEXT"].clear()
        self.addCleanup(SCOPE["_CARD_CONTEXT"].clear)

    def card_message(self, action, card_id, index=0, variant="flat"):
        selection = {
            "action": action,
            "card_id": str(card_id),
            "source_index": index,
        }
        if variant == "nested":
            text = json.dumps({"selection": selection, "approved": True})
        elif variant == "fenced":
            text = "ASI:One selection:\n```json\n" + json.dumps(
                {"selection": selection, "approved": True}
            ) + "\n```"
        elif variant == "prose":
            text = (
                "User approved action view_source, card_id: "
                + str(card_id) + ", source_index: " + str(index)
            )
        else:
            text = json.dumps(selection)
        return ChatMessage(content=[TextContent(text=text)])

    async def test_view_source_delivery_never_searches(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock
        import asyncio
        import requests
        from uagents_core.contrib.protocols.chat import (
            ChatAcknowledgement,
        )

        nodes = [
            n for n in ast.parse(SOURCE.read_text()).body
            if isinstance(n, ast.AsyncFunctionDef)
            and n.name == "handle_chat"
        ]
        scope = dict(SCOPE)
        scope.update(
            Context=object,
            ChatAcknowledgement=ChatAcknowledgement,
            asyncio=asyncio,
            os=__import__('os'),
            requests=requests,
            track_shipmas_user=Mock(),
            guidance_reply=Mock(return_value=None),
            clarification_reply=Mock(return_value=None),
            extract_exclusions=Mock(return_value=()),
            search_query=Mock(return_value="SHOULD NEVER SEARCH"),
            requested_geography=Mock(return_value=None),
            _search_sync=Mock(return_value="UNEXPECTED SEARCH"),
        )
        exec(compile(
            ast.Module(body=nodes, type_ignores=[]),
            str(SOURCE), "exec"
        ), scope)

        card_id = uuid4()
        original = "Find grants for a battery-swap business in Nigeria"
        url = "https://example.org/official-funding"
        SCOPE["remember_card"](
            card_id, "sender-a", original, source_urls=[url]
        )

        for variant in ("flat", "nested", "fenced", "prose"):
            with self.subTest(variant=variant):
                ctx = SimpleNamespace(send=AsyncMock(), logger=Mock())
                msg = self.card_message(
                    "view_source", card_id, variant=variant
                )
                await scope["handle_chat"](ctx, "sender-a", msg)
                self.assertEqual(ctx.send.await_count, 2)
                self.assertEqual(
                    ctx.send.await_args_list[1].args[1].content[0].text,
                    "Source: " + url,
                )
                scope["_search_sync"].assert_not_called()
                scope["search_query"].assert_not_called()

        for text in (
            '{"selection":{"action":"view_source","source_index":0}}',
            "User approved a view source action but omitted card_id",
            "User approved the card action",
            "card_id: malformed; source_index: 0",
            '{"selection":{"action":"view_source",',
        ):
            with self.subTest(text=text):
                ctx = SimpleNamespace(send=AsyncMock(), logger=Mock())
                await scope["handle_chat"](
                    ctx, "sender-a",
                    ChatMessage(content=[TextContent(text=text)])
                )
                self.assertEqual(ctx.send.await_count, 2)
                self.assertNotIn(
                    "UNEXPECTED SEARCH",
                    ctx.send.await_args_list[1].args[1].content[0].text,
                )
                scope["_search_sync"].assert_not_called()

    def test_parser_and_fail_closed_detection(self):
        self.assertTrue(SCOPE["resembles_card_action"](
            "card_id: missing; source_index: 1"
        ))
        self.assertTrue(SCOPE["resembles_card_action"](
            'The "selection": {"action": "view_source"}'
        ))
        self.assertFalse(SCOPE["resembles_card_action"](
            "Find grants for a revenue-generating farm in Kenya"
        ))
        self.assertIsNone(SCOPE["parse_text_card_response"](
            "Find grants for a revenue-generating farm in Kenya"
        ))


class CardHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_query_refinement_reaches_search(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock
        from uagents_core.contrib.protocols.chat import (
            ChatAcknowledgement,
        )
        from uagents_core.contrib.protocols.chat.cards import (
            create_card_response_content,
        )
        import asyncio
        import requests

        nodes = [
            node for node in ast.parse(SOURCE.read_text()).body
            if isinstance(node, ast.AsyncFunctionDef)
            and node.name == "handle_chat"
        ]

        original = (
            "Find investors and working capital financing for an "
            "electric mobility business operating battery-swapping "
            "infrastructure in Nigeria, with financing for additional "
            "stations, battery inventory, fleet partnerships and "
            "expansion into underserved urban markets; excluding equity"
        )

        search = Mock(return_value="Offline test result")
        ctx = SimpleNamespace(
            send=AsyncMock(),
            logger=Mock(),
        )

        scope = dict(SCOPE)
        scope.update(
            Context=object,
            ChatAcknowledgement=ChatAcknowledgement,
            asyncio=asyncio,
            os=__import__('os'),
            requests=requests,
            MAX_QUERY_LENGTH=240,
            track_shipmas_user=Mock(),
            guidance_reply=Mock(return_value=None),
            clarification_reply=Mock(return_value=None),
            _search_sync=search,
        )

        helpers = [
            node for node in ast.parse(SOURCE.read_text()).body
            if isinstance(node, ast.FunctionDef)
            and node.name in {"search_query", "_normalize_flexible_preferences"}
        ]
        exec(compile(
            ast.Module(body=helpers, type_ignores=[]),
            str(SOURCE), "exec"
        ), scope)

        scope["extract_exclusions"] = Mock(
            return_value=("equity",)
        )
        scope["requested_geography"] = Mock(
            return_value="Nigeria"
        )

        exec(compile(
            ast.Module(body=nodes, type_ignores=[]),
            str(SOURCE), "exec"
        ), scope)

        card_id = uuid4()
        SCOPE["_CARD_CONTEXT"].clear()
        self.addCleanup(SCOPE["_CARD_CONTEXT"].clear)
        SCOPE["remember_card"](card_id, "sender-a", original)

        message = ChatMessage(content=[
            create_card_response_content(
                card_id=card_id,
                selection={
                    "action": "refine_search",
                    "business_stage": "generating_revenue",
                },
            )
        ])

        from unittest.mock import Mock as MockFunction
        original_create_chat = scope["create_chat"]
        scope["create_chat"] = MockFunction(
            wraps=original_create_chat
        )

        await scope["handle_chat"](ctx, "sender-a", message)

        self.assertEqual(
            scope["create_chat"].call_args.kwargs["request_text"],
            original + "; business stage: Generating revenue",
        )

        search.assert_called_once()
        args = search.call_args.args
        query = args[0]

        self.assertLessEqual(len(query), 240)
        self.assertIn("Generating revenue", query)
        self.assertIn("Nigeria", query)
        self.assertIn("battery-swapping", query)
        self.assertEqual(args[3], ("equity",))
        self.assertEqual(args[4], "Nigeria")

        full_request = original + "; business stage: Generating revenue"
        scope["extract_exclusions"].assert_called_once_with(full_request)
        scope["requested_geography"].assert_called_once_with(full_request)

        self.assertEqual(ctx.send.await_count, 2)
        self.assertIsInstance(
            ctx.send.await_args_list[0].args[1],
            ChatAcknowledgement,
        )

        # Replaying the same selection must not trigger another search.
        await scope["handle_chat"](ctx, "sender-a", message)
        search.assert_called_once()

        # ASI:One legacy text-JSON selection must also reach search.
        next_card_id = uuid4()
        SCOPE["remember_card"](
            next_card_id, "sender-a", original
        )

        text_message = ChatMessage(content=[
            TextContent(text=json.dumps({
                "selection": {
                    "action": "refine_search",
                    "business_stage": "growth_expansion",
                    "card_id": str(next_card_id),
                },
                "approved": True,
            }))
        ])

        await scope["handle_chat"](
            ctx, "sender-a", text_message
        )

        self.assertEqual(search.call_count, 2)
        second_query = search.call_args.args[0]

        self.assertIn("Growth and expansion", second_query)
        self.assertLessEqual(len(second_query), 240)

        # A replay must not execute another search.
        await scope["handle_chat"](
            ctx, "sender-a", text_message
        )
        self.assertEqual(search.call_count, 2)


if __name__ == "__main__":
    unittest.main()
