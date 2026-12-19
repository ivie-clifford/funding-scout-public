"""Conservative v0.1 funding discovery. Search snippets are leads, not verified calls."""
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit, urlunsplit
import re

@dataclass(frozen=True)
class FounderProfile:
    country: str
    sector: str
    stage: str
    funding_type: str
    preferences: str = ""

def search_query(p: FounderProfile, today: date) -> str:
    for field in ("country", "sector", "stage", "funding_type"):
        value = getattr(p, field)
        if len(value.strip()) < 2 or len(value) > 120:
            raise ValueError("Invalid " + field)
    if len(p.preferences) > 240:
        raise ValueError("Preferences exceed 240 characters")
    parts = (p.country, p.sector, p.stage, p.funding_type, p.preferences, "official funding application deadline", str(today.year))
    return " ".join(part for part in parts if part.strip())[:240]

def clean_url(raw: str) -> str | None:
    try:
        u = urlsplit(raw.strip())
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme not in ("http", "https") or "." not in host or u.username or u.password or u.port not in (None, 80, 443):
            return None
        if host in ("localhost", "127.0.0.1", "::1"):
            return None
        path = re.sub(r"/+", "/", u.path).rstrip("/") or "/"
        return urlunsplit((u.scheme.lower(), host, path, "", ""))
    except (ValueError, AttributeError):
        return None

def assess_results(results: list[dict], today: date) -> dict:
    leads = []
    seen = set()
    for item in results:
        url = clean_url(str(item.get("url", "")))
        title = str(item.get("title") or "").strip()[:140]
        if not url or not title or url in seen:
            continue
        seen.add(url)
        leads.append({
            "title": title,
            "source_url": url,
            "excerpt": re.sub(r"\s+", " ", str(item.get("content") or "")).strip()[:280],
            "application_status": "unverified",
            "formal_eligibility": "unknown",
            "strategic_fit": "needs review",
            "mandatory_requirements": [],
            "next_step": "Find the funder's official call, confirm the window, and check all formal requirements.",
        })
        if len(leads) == 3:
            break
    return {
        "checked_on": today.isoformat(),
        "status": "leads_found" if leads else "no_usable_leads",
        "leads": leads,
        "warning": "Search snippets cannot establish an open call, eligibility, deadline, or mandatory requirements.",
    }

def format_summary(assessment: dict) -> str:
    if not assessment["leads"]:
        return "Funding Scout: no usable leads found. Broaden your sector, funding type or geography. Do not assume none exist."
    lines = ["Funding Scout: discovery leads only (not verified open funding)."]
    for n, x in enumerate(assessment["leads"], 1):
        lines.extend([str(n) + ". " + x["title"], x["source_url"], "Status: unverified | Eligibility: unknown | Fit: needs review"])
    lines.append("Next: verify the official application page and assess requirements before pursuing.")
    return "\n".join(lines)
