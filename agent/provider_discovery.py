"""Profile-grounded discovery and unverified provider-signal extraction.

Retrieved names and links are research pointers only. They never establish
source authority, current availability, eligibility, or a funding offer.
"""
from __future__ import annotations

from decimal import Decimal
import re
from urllib.parse import urlsplit

from research_contracts import FounderProfile
from source_quality import clean_candidate_url


_DISCOVERY_INTENTS = {
    "grant": ("specific_call_discovery", "grant programme current call official eligibility"),
    "equity": ("named_provider_discovery", "investor investment thesis stage portfolio contact"),
    "debt": ("financing_product_discovery", "growth finance lending product borrower criteria"),
    "asset_finance": ("financing_product_discovery", "asset finance product borrower criteria"),
    "project_finance": ("named_provider_discovery", "project finance provider mandate criteria"),
    "guarantee": ("facility_discovery", "credit guarantee facility official eligibility"),
    "blended_finance": ("facility_discovery", "blended finance facility financing window"),
    "catalytic_capital": ("named_provider_discovery", "catalytic capital investor mandate contact"),
    "advisory": ("specific_call_discovery", "investment readiness programme official eligibility"),
    "in_kind": ("specific_call_discovery", "in-kind support programme official eligibility"),
    "other": ("named_provider_discovery", "capital provider mandate engagement"),
}


def _money_text(value: Decimal) -> str:
    return format(value, "f").rstrip("0").rstrip(".") if value != value.to_integral() else str(int(value))


def search_intent_for(instrument: str) -> str:
    return _DISCOVERY_INTENTS.get(instrument, _DISCOVERY_INTENTS["other"])[0]


def compile_lane_query(profile: FounderProfile, instrument: str, base_query: str = "") -> str:
    """Compile a bounded query from supplied facts; absent constraints stay absent."""
    supplied = " ".join(base_query.split())
    # Remove only explicit assumptions that contradict unknown profile fields.
    if profile.constraints.collateral_available is None:
        supplied = re.sub(r"\b(?:no|without) collateral\b", "", supplied, flags=re.I)
    if profile.constraints.repayment_capacity is None:
        supplied = re.sub(r"\brepayment capacity (?:confirmed|available|strong)\b", "", supplied, flags=re.I)
    if profile.constraints.annual_revenue is None:
        supplied = re.sub(r"\b(?:revenue[- ]based|annual revenue \S+(?: \S+)?)\b", "", supplied, flags=re.I)
    # Put founder facts and instrument intent first so a long model query cannot
    # consume the 240-character search boundary before those facts are included.
    parts = [
        " ".join(profile.operating_countries)[:40], profile.sector[:60], profile.stage[:40],
        _DISCOVERY_INTENTS.get(instrument, _DISCOVERY_INTENTS["other"])[1],
    ]
    if profile.funding_target:
        parts.append(f"{profile.funding_target.currency} {_money_text(profile.funding_target.value)}")
    if profile.funding_use.strip():
        parts.append(profile.funding_use.strip())
    constraints = profile.constraints
    if constraints.annual_revenue:
        parts.append(
            f"annual revenue {constraints.annual_revenue.currency} "
            f"{_money_text(constraints.annual_revenue.value)}"
        )
    if constraints.matching_funds:
        parts.append(
            f"matching funds {constraints.matching_funds.currency} "
            f"{_money_text(constraints.matching_funds.value)}"
        )
    if constraints.repayment_capacity:
        parts.append(f"repayment capacity {constraints.repayment_capacity}")
    if constraints.collateral_available is True:
        parts.append("collateral available")
    elif constraints.collateral_available is False:
        parts.append("without collateral")
    grounded = " ".join(" ".join(parts).split())[:240]
    remaining = 240 - len(grounded) - 1
    if supplied and remaining > 8 and supplied.casefold() not in grounded.casefold():
        grounded = f"{grounded} {supplied[:remaining]}"
    return grounded


