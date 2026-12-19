"""Transport-neutral Quick Scout service for website and mocked integrations.

The service reuses the deterministic Quick Scout intent, query, search triage,
evidence and failure logic used by Agentverse. It owns no HTTP server, account,
durable conversation state or provider credential.
"""
from __future__ import annotations

from collections import deque
import json
import os
import re
import threading
import time
from typing import Any, Callable, Mapping, Protocol

import requests

_previous_library_mode = os.environ.get("FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE")
os.environ["FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE"] = "1"
try:
    from .agent_direct_chat import (
        _ask_reader, _read_with_backup, _facts_from_rules, _facts_intent, _facts_line, _empty_facts, _rank, _reader_on, _rules_first, _understand, _work_done,
        _FUNDERS_CHECKED, _INSTRUMENTS, _LANE_TIMEOUT, _READ_FULL_PAGES, _RESTATE_SENTENCE, _TAVILY_RESULTS_PER_CALL,
        _bare_host, _current_note, _funder_matches, _matches_text, _named_funder, _only_useful_leads,
        _bounded_search_query, _clean_text, _current_wording, _effective_exclusions,
        _followup_question, _funding_intent, _funding_type_text, _has_stage_or_revenue,
        _left_out, _reply_intent, _route_chat_request, _run_search_pipeline,
        _strip_mentions, guidance_reply, requested_geography,
    )
except ImportError:  # Direct module execution used by the existing test layout.
    from agent_direct_chat import (  # type: ignore
        _ask_reader, _read_with_backup, _facts_from_rules, _facts_intent, _facts_line, _empty_facts, _rank, _reader_on, _rules_first, _understand, _work_done,
        _FUNDERS_CHECKED, _INSTRUMENTS, _LANE_TIMEOUT, _READ_FULL_PAGES, _RESTATE_SENTENCE, _TAVILY_RESULTS_PER_CALL,
        _bare_host, _current_note, _funder_matches, _matches_text, _named_funder, _only_useful_leads,
        _bounded_search_query, _clean_text, _current_wording, _effective_exclusions,
        _followup_question, _funding_intent, _funding_type_text, _has_stage_or_revenue,
        _left_out, _reply_intent, _route_chat_request, _run_search_pipeline,
        _strip_mentions, guidance_reply, requested_geography,
    )
finally:
    if _previous_library_mode is None:
        os.environ.pop("FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE", None)
    else:
        os.environ["FUNDING_SCOUT_QUICK_SCOUT_LIBRARY_MODE"] = _previous_library_mode


API_SCHEMA_VERSION = "funding-scout.quick-scout.v1"
MAX_MESSAGE_CHARS = 2_000
MAX_CONVERSATION_TURNS = 12
# Only the closing question of an assistant turn is used, so long replies are clipped.
ASSISTANT_TAIL_CHARS = 800
MAX_CONVERSATION_CHARS = 6_000
MAX_PROVIDER_CALLS = 2


class QuickScoutContractError(ValueError):
    def __init__(self, message: str, *, field: str, category: str):
        super().__init__(message)
        self.field = field
        self.category = category


class SearchProvider(Protocol):
    def search(self, query: str, *, timeout: int, domains: list[str] | None = None) -> list[dict] | None: ...
    def usage_report(self) -> Mapping[str, Any]: ...


class RateLimiter(Protocol):
    def allow(self, client_key: str) -> bool: ...


class InMemoryRateLimiter:
    """Best-effort local limiter; not a durable distributed production limit."""

    def __init__(self, *, requests_per_minute: int = 10, now: Callable[[], float] = time.monotonic):
        if requests_per_minute < 1:
            raise ValueError("requests_per_minute must be positive")
        self.requests_per_minute = requests_per_minute
        self.now = now
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> bool:
        key = str(client_key or "anonymous")[:160]
        current = self.now()
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and current - events[0] >= 60:
                events.popleft()
            if len(events) >= self.requests_per_minute:
                return False
            events.append(current)
            return True


