"""Classify funding search hits without claiming official source or open-call status.

This is source triage, not independent funder authentication. It intentionally
keeps research pointers separate from opportunities to verify.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit
import re

# Narrow, transparent indicators. Domain membership is NOT an official-domain
# allowlist. Unknown source types must not be promoted to verified applications.
_DIRECTORY_HOSTS = frozenset({
    "startupmaphub.com", "fundradar.africa", "get-invest.eu",
    "thegrantindex.com", "grantindex.com",
})
_NEWS_HOSTS = frozenset({"haskenews.com.ng", "techcabal.com", "businessday.ng"})
_DIRECTORY_PATHS = ("/directory", "/database", "/funding/mobility/", "/funding/opportunities")
_APPLICATION_PATHS = (
    "/application/", "/applications/", "/apply/", "/grants/",
    "/funding-programme/", "/funding-program/", "/calls/", "/open-calls/",
)
_FINANCING_PATHS = (
    "/loan", "/loans", "/finance", "/financing", "/credit", "/working-capital",
    "/growth-capital", "/investment-product",
)
_MANDATE_PATHS = (
    "/investment-strategy", "/investment-thesis", "/what-we-invest", "/how-we-invest",
    "/investments", "/funds/", "/our-funds", "/what-we-do",
)
_CONTACT_PATHS = ("/contact", "/submit", "/pitch", "/investment-enquiries")
_NEWS_PATHS = ("/news/", "/articles/", "/2026/", "/2025/", "/2024/")
_EDITORIAL_PATHS = ("/blog/", "/post/", "/insights/", "/stories/", "/press/")
_GENERIC_DIRECTORY_PATHS = (
    "-directory/", "/directory/", "/investors/", "/top-vcs", "/top-investors",
    "/investor-list", "/vc-list",
)
_MEDIA_HOSTS = frozenset({"youtube.com", "youtu.be", "vimeo.com"})
_MEANINGFUL_QUERY_KEYS = frozenset({
    "id", "v", "page", "program", "programme", "product", "fund", "call",
    "opportunity", "slug", "article",
})


def _host_matches(host: str, suffixes: frozenset[str]) -> bool:
    return any(host == suffix or host.endswith("." + suffix) for suffix in suffixes)


def clean_candidate_url(raw: str) -> str | None:
    try:
        parts = urlsplit(raw.strip())
        host = (parts.hostname or "").lower()
        if (
            parts.scheme != "https" or "." not in host
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443)
        ):
            return None
        safe_query = sorted(
            (key.casefold(), value[:200])
            for key, value in parse_qsl(parts.query, keep_blank_values=False)
            if key.casefold() in _MEANINGFUL_QUERY_KEYS and value
        )
        query = ("?" + urlencode(safe_query)) if safe_query else ""
        return f"https://{host}{parts.path or '/'}{query}"
    except (ValueError, AttributeError):
        return None


# Backwards-compatible private name for the hosted-candidate test helpers. New
# reusable code should use the public function above.
_clean_candidate_url = clean_candidate_url


def classify_source(title: str, url: str) -> str:
    """Return official_candidate, secondary_report, directory, or unclassified.

    official_candidate only means that the URL *looks like* a funder call/page.
    Domain ownership, application status and eligibility are always unverified.
    """
    host = (urlsplit(url).hostname or "").lower()
    path = urlsplit(url).path.lower()
    title_text = title.casefold()
    if _host_matches(host, _MEDIA_HOSTS):
        return "media_or_navigation"
    if _host_matches(host, _DIRECTORY_HOSTS) or any(
        token in path for token in _DIRECTORY_PATHS
    ) or any(token in path for token in _GENERIC_DIRECTORY_PATHS):
        return "directory"
    if _host_matches(host, _NEWS_HOSTS):
        return "secondary_report"
    if any(token in path for token in _EDITORIAL_PATHS):
        return "provider_editorial"
    if any(
        token in path for token in _NEWS_PATHS
    ):
        return "secondary_report"
    if re.search(r"\b(news|press release|reported|announces)\b", title_text):
        return "secondary_report"
    if re.search(
        r"\b(directory|top \d+|\d+ (?:seed )?vcs|(?:vcs|investors|funders) in |"
        r"list of (?:vcs|investors|funders))\b", title_text,
    ):
        return "directory"
    if any(token in path for token in _APPLICATION_PATHS):
        return "official_candidate"
    if any(token in path for token in _FINANCING_PATHS + _MANDATE_PATHS + _CONTACT_PATHS):
        return "provider_candidate"
    if re.search(
        r"\b(?:investment (?:strategy|thesis|criteria)|financing (?:product|solutions?)|"
        r"loans? for|growth capital|submit (?:a )?(?:pitch|proposal)|investment enquiries)\b",
        title_text,
    ):
        return "provider_candidate"
    return "unclassified"


def classify_page_role(title: str, url: str, snippet: str = "") -> str:
    """Classify what a page appears to do, independently of who owns it."""
    source_type = classify_source(title, url)
    path = urlsplit(url).path.lower()
    text = " ".join((title, snippet)).casefold()
    if source_type == "directory":
        return "directory"
    if source_type == "secondary_report":
        return "news_or_report"
    if source_type == "provider_editorial":
        return "provider_editorial"
    if source_type == "media_or_navigation":
        return "media_or_navigation"
    if any(token in path for token in _APPLICATION_PATHS):
        return "formal_call"
    if any(token in path for token in _FINANCING_PATHS) or re.search(
        r"\b(?:loan|credit|financing product|financing solution|working capital)\b", text
    ):
        return "financing_product"
    if re.search(r"\b(?:fund manager|intermediary|accelerator|catalyst facility|referral partner)\b", text):
        return "intermediary_route"
    if any(token in path for token in _MANDATE_PATHS) or re.search(
        r"\b(?:investment strategy|investment thesis|investment criteria|how we invest|what we invest)\b",
        text,
    ):
        return "provider_mandate"
    if any(token in path for token in _CONTACT_PATHS):
        return "provider_contact"
    return "unknown"


def classify_engagement_mode(title: str, url: str, snippet: str = "") -> str:
    """Describe the apparent route to engage without asserting availability."""
    path = urlsplit(url).path.lower()
    text = " ".join((title, snippet)).casefold()
    if any(token in path for token in _APPLICATION_PATHS):
        return "formal_application"
    if re.search(r"\b(?:rolling|contact us|submit (?:a )?(?:pitch|proposal)|investment enquiries)\b", text):
        return "rolling_contact"
    if re.search(r"\b(?:intermediary|referral|fund manager|partner network|accelerator)\b", text):
        return "intermediary_led"
    return "unknown"


def official_source_likelihood(source_type: str) -> str:
    """Describe page likelihood without making an authority or availability claim."""
    return {
        "official_candidate": "likely",
        "provider_candidate": "possible",
        "unclassified": "unknown",
        "secondary_report": "unlikely",
        "provider_editorial": "possible",
        "directory": "unlikely",
        "media_or_navigation": "unlikely",
    }.get(source_type, "unknown")


def rank_candidates(candidates: list[dict], *, limit: int) -> list[dict]:
    """Prefer application-looking pages while retaining lane diversity."""
    priority = {
        "official_candidate": 0,
        "provider_candidate": 1,
        "unclassified": 2,
        "secondary_report": 3,
        "provider_editorial": 3,
        "directory": 4,
        "media_or_navigation": 5,
    }
    lanes: dict[str, list[dict]] = {}
    lane_order: list[str] = []
    deferred_media = [
        item for item in candidates if item.get("source_type") == "media_or_navigation"
    ]
    for item in candidates:
        if item.get("source_type") == "media_or_navigation":
            continue
        lane_id = str(item.get("lane_id") or "unassigned")
        if lane_id not in lanes:
            lanes[lane_id] = []
            lane_order.append(lane_id)
        lanes[lane_id].append(item)
    for values in lanes.values():
        values.sort(key=lambda item: (
            priority.get(str(item.get("source_type")), 4),
            0 if item.get("discovery_stage") == "followup" else 1,
            str(item.get("title", "")).casefold(),
        ))

    ranked: list[dict] = []
    while len(ranked) < limit and any(lanes.values()):
        lane_order.sort(key=lambda lane: (
            priority.get(str(lanes[lane][0].get("source_type")), 4) if lanes[lane] else 9,
            lane,
        ))
        for lane in lane_order:
            if lanes[lane] and len(ranked) < limit:
                ranked.append(lanes[lane].pop(0))
    # Preserve up to two unique follow-up candidates without disturbing the
    # normal quality/lane order when they are already selected.
    followups = sorted(
        (item for item in candidates if item.get("discovery_stage") == "followup"),
        key=lambda item: (priority.get(str(item.get("source_type")), 5), str(item.get("title", "")).casefold()),
    )[:min(2, limit)]
    selected_urls = {item.get("url") for item in ranked}
    for followup in followups:
        if followup.get("url") in selected_urls:
            continue
        replace_at = next(
            (index for index in range(len(ranked) - 1, -1, -1)
             if ranked[index].get("discovery_stage") != "followup"),
            None,
        )
        if replace_at is not None:
            selected_urls.discard(ranked[replace_at].get("url"))
            ranked[replace_at] = followup
            selected_urls.add(followup.get("url"))
    for item in sorted(deferred_media, key=lambda value: str(value.get("title", "")).casefold()):
        if len(ranked) >= limit:
            break
        ranked.append(item)
    return ranked


def triage_results(results: list[dict], *, max_results: int = 3) -> dict:
    """Preserve provenance and surface uncertainty instead of manufacturing matches."""
    seen = set()
    candidates = []
    pointers = []
    for item in results:
        if not isinstance(item, dict):
            continue
        title = re.sub(r"\s+", " ", str(item.get("title") or "")).strip()[:140]
        url = clean_candidate_url(str(item.get("url") or ""))
        if not title or not url or url in seen:
            continue
        seen.add(url)
        kind = classify_source(title, url)
        lead = {"title": title, "url": url, "source_type": kind}
        if kind == "official_candidate":
            candidates.append(lead)
        else:
            pointers.append(lead)
        if len(candidates) + len(pointers) >= max_results:
            break
    return {"candidates": candidates, "research_pointers": pointers}


def format_triage(assessment: dict) -> str:
    candidates = assessment["candidates"]
    pointers = assessment["research_pointers"]
    if not candidates and not pointers:
        return (
            "Funding Scout: No usable search sources found. Try other company "
            "details or a broader funding type; this does not mean no funding exists."
        )
    lines = ["Funding Scout — source-triage results; no open calls or eligibility verified."]
    if candidates:
        lines.extend(["", "POSSIBLE FUNDER/APPLICATION PAGES (still unverified):"])
        for n, lead in enumerate(candidates, 1):
            lines.extend([f"{n}. {lead['title']}", lead["url"]])
    else:
        lines.extend(["", "No direct application-page candidates found in this search."])
    if pointers:
        lines.extend(["", "RESEARCH POINTERS — NOT FUNDING APPLICATIONS:"])
        for n, lead in enumerate(pointers, 1):
            label = {
                "directory": "Directory",
                "secondary_report": "Secondary report",
                "provider_editorial": "Provider editorial page",
                "media_or_navigation": "Media or navigation page",
                "unclassified": "Unclassified source",
            }[lead["source_type"]]
            lines.extend([f"{n}. [{label}] {lead['title']}", lead["url"]])
    lines.extend([
        "",
        "Next: locate the funder's official application page, check current "
        "window and conditions, then compare mandatory eligibility and preferences.",
        "Exclusions, deadlines, status and formal eligibility have NOT been checked."
    ])
    return "\n".join(lines)
