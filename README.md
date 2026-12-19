# Funding Scout

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

**Your AI funding associate for businesses in Africa.** Describe your business in your own words, and Funding Scout finds grants, loans and equity that fit, shows what looks open or closed, and tells you what to do next.

- **Use it:** [@funding-scout on ASI:One](https://asi1.ai/ai/agent1q0dkqfscl3py65dultm7vxhsv0a3cxg4fgmkjaef5c0gn9urlk5ajyg3xxa)
- **Agent profile:** [Agentverse](https://agentverse.ai/agents/details/agent1q0dkqfscl3py65dultm7vxhsv0a3cxg4fgmkjaef5c0gn9urlk5ajyg3xxa/profile)
- **Agent address:** `agent1q0dkqfscl3py65dultm7vxhsv0a3cxg4fgmkjaef5c0gn9urlk5ajyg3xxa`
- **Website:** [fundingscout.lovable.app](https://fundingscout.lovable.app) (a companion; no account needed)
- **How it evolved:** [CHANGELOG.md](CHANGELOG.md)

Built by Ivie Clifford for the Fetch.ai challenge in Merry Shipmas.

## The problem

Founders in Africa need different kinds of capital: grants, loans, working capital, patient capital and equity. The information is scattered, often out of date and mostly about grants, and few small businesses have a fundraising team. Funding Scout does the first pass.

## Try it

- `Help me figure out what funding is right for my business.`
- `I run an agritech business in Kenya and we're already making sales. What funding could help us expand?`
- `Grants only, no equity. I'm building solar cold storage for farmers in Zambia, not selling yet.`
- `Research the official eligibility and deadline for the Tony Elumelu Foundation programme.`

Then refine in the same chat: `@funding-scout actually equity is fine too`.

## How it works

```text
ASI:One chat
  -> Agentverse agent (Fetch.ai Chat Protocol)
  -> ASI:One's model reads the messages
  -> code keeps only facts the founder stated, and asks for what's missing
  -> match against 69 checked funding options (country, stage, sector, kind of capital)
  -> two live Tavily searches: the open web and reviewed funder sites
  -> code checks location, funding type, deadlines and who owns each page
  -> one ranked answer and a result card
```

- **The model reads; it doesn't recommend.** It turns messages into facts. Funders come from the checked list or live pages, never from the model's memory.
- **It keeps working when something fails.** If the model is slow, simpler rules read the message. If search fails, checked matches are still returned.
- **It says what it doesn't know.** Unclear funding types, dates and locations are labelled, and closed calls are listed separately.

| Path | What it is |
| --- | --- |
| `agent/agent_direct_chat.py` | The hosted agent: reading, matching, search, ranking and replies |
| `agent/quick_scout_api.py`, `api/quick-scout.py` | The website's API ([contract](docs/quick-scout-api.md)) |
| `agent/research_*.py` | Deep Research, in development ([overview](docs/deep-research.md)) |
| `evaluation/reader_live_check.py` | 40 conversations that score how well messages are understood |
| `tests/` | Offline tests |

## Evidence

### Live tests

Run on the hosted agent and reported by the builder.

| Check | V5 | V6 |
| --- | --- | --- |
| Original 8 questions | 8 of 8 | 8 of 8 at release |
| 18 harder questions | 14 of 18 | 17 of 18* |

\* Scored on the build just before release. The one miss, a personal scholarship request, was fixed and confirmed live, but the full set was not repeated.

- **Understanding:** on 40 conversations with typos, slang and corrections, ASI:One's `asi1` model understood 38; the rules alone understood 5. This tested the reading step with the real model, not full replies.
- **Speed:** timed V6 test replies took about 7 to 11 seconds.

Each score is from one run, and live search changes daily, so these are not guarantees.

### Offline tests

621 automated tests use mocked models and searches, and invented web pages. They show that the code behaves as designed. They do not show that live funding results are good.

## Known limitations

- Results are leads to check, not confirmed eligibility. Founders should confirm terms with the funder.
- The checked list was last reviewed on December 18, 2026, and needs regular rechecking. A few entries rest on older or third-party pages, and say so.
- The checked list covers Africa only. Elsewhere, results come from live search alone.
- Results from other websites can be thin, and some official pages are missed.
- Requests only for prizes or pitch competitions rely on live search, so results can be thinner.
- The same message can be read slightly differently between runs.
- Deep Research and the website's interactive demos are simulated.

## Privacy

- Messages go to ASI:One's model to be understood, and a short search query goes to Tavily. Each has its own retention policy.
- When the agent asks for a missing detail, it saves the unfinished request and uses it for at most 10 minutes. If the founder leaves, a copy can stay in storage, unused, until a later message clears it.
- Usage counts use one-way hashes. Logs leave out message text.

## Run it

Needs Python 3.11.

```bash
python -m venv .venv && . .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python evaluation/reader_live_check.py --rules   # free; without --rules it uses a paid ASI:One key
```

The tests need no keys and make no outside calls. To run your own agent:

1. Create a hosted agent on [Agentverse](https://agentverse.ai).
2. Run `python tools/build_hosted.py hosted_agent.py` and paste the result into its editor.
3. Add `TAVILY_API_KEY` and `ASI1_API_KEY` as secrets, then start it.

`.env.example` lists every setting.

## About this repository

This is a public snapshot of V6. The full development history is kept in a private repository. The agent code matches the release apart from code comments and the removal of an unused list of funder names for an experiment that is switched off.

© 2026 Ivie Clifford. All rights reserved. The code is shared for review; no open-source license is granted.