class TavilyQuickScoutProvider:
    """Existing bounded Tavily configuration with server-side credentials."""

    def __init__(self, api_key: str | None = None):
        self._api_key = (api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")).strip()
        self.calls = 0
        self._lock = threading.Lock()  # The two searches run at the same time.

    def search(self, query: str, *, timeout: int, domains: list[str] | None = None) -> list[dict] | None:
        if not self._api_key:
            raise RuntimeError("search_not_configured")
        with self._lock:
            if self.calls >= MAX_PROVIDER_CALLS:
                raise RuntimeError("search_call_limit")
            self.calls += 1
        response = requests.post(
            "https://api.tavily.com/search",
            headers={"Authorization": "Bearer " + self._api_key},
            json={
                "query": query,
                "search_depth": "basic",
                "max_results": _TAVILY_RESULTS_PER_CALL,
                "include_answer": False,
                # Page text comes inside the same search, at the same price, as in the chat agent.
                "include_raw_content": "markdown" if _READ_FULL_PAGES and timeout >= _LANE_TIMEOUT else False,
                **({"include_domains": domains} if domains else {}),
            },
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        results = payload.get("results") if isinstance(payload, dict) else None
        return results if isinstance(results, list) else None

    def usage_report(self) -> Mapping[str, Any]:
        return {"search_calls": self.calls, "max_search_calls": MAX_PROVIDER_CALLS}


class MockQuickScoutProvider:
    """Deterministic response queue for tests and explicitly enabled previews.

    With two responses, the first always answers the open-web search and the
    second the official-site search or follow-up, whichever thread starts first.
    """

    def __init__(self, responses: list[Any]):
        self.responses = deque(responses)
        self.calls = 0
        self._expected = len(self.responses)
        self._lock = threading.Lock()

    def search(self, query: str, *, timeout: int, domains: list[str] | None = None) -> list[dict] | None:
        with self._lock:
            if self.calls >= MAX_PROVIDER_CALLS:
                raise RuntimeError("search_call_limit")
            self.calls += 1
            if not self.responses or (domains and self._expected < 2):
                return []
            response = self.responses.pop() if domains else self.responses.popleft()
        if isinstance(response, Exception):
            raise response
        return response

    def usage_report(self) -> Mapping[str, Any]:
        return {"search_calls": self.calls, "max_search_calls": MAX_PROVIDER_CALLS, "mocked": True}


def _validated_request(payload: Mapping[str, Any]) -> tuple[str, list[dict[str, str]]]:
    if not isinstance(payload, Mapping):
        raise QuickScoutContractError("Request must be an object", field="$", category="type_mismatch")
    unknown = sorted(set(payload) - {"message", "conversation"})
    if unknown:
        raise QuickScoutContractError(
            "Request contains unsupported fields", field=unknown[0], category="unsupported_field",
        )
    message = payload.get("message")
    if not isinstance(message, str):
        raise QuickScoutContractError("message must be text", field="message", category="type_mismatch")
    message = message.strip()
    if not message:
        raise QuickScoutContractError("message must not be empty", field="message", category="missing_value")
    if len(message) > MAX_MESSAGE_CHARS:
        raise QuickScoutContractError("message is too long", field="message", category="limit_exceeded")
    conversation = payload.get("conversation", [])
    if not isinstance(conversation, list):
        raise QuickScoutContractError(
            "conversation must be an array", field="conversation", category="type_mismatch",
        )
    if len(conversation) > MAX_CONVERSATION_TURNS:
        raise QuickScoutContractError(
            "conversation has too many turns", field="conversation", category="limit_exceeded",
        )
    validated = []
    total = len(message)
    for index, turn in enumerate(conversation):
        if not isinstance(turn, Mapping) or set(turn) != {"role", "content"}:
            raise QuickScoutContractError(
                "conversation turns require role and content",
                field=f"conversation[{index}]", category="invalid_turn",
            )
        role, content = turn.get("role"), turn.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise QuickScoutContractError(
                "conversation turn is invalid",
                field=f"conversation[{index}]", category="invalid_turn",
            )
        content = content.strip()
        if role == "assistant":
            content = content[-ASSISTANT_TAIL_CHARS:]
        if not content or len(content) > MAX_MESSAGE_CHARS:
            raise QuickScoutContractError(
                "conversation content is empty or too long",
                field=f"conversation[{index}].content", category="limit_exceeded",
            )
        total += len(content)
        validated.append({"role": role, "content": content})
    if total > MAX_CONVERSATION_CHARS:
        raise QuickScoutContractError(
            "conversation context is too long", field="conversation", category="limit_exceeded",
        )
    return message, validated


def _progress(sequence: int, stage: str, status: str, message: str) -> dict[str, Any]:
    return {"sequence": sequence, "stage": stage, "status": status, "message": message}


def _plain(text: str) -> str:
    """The website message is plain text; Markdown is for chat only."""
    text = text.replace(_RESTATE_SENTENCE, " Reply with just that detail.").replace("**", "")
    return re.sub(r"(?m)^- ", "• ", text)


def _log_search(record: Mapping[str, Any]) -> None:
    """One operational line: counts, timings and reasons, never request text."""
    print(json.dumps({"event": "quick_scout_search", **record}, sort_keys=True), flush=True)


def _replay(conversation: list[dict[str, str]], message: str):
    """Rebuild the request from resubmitted turns with the agent's own rules.

    Nothing is stored: the browser sends the turns and this runs no search.
    Returns (request text, reply or None, action) for the newest message.
    """
    pending, earlier, _ = _earlier_turns(conversation)
    text = _strip_mentions(message)
    if pending is None and earlier and not _reply_intent(text):
        text = " ".join([*earlier, text])
    return _route_chat_request(text, pending)


def _earlier_turns(conversation: list[dict[str, str]]):
    """(open request by the rules, details without one, the founder's messages about this request)."""
    pending, earlier, said = None, [], []
    for index, turn in enumerate(conversation):
        if turn["role"] != "user":
            continue
        text = _strip_mentions(turn["content"])
        request, reply, action = _route_chat_request(text, pending)
        said.append(text)
        if (action == "drop" and reply is not None) or (pending is None and _reply_intent(text)):
            pending, earlier, said = None, [], []  # Cancelled or finished.
        elif action == "save" or reply is None:
            answer = next((item["content"] for item in conversation[index + 1:index + 2] if item["role"] == "assistant"), "")
            ask = "details" if action == "save" else (
                _followup_question(answer) or ("refine" if _has_stage_or_revenue(request) else "stage"))
            pending = {"text": request, "ask": ask}
        elif pending is None and not _reply_intent(text) and guidance_reply(text) is None:
            earlier.append(text)  # A lone detail that only makes sense with the next turn.
    return pending, earlier, said


def _read(conversation: list[dict[str, str]], message: str, reader, notes: list[str]):
    """The same reading as in chat, from the turns the browser resubmitted. None means use the rules."""
    pending, _, said = _earlier_turns(conversation)
    text = _strip_mentions(message)
    asked = next((turn["content"] for turn in reversed(conversation) if turn["role"] == "assistant"), "")
    guess = re.search(r"did you mean ([^?\n]{2,40})\? Reply", asked) if said else None
    state = {**(pending or {}), "guess": guess.group(1)} if guess else pending
    if _rules_first(text, state):
        return None
    known = _empty_facts()
    if pending:
        known["ruled_out"] = _facts_from_rules(pending["text"])["ruled_out"]  # A refusal is never lost.
    if guess:
        # "Yes" settles the place; everything else still comes from the messages.
        text = text if not re.fullmatch(r"\W*(?:yes|yeah|yep|ok|correct|right)\W*", text, re.I) else f"I mean {guess.group(1)}"
    return _understand(text, [*said, text], known, asked[-300:], "", reader, notes, True)


def _public_lead(lead: Mapping[str, Any]) -> dict[str, Any]:
    """Keep every v1 field and add funding type and uncertainty for display."""
    public = {key: value for key, value in lead.items() if key != "requested_types"}
    public["title"] = _clean_text(lead.get("title"), 140) or str(lead.get("title") or "")
    public["funding_types"] = list(lead.get("funding_types", []))
    label = _funding_type_text(lead)
    public["funding_type_label"] = label.replace("stated in the source", "from my checked list") if public.pop("checked", False) else label
    public["uncertainties"] = list(lead.get("uncertainties", []))
    return public


def _checked_lead(row, query: str, geography: str) -> dict[str, Any]:
    """One entry from the agent's checked funder list, in the website's lead format."""
    name, url, kinds, places, _, _, _, _, offer, note = row
    note = _current_note(note)
    why = re.search(r"\*\*Why it fits:\*\* (.+)", _matches_text([row], query, geography))
    closed = note.startswith("Closed now")
    return {
        "title": name, "url": url, "funder": name, "named_signal": name,
        "source_type": "official_candidate", "source_authority": "provider_owned_likely",
        "availability": "closed" if closed else "unknown",
        "relevance_score": 100,
        "relevance_summary": f"{offer} {why.group(1) if why else ''}".strip(),
        "evidence_notes": [
            *([f"Status — {note}"] if note else []),
            f"Geographic fit — {places}.",
            f"Checked — From my funder list, last checked {_FUNDERS_CHECKED}. Confirm the terms before you apply.",
        ],
        "funding_types": [kind for kind in kinds.split() if kind in _INSTRUMENTS],
        "uncertainties": [],
        "checked": True,  # Only for the label; not part of the response.
    }


def _ranked_groups(results) -> dict[str, list]:
    """The chat agent's order in the website's groups: funders' own pages, other sites, then closed calls."""
    shown = results["top"] + results["more"]
    return {
        "candidates": [item["lead"] for item in shown if item["official"]],
        "research_pointers": [item["lead"] for item in shown if not item["official"]],
        "monitoring_leads": [item["lead"] for item in results["closed"]],
    }


def _add_matches(rows, named: bool, assessment: dict[str, Any], query: str, geography: str) -> None:
    """Put checked funders first, then only live leads that add to them."""
    known = {_bare_host(row[1]) for row in rows}
    for group in ("candidates", "monitoring_leads", "research_pointers"):
        assessment[group] = [lead for lead in assessment.get(group, []) if _bare_host(lead["url"]) not in known]
    if len(rows) > 1 or named:
        assessment.update(_only_useful_leads(assessment, 2 if named else 3))
    leads = [_checked_lead(row, query, geography) for row in rows]
    assessment["candidates"] = [lead for lead in leads if lead["availability"] != "closed"] + assessment["candidates"]
    assessment["monitoring_leads"] = [lead for lead in leads if lead["availability"] == "closed"] + assessment["monitoring_leads"]


class QuickScoutService:
    def __init__(self, provider: SearchProvider, *, log: Callable[[Mapping[str, Any]], None] = _log_search, reader=None):
        self.provider = provider
        self.log = log
        self.reader = reader  # None reads messages with the rules alone.

    def execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        message, conversation = _validated_request(payload)
        user_context = [turn["content"] for turn in conversation if turn["role"] == "user"]
        events = [_progress(1, "accepted", "completed", "Quick Scout request accepted.")]
        context = {
            "accepted_user_turns": len(user_context) + 1,
            "client_must_resubmit_context": True,
        }

        reader_notes: list[str] = []
        facts = None
        understood = _read(conversation, message, self.reader, reader_notes) if self.reader else None
        if understood:
            request_text, reply, action, facts, _ = understood
        else:
            request_text, reply, action = _replay(conversation, message)
        if reader_notes:
            self.log({"outcome": "read", "used": bool(understood), "diagnostics": reader_notes})
        if reply is not None:
            if action == "drop" or guidance_reply(request_text) is not None:
                events.append(_progress(2, "guidance", "completed", "Practical guidance prepared without search."))
                return self._response("completed", "guidance", reply, events, context, {})
            events.append(_progress(2, "clarification", "required", "More founder context is required."))
            return self._response("needs_clarification", "clarification", reply, events, context, {})

        intent = _facts_intent(facts) if facts else _funding_intent(request_text)
        exclusions = tuple(sorted(intent["exclusions"])) if facts else _effective_exclusions(request_text)
        geography = facts["place"] if facts else requested_geography(request_text)
        query, _ = _bounded_search_query(
            _current_wording(request_text, _left_out(intent)), exclusions, geography)
        context["requested_funding_types"] = sorted(intent["types"])
        context["strict_funding_types"] = intent["strict"]
        events.append(_progress(2, "discovery", "running", "Searching bounded funding sources."))
        diagnostics: list[str] = []
        assessment: dict[str, Any] = {}
        found: list[Any] = []
        search_started = time.monotonic()
        # The same checked list the chat agent uses; it needs no search.
        named = _named_funder(query)
        matches = [named] if named else _funder_matches(query, geography, intent)
        intro = (
            f"{'This funder is' if len(matches) == 1 else f'The first {len(matches)} funders are'} from my checked list, "
            f"last checked {_FUNDERS_CHECKED}. Confirm the terms before you apply."
        ) if matches else ""
        looking = f"Looking for: {_facts_line(facts)}\n\n" if facts else ""

        def combine():
            """Checked funders and live finds in the same order as in chat."""
            nonlocal intro
            if named:
                _add_matches(matches, True, assessment, query, geography)
                return
            if len(matches) > 1:
                assessment.update(_only_useful_leads(assessment, 5))
            results = _rank(matches, assessment, query, geography, intent)
            for item in (item for group in results.values() for item in group if item["checked"]):
                item["lead"] = _checked_lead(item["row"], query, geography)
            assessment.update(_ranked_groups(results))
            if matches:
                shown = sum(item["checked"] for item in results["top"] + results["more"])
                intro = (f"{shown} of these {'is' if shown == 1 else 'are'} from my checked list, last checked {_FUNDERS_CHECKED}. "
                         "The best fit comes first. Confirm the terms before you apply.")

        def search(search_text: str, *, timeout: int, domains: list[str] | None = None):
            started = time.monotonic()
            results = self.provider.search(
                search_text, timeout=timeout, **({"domains": domains} if domains else {}))
            diagnostics.append(
                f"search completed elapsed={time.monotonic() - started:.2f}s"
            )
            found.extend(results or [])
            return results

        try:
            text = _run_search_pipeline(
                query, search, diagnostics=diagnostics, card_results=assessment,
                exclusions=exclusions, geography=geography, intent=intent, brief=True,
            )
        except (requests.RequestException, RuntimeError, ValueError, TypeError) as exc:
            self.log({"outcome": "failed", "error": type(exc).__name__, "matched": len(matches), "diagnostics": diagnostics})
            if matches:
                # The checked list doesn't depend on the web, so the founder still gets an answer.
                combine()
                events.append(_progress(3, "completed", "partial", "Returned checked funders; the live search did not finish."))
                return self._response(
                    "partial", "funding_results",
                    looking + intro + "\n\nThe live search didn't finish, so I couldn't look for newer calls this time.",
                    events, context, assessment, failure={"code": "followup_unavailable"},
                )
            events.append(_progress(3, "discovery", "failed", "Search failed safely; no opportunities were verified."))
            return self._response(
                "failed", "error",
                "Funding Scout: Live search is temporarily unavailable. No opportunities were verified.",
                events, context, {}, failure={"code": "search_unavailable"},
            )

        partial = any("follow-up unavailable" in diagnostic for diagnostic in diagnostics)
        # The same measured line as in chat, in plain text. Counted before checked funders are added.
        work = _work_done(found, assessment, search_started, False).replace("*", "").replace("🔎 ", "")
        if matches or facts:
            combine()
        if matches:
            text = text.replace("I didn't find a useful source in this search.", "The live search found nothing reliable to add.")
            text = text.replace(" That does not mean no suitable funding exists.", "")
            text = text.replace("\nI could not confirm a current funding opportunity from these sources.", "")
            work = f"{work} {intro}"
        # One opening paragraph: the website shows the first paragraph as its summary.
        text = f"{looking.strip().rstrip('.') + '. ' if looking else ''}{work}\n\n{text}"
        result_count = sum(len(assessment.get(key, [])) for key in (
            "candidates", "monitoring_leads", "research_pointers"
        ))
        result_kind = "funding_results" if result_count else "empty"
        self.log({"outcome": result_kind, "shown": result_count, "matched": len(matches), "partial": partial, "diagnostics": diagnostics})
        events.append(_progress(
            3, "completed", "partial" if partial else "completed",
            "Returned bounded sources with uncertainty preserved." if result_count
            else "No usable sources survived the bounded search.",
        ))
        return self._response(
            "partial" if partial else "completed", result_kind, text, events,
            context, assessment,
            failure={"code": "followup_unavailable"} if partial else None,
        )

    def _response(
        self, status: str, result_kind: str, message: str, progress: list[dict[str, Any]],
        context: dict[str, Any], results: Mapping[str, Any], failure: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_results = {
            key: [_public_lead(lead) for lead in results.get(key, [])]
            for key in ("candidates", "monitoring_leads", "research_pointers")
        }
        return {
            "schema_version": API_SCHEMA_VERSION,
            "status": status,
            "result_kind": result_kind,
            "message": _plain(message),
            "progress": progress,
            "results": normalized_results,
            "next_steps": [
                "Find or confirm the official provider page for any lead you want to pursue.",
                "Check the live funding window and mandatory requirements against your business before applying.",
            ] if result_kind == "funding_results" else [],
            "context": context,
            "failure": dict(failure) if failure else None,
            "usage": dict(self.provider.usage_report()),
        }


ProviderFactory = Callable[[], SearchProvider]


class QuickScoutApiAdapter:
    """Apply transport-independent validation, limiting and service execution."""

    def __init__(self, provider_factory: ProviderFactory, *, rate_limiter: RateLimiter | None = None, reader=None):
        self.reader = reader
        self.provider_factory = provider_factory
        self.rate_limiter = rate_limiter

    def execute(self, payload: Mapping[str, Any], *, client_key: str = "anonymous") -> dict[str, Any]:
        if self.rate_limiter is not None and not self.rate_limiter.allow(client_key):
            return {
                "schema_version": API_SCHEMA_VERSION,
                "status": "failed",
                "result_kind": "error",
                "message": "Too many requests. Please wait before trying again.",
                "progress": [_progress(1, "rate_limit", "failed", "Request limit reached.")],
                "results": {"candidates": [], "monitoring_leads": [], "research_pointers": []},
                "next_steps": [], "context": {"client_must_resubmit_context": True},
                "failure": {"code": "rate_limited"},
                "usage": {"search_calls": 0, "max_search_calls": MAX_PROVIDER_CALLS},
            }
        try:
            return QuickScoutService(self.provider_factory(), reader=self.reader).execute(payload)
        except QuickScoutContractError as exc:
            return {
                "schema_version": API_SCHEMA_VERSION,
                "status": "failed",
                "result_kind": "error",
                "message": "The request could not be processed.",
                "progress": [_progress(1, "validation", "failed", "Request validation failed.")],
                "results": {"candidates": [], "monitoring_leads": [], "research_pointers": []},
                "next_steps": [], "context": {"client_must_resubmit_context": True},
                "failure": {
                    "code": "invalid_request", "field": exc.field,
                    "category": exc.category,
                },
                "usage": {"search_calls": 0, "max_search_calls": MAX_PROVIDER_CALLS},
            }
