"""Bounded Tavily adapter. Not yet connected to Agentverse deployment."""
from datetime import date
import os
import requests
from funding_core import FounderProfile, search_query, assess_results, format_summary

def search_funding(profile: FounderProfile, *, today: date | None = None, post=None) -> dict:
    today = today or date.today()
    query = search_query(profile, today)
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return {"status": "configuration_error", "message": "Tavily key unavailable; no search performed."}
    try:
        response = (post or requests.post)(
            "https://api.tavily.com/search",
            headers={"Authorization": "Bearer " + key},
            json={"query": query, "search_depth": "basic", "max_results": 3,
                  "include_answer": False, "include_raw_content": False},
            timeout=8,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data.get("results"), list):
            return {"status": "source_error", "message": "Search response invalid; no calls verified."}
        assessment = assess_results(data["results"], today)
        return {"status": assessment["status"], "message": format_summary(assessment),
                "assessment": assessment, "reported_usage": data.get("usage")}
    except (requests.RequestException, ValueError, TypeError):
        return {"status": "source_error", "message": "Search temporarily unavailable; no calls verified."}
