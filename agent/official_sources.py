"""Bounded official-page evidence retrieval using Tavily Extract.

Safety: only caller-approved HTTPS funder domains, exact-host matching, and
returned URL checks. 'Official' ownership is NOT established by this code;
caller must have independently reviewed the funder domain. No eligibility or
currently-open inference from a retrieved web page.
"""
from __future__ import annotations

from datetime import date
from urllib.parse import urlsplit
import os
import re
import requests


def _approved_url(raw: str, approved_host: str) -> bool:
    try:
        parsed = urlsplit(raw)
        return (parsed.scheme == "https" and parsed.hostname == approved_host
                and parsed.port in (None, 443)
                and parsed.username is None and parsed.password is None
                and parsed.fragment == "")
    except (ValueError, AttributeError):
        return False


def _status_evidence(text: str) -> str:
    """Strongly worded English assertions only; ambiguous page content stays unknown."""
    t = " ".join(text.lower().split())
    opened = bool(re.search(r"\b(?:applications?|call for proposals) (?:are|is) (?:now )?open\b", t))
    closed = bool(re.search(r"\b(?:applications?|call for proposals) (?:are|is) (?:now )?closed\b", t))
    if opened and closed:
        return "conflicting"
    if opened:
        return "page_says_open_not_confirmed"
    if closed:
        return "page_says_closed_not_confirmed"
    return "unknown"


def _dates_mentioned(text: str) -> list[str]:
    """Preserve visible ISO dates as evidence, not necessarily deadlines."""
    dates = []
    for candidate in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            date.fromisoformat(candidate)
        except ValueError:
            continue
        if candidate not in dates:
            dates.append(candidate)
    return dates[:8]


def extract_official_evidence(
    page_urls: list[str], *, official_host: str, domain_confirmed_by_human: bool,
    post=None,
) -> dict:
    """Retrieve at most two preselected official pages, never unbounded crawling."""
    host = official_host.strip().lower().rstrip(".")
    if not domain_confirmed_by_human or not host or "." not in host:
        return {"status": "needs_official_domain_review", "pages": []}
    if not (1 <= len(page_urls) <= 2):
        return {"status": "invalid_page_count", "pages": []}
    if any(not _approved_url(url, host) for url in page_urls):
        return {"status": "unapproved_url", "pages": []}
    secret = os.getenv("TAVILY_API_KEY")
    if not secret:
        return {"status": "configuration_error", "pages": []}

    try:
        response = (post or requests.post)(
            "https://api.tavily.com/extract",
            headers={"Authorization": "Bearer " + secret},
            json={"urls": page_urls, "extract_depth": "basic"},
            timeout=8,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data.get("results"), list):
            return {"status": "source_error", "pages": []}
        permitted = set(page_urls)
        pages = []
        for item in data["results"]:
            if not isinstance(item, dict):
                continue
            returned = item.get("url")
            if returned not in permitted or not _approved_url(returned, host):
                continue
            raw = item.get("raw_content")
            if not isinstance(raw, str) or not raw.strip():
                continue
            content = raw[:15000]
            pages.append({
                "url": returned,
                "source_type": "human_attested_official_domain",
                "excerpt": content[:600],
                "application_language": _status_evidence(content),
                "mentioned_iso_dates": _dates_mentioned(content),
                "retrieved_text_available": True,
            })
        if not pages:
            return {"status": "no_official_page_text", "pages": []}
        statuses = {p["application_language"] for p in pages}
        conflict = ("conflicting" in statuses or
                    {"page_says_open_not_confirmed", "page_says_closed_not_confirmed"} <= statuses)
        return {
            "status": "conflicting_official_evidence" if conflict else "official_text_retrieved",
            "pages": pages,
            "application_status": "unverified",
            "deadline": None,
            "eligibility": "unknown",
            "warning": "Official domain was attested by a person, not independently authenticated. "
                       "Page claims and dates require contextual review; no open call, deadline or eligibility confirmed.",
        }
    except (requests.RequestException, ValueError, TypeError):
        return {"status": "source_error", "pages": []}
