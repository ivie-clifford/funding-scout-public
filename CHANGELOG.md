# Changelog

How Funding Scout evolved over one week. **Live** means tested on the hosted agent or the public website, with results reported by the builder. **Offline** means automated tests with mocked providers, which check behavior but not the quality of live funding results.

## V6: understands how founders write (December 19, 2026)

- ASI:One reads each message, including typos, corrections and other languages such as French. Code keeps only facts the founder actually stated, and simpler rules take over if the model is slow or unavailable.
- One ranked answer: up to three best matches first, all from checked funders or a funder's own site.
- Lenders lead when the money is for stock or equipment, or when it's a small amount needed soon.
- Closed calls have their own section, and replies are shorter, with details in the card. Both came from tester feedback.
- Personal requests, such as scholarships, are politely declined.

**Live:** 8 of 8 on the original question set. 17 of 18 on a harder set, up from 14 for V5. That set ran on the build just before release; the one miss was fixed and confirmed live, but the full set was not repeated.
**Offline:** 619 tests passed on the release build.

**Later fixes, same day:** programmes for another country no longer appear, "working capital" stays once the founder says it, and lenders with very large minimums rank lower for shops, farms and kitchens. Each was checked live.

**Website:** the same reading, matching and ranking went live later the same day, with search time and counts shown above the results. Four live checks passed: a message full of typos, a French request, a corrected country with grants only, and a plain loan request.

## V5: a checked funder list (December 18, 2026)

- Matches founders against 69 funding options across Africa by country, stage, sector and kind of capital, alongside live search.
- Opens with the official page when a founder asks about a funder by name.
- Drafts application text using only what the founder said.
- The website uses the same funder list and matching.

**Live:** 8 of 8 on the original question set, after runs between 3 and 6 of 8 before the funder list. 14 of 18 on a new, harder set, which showed how often plain rules misread people and led to V6.

## V4: real conversations in ASI:One (December 2026)

- Remembers an unfinished request for up to 10 minutes, so founders can answer one question at a time.
- Respects funding choices such as "grants only" and "no equity" across replies.
- Easier-to-scan results that say what is uncertain.

**Live:** follow-up answers, restarts and changes of funding type worked. Finding official pages was still weak.

## V3: live search fixed on the website (December 16, 2026)

- Fixed a production setting that blocked live search on the published site, reported by a tester.

**Live:** search confirmed working on the public site.

## V2: try it without signing in (December 16, 2026)

- Live funding search on a public website, with no account needed.
- Interactive demos and sample briefs, clearly labelled as illustrative.

## V1: first agent on ASI:One (December 14–15, 2026)

- Asks for missing details, runs at most two live searches, and returns result cards with sources and next steps.
- Separates funders' own pages from articles and directories.

**Live:** between 4 and 6 of 8 across six runs of the original question set.

## In development, not released

- Deep Research: a cited funding brief from a full founder profile. Tested offline only.
