# Quick Scout website API contract

**Status:** live behind the [Funding Scout website](https://fundingscout.lovable.app). The website currently
runs the V5 matching rules. AI reading, described at the end, is built and tested offline but is not switched on there.

## Boundary and architecture

`agent/quick_scout_api.py` is the transport-neutral service. It reuses the same
intent routing, clarification, query construction, two-search orchestration,
source triage, exclusions, availability and evidence formatting as the hosted
ASI:One agent. `api/quick-scout.py` is a thin Vercel Python Function
adapter for `POST /api/quick-scout`.

The function is stateless. The browser sends prior conversation turns on each
request; only prior `user` turns are used as founder context. This supports a
clarification followed by a sufficiently specific request without claiming
persistent memory or selecting durable storage. The response explicitly says
that the client must resubmit context.

The Deep Research `ResearchApiAdapter` and engine are unchanged. Quick Scout is
the bounded synchronous website path; it is not a replacement for Deep Research.

## Request

```json
{
  "message": "We are early-revenue and want grants only.",
  "conversation": [
    {"role": "user", "content": "Find funding for my agritech business in Kenya."},
    {"role": "assistant", "content": "Please add your stage and funding preference."}
  ]
}
```

- `message` is required, non-empty text, maximum 2,000 characters.
- `conversation` is optional and accepts at most 12 exact `{role, content}`
  objects, oldest first. Roles are `user` or `assistant`. User turns are at most
  2,000 characters. Assistant turns are clipped to their last 800 characters,
  because only the closing question is used. The combined text is at most 6,000
  characters and the body 16 KB, so clients should clip assistant turns too.
- Unknown fields fail closed. Clients cannot choose live versus mocked providers,
  alter search depth, increase result counts or supply credentials.

See `examples/quick-scout-api-request.json`.

## Response

Every service response uses `funding-scout.quick-scout.v1` and contains:

- `status`: `completed`, `needs_clarification`, `partial` or `failed`;
- `result_kind`: `guidance`, `clarification`, `funding_results`, `empty` or
  `error`;
- `message`: plain text. With results it is a short summary and any follow-up
  question; the leads themselves are only in `results`;
- `progress`: ordered accepted/discovery/completion or failure events;
- `results.candidates`: potential provider-owned application, programme,
  product or mandate pages, never verified eligibility;
- `results.monitoring_leads`: explicitly closed, past-deadline or explicitly
  upcoming cycles whose application route may not exist yet;
- `results.research_pointers`: editorial, intermediary, directory or other
  discovery signals that are not application destinations;
- `next_steps` (empty unless there are results), `context`, `failure` and bounded
  `usage`.

Each structured source retains its URL, source role, source-authority likelihood,
availability and source-attributed evidence excerpts. `relevance_score` and
`relevance_summary` are backward-compatible additive fields for UI explanation;
they do not verify authority, availability or eligibility. Source authority,
retrieval relevance and current availability remain separate. There is no forced
minimum result count. Clients must render leads from `results`, and should not
replace the structured uncertainty with a stronger claim.

`availability` is `potentially_actionable`, `upcoming`, `closed` or `unknown`.
`upcoming` requires explicit source wording and does not imply a future date,
recurring cycle or application link.

Representative frontend fixtures:

- `examples/quick-scout-api-clarification-response.json`
- `examples/quick-scout-api-results-response.json`
- `examples/quick-scout-api-partial-response.json`

### Funding intent and evidence (additive to v1)

Earlier user turns are replayed through the agent's conversation rules, so "loans
are fine too" or "grants only" updates the request. Nothing is stored. Each lead
also carries:

- `funding_types`: types the source states, from `grant`, `loan`, `equity`,
  `guarantee`, `competition`, `accelerator`, `advisory`; empty if not confirmed;
- `funding_type_label`: the same as ready-to-display text;
- `uncertainties`: short reasons; empty means none were found. Uncertain leads
  appear in `research_pointers` or `monitoring_leads`, never in `candidates`.

After a search, `context` also carries `requested_funding_types` and
`strict_funding_types`. Leads of other types are left out, and fewer or no leads
is a valid result. All v1 fields and values are unchanged; clients should ignore
fields they do not know. `message` is plain text without Markdown emphasis. AI
discovery is not used by this endpoint.

### What counts as a lead

A page is a lead only if its title names a programme or its text states that
funder's own offer. Lists and archives are never leads; a programme they name may
be used for the single follow-up search. Credit for customers buying a product is
not business funding. Past transactions are returned as uncertain research.

For African countries the two searches run at the same time: one covers the open
web and one covers a reviewed list of funder sites. Leads from a reviewed funder's
own site also carry an optional `funder` name. Their other uncertainties still apply.

Checked funders that match the founder come first in `candidates` (or `monitoring_leads`
when closed), from the same list the chat agent uses. Their `funding_type_label` says
"from my checked list" and `evidence_notes` give the date checked. If both live searches
fail, they are still returned with `status: partial`.

Each search writes one JSON log line with counts, timings and rejection reasons.
It holds no request text, country, source title or URL.

## Failure behavior

- Generic requests return `needs_clarification` without a provider call.
- Preparation and generic eligibility guidance return without unnecessary
  discovery.
- An initial provider failure returns `search_unavailable` and no invented lead.
- A failed reserved follow-up retains valid first-pass pointers and returns
  `partial` / `followup_unavailable`.
- An empty bounded result is successful-but-empty and explains that this does
  not establish that no funding exists.
- Validation and rate-limit failures do not create a provider or expose raw
  exceptions, founder text, credentials or provider responses.

## Provider and cost controls

The live provider is Tavily with the existing Quick Scout settings only:

- `search_depth=basic`
- `max_results=10` candidates inspected per search
- no generated answer or raw page content
- at most two calls per request, each with a short timeout
- at most five displayed results after relevance, authority, availability,
  ranking and programme grouping

`TAVILY_API_KEY` is read only in the server function. Live execution also
requires `QUICK_SCOUT_API_ENABLED=1`; the route otherwise returns
`service_disabled`, preventing an accidental provider call. Setting
`QUICK_SCOUT_MOCK_MODE=1` uses deterministic in-process responses and requires
no credential. A client request cannot enable either mode.

## Security

The adapter checks request size and shape, allows only listed website origins, supports an optional
server-to-server bearer token, caps provider calls per request and sends no-store responses. Visitor
addresses are hashed before they are used as rate-limit keys and are not logged. A shared store enforces
per-visitor and daily limits, and live search is refused if that store isn't set up.
Accounts, saved conversations and background jobs are not implemented. See `.env.example` for settings.

## Reading messages with ASI:One (optional)

With `QUICK_SCOUT_AI_READING=1` and `ASI1_API_KEY` set in Vercel, the founder's resubmitted
messages are sent to ASI:One once per request to extract country, activity, stage and funding
preferences. The key stays on the server. `QUICK_SCOUT_READS_PER_DAY` (default 300) caps calls in
the shared usage store; at the cap, or if the model is slow or fails, the deterministic rules are
used. Logs hold the outcome, time and token counts, never message text.