def signal_candidate_score(candidate: dict[str, str]) -> int:
    text = f"{candidate.get('title', '')} {candidate.get('snippet', '')}".casefold()
    score = 0
    if candidate.get("source_type") in {"directory", "secondary_report", "provider_editorial", "unclassified"}:
        score += 4
    else:
        return -10
    if re.search(r"\b(?:investors?|vcs?|funders?|lenders?|financing|fund|programme|program)\b", text):
        score += 3
    if re.search(r"\b(?:direct(?:ory)?|list|top|names?|website|partners?)\b", text):
        score += 2
    if candidate.get("page_role") == "media_or_navigation":
        score -= 10
    return score


def select_signal_candidates(candidates: list[dict[str, str]], limit: int = 2) -> list[dict[str, str]]:
    ranked = sorted(candidates, key=lambda item: (-signal_candidate_score(item), item.get("title", "").casefold()))
    selected: list[dict[str, str]] = []
    lanes: set[str] = set()
    for candidate in ranked:
        if signal_candidate_score(candidate) <= 0:
            continue
        if candidate.get("lane_id") in lanes and len(ranked) > limit:
            continue
        selected.append(candidate)
        lanes.add(candidate.get("lane_id", ""))
        if len(selected) >= limit:
            break
    return selected


def extract_provider_signals(
    text: str, *, parent_url: str, lane_id: str, instrument: str, limit: int = 6,
) -> list[dict[str, str]]:
    """Extract bounded named-provider/direct-link clues from untrusted text."""
    parent_host = (urlsplit(parent_url).hostname or "").casefold()
    signals: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in re.finditer(r"\[([^\]\n]{2,100})\]\((https://[^)\s]+)\)", text):
        url = clean_candidate_url(match.group(2))
        host = (urlsplit(url).hostname or "").casefold() if url else ""
        if not url or host == parent_host or host.endswith("." + parent_host):
            continue
        if host in {"facebook.com", "linkedin.com", "x.com", "twitter.com", "youtube.com"}:
            continue
        name = " ".join(match.group(1).split())
        name = re.sub(r"\s+(?:official )?website$", "", name, flags=re.I).strip()
        if name.casefold() in {"website", "official site", "learn more", "visit"} or not name:
            name = host.removeprefix("www.").split(".")[0].replace("-", " ").title()
        key = (name.casefold(), url)
        if key in seen:
            continue
        seen.add(key)
        signals.append({
            "name": name[:100], "url": url, "lane_id": lane_id, "instrument": instrument,
            "signal_type": "direct_link", "parent_url": parent_url,
        })
        if len(signals) >= limit:
            return signals
    patterns = (
        r"(?:source|provided by|partner(?:ed)? with)\s*[:\-]\s*"
        r"([A-Z][A-Za-z0-9&.' -]{1,60}?(?:Fund|Foundation|Capital|Ventures|Bank|Finance))\b",
        r"\b([A-Z][A-Za-z0-9&.' -]{2,60}\s+(?:Fund|Foundation|Capital|Ventures|Bank|Finance|Programme|Program|Facility|Project))\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I if pattern.startswith("(?:source") else 0):
            name = " ".join(match.group(1).split()).strip(" .,-")
            key = (name.casefold(), "")
            if len(name) < 3 or key in seen:
                continue
            seen.add(key)
            signals.append({
                "name": name[:100], "url": "", "lane_id": lane_id, "instrument": instrument,
                "signal_type": "named_mention", "parent_url": parent_url,
            })
            if len(signals) >= limit:
                return signals
    return signals


def build_followup_query(signal: dict[str, str], profile: FounderProfile) -> str:
    name = " ".join(signal.get("name", "").split())[:100]
    instrument = signal.get("instrument", "other")
    terms = _DISCOVERY_INTENTS.get(instrument, _DISCOVERY_INTENTS["other"])[1]
    parts = []
    url = signal.get("url", "")
    host = (urlsplit(url).hostname or "").casefold() if url else ""
    if host:
        parts.append(f"site:{host}")
    if name:
        parts.append(f'"{name}"')
    parts.extend((profile.sector, profile.stage, terms, "official"))
    return " ".join(" ".join(parts).split())[:240]
