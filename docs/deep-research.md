# Deep Research (in development, not released)

Deep Research is the slower, evidence-first path: it takes a structured founder profile and builds a cited funding brief. It is tested offline with mocked providers only. It is not connected to the ASI:One agent or the website, and the website's Deep Research demo is simulated.

## How it works

1. **Plan:** ASI:One proposes up to four research lanes, each for one kind of capital. If the plan is unusable, a fixed plan is built from the founder's stated preferences, with no extra model call.
2. **Search:** Tavily runs one search per lane, then at most two follow-ups aimed at official sources.
3. **Read:** up to six sources are extracted. Retrieved text is treated as evidence, never as instructions.
4. **Check:** every claim needs an exact quote and a source. Unsupported claims are rejected, and claims from secondary sources cannot become funding leads.
5. **Brief:** leads, research pointers, strategy and next steps. Formal eligibility is kept separate from strategic fit, and original currencies are kept.

A run is limited to 3 model calls, 6 searches, 3 extraction requests and 255 seconds. If a step fails, the brief says so and keeps what was found.

## Code

| File | Role |
| --- | --- |
| `agent/research_engine.py` | Runs the steps and enforces the limits |
| `agent/research_contracts.py` | Founder, plan, evidence, claim and brief types |
| `agent/provider_adapters.py` | ASI:One and Tavily HTTP adapters |
| `agent/research_api.py` | Profile in, JSON result out; no server or job storage |
| `agent/research_cli.py` | Local runner; refuses live calls without `--confirm-live` |

## What the tests do and don't show

The offline tests show that limits, quote checks, failure handling and partial results work as designed. They use synthetic and shortened fixtures, so they say nothing about live research quality, cost or speed.
