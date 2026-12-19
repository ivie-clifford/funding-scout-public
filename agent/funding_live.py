"""Two bounded Tavily queries with conservative source triage.

This module is standard Python and can be tested without uAgents.
No official ownership, application-open state or eligibility inferred.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
import os
import re
import requests

from source_quality import triage_results, format_triage


def make_queries(user_text: str, today: date | None = None) -> tuple[str, str]:
    text = re.sub(r"\s+", " ", user_text).strip()[:180]
    if not text:
        raise ValueError("A company and funding request is required.")
    year = str((today or date.today()).year)
    # Both queries remain specific to the user's stated company and geography.
    broad = (text + " funding grants investors " + year)[:240]
    targeted = (text + " official funder application programme apply " + year)[:240]
    return broad, targeted


def _one_search(query: str, key: str, post) -> list[dict]:
    response = post(
        "https://api.tavily.com/search",
        headers={"Authorization": "Bearer " + key},
        json={
            "query": query,
            "search_depth": "basic",
            "max_results": 5,
            "include_answer": False,
            "include_raw_content": False,
        },
        timeout=7,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("Invalid Tavily results")
    return payload["results"]


def search_with_quality(user_text: str, *, today: date | None = None, post=None) -> str:
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return "Funding Scout: Search is not configured. No funding calls were checked."
    queries = make_queries(user_text, today)
    post = post or requests.post
    batches: list[list[dict]] = [[], []]
    errors = 0
    # Two BASIC calls in parallel: max two provider credits, max seven seconds
    # per HTTP request, with a separate nine-second chat deadline.
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            executor.submit(_one_search, query, key, post): index
            for index, query in enumerate(queries)
        }
        for future in as_completed(futures):
            try:
                batches[futures[future]] = future.result()
            except (requests.RequestException, ValueError, TypeError):
                errors += 1

    if errors == 2:
        return "Funding Scout: Live search is unavailable. No opportunities were verified."
    # Prioritize the targeted results for classification, without claiming
    # that a targeted result is officially authenticated.
    assessment = triage_results(batches[1] + batches[0], max_results=10)
    assessment["candidates"] = assessment["candidates"][:3]
    assessment["research_pointers"] = assessment["research_pointers"][:2]
    result = format_triage(assessment)
    if errors:
        result += "\nOne search route failed; these are partial discovery results."
    return result
