"""Deterministic comparison of a founder profile to *reviewed* funder criteria.

This does not fetch or authenticate official pages. A source-review flag is supplied
by a reviewer; never infer it from search snippets. All-match is provisional because
unknown eligibility conditions can still exist.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from funding_core import FounderProfile


@dataclass(frozen=True)
class BusinessProfile:
    """Editable in memory; no persistence or account system in v0.1."""

    discovery: FounderProfile
    registered_country: str = ""
    operating_countries: tuple[str, ...] = ()
    annual_revenue_usd: str = ""
    matching_capital_usd: str = ""
    exclude_noncash_programs: bool = False

    def updated(self, **changes: object) -> "BusinessProfile":
        return replace(self, **changes)


@dataclass(frozen=True)
class ReviewedCriterion:
    """One mandatory rule transcribed from a reviewed funder call."""

    field: str
    expected: str
    source_url: str
    official_page_reviewed: bool = False


_ALLOWED_FIELDS = {
    "registered_country", "operating_country", "stage", "funding_type",
    "minimum_annual_revenue_usd", "minimum_matching_capital_usd",
}


def _number(raw: str) -> Decimal | None:
    if not raw:
        return None
    try:
        n = Decimal(raw)
        return n if n.is_finite() and n >= 0 else None
    except InvalidOperation:
        return None


def _official_url(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and bool(parsed.hostname) and "." in parsed.hostname


def evaluate(profile: BusinessProfile, criteria: list[ReviewedCriterion]) -> dict:
    """Per-criterion evidence, never a blanket 'eligible' conclusion."""
    findings = []
    for rule in criteria:
        if rule.field not in _ALLOWED_FIELDS:
            findings.append({"field": rule.field, "status": "unknown", "reason": "Rule not supported."})
            continue
        if not rule.official_page_reviewed or not _official_url(rule.source_url):
            findings.append({"field": rule.field, "status": "unknown",
                             "reason": "Official requirement not reviewed."})
            continue

        actual: str | None = None
        expected = rule.expected.strip()
        status = "unknown"
        if rule.field == "registered_country":
            actual = profile.registered_country.strip() or None
            if actual:
                status = "met" if actual.casefold() == expected.casefold() else "not_met"
        elif rule.field == "operating_country":
            countries = tuple(x.casefold() for x in profile.operating_countries)
            if countries:
                actual = ", ".join(profile.operating_countries)
                status = "met" if expected.casefold() in countries else "not_met"
        elif rule.field in ("stage", "funding_type"):
            actual = getattr(profile.discovery, rule.field).strip() or None
            if actual:
                status = "met" if actual.casefold() == expected.casefold() else "not_met"
        else:
            key = ("annual_revenue_usd" if rule.field == "minimum_annual_revenue_usd"
                   else "matching_capital_usd")
            actual = getattr(profile, key).strip() or None
            company_value = _number(actual or "")
            required = _number(expected)
            if company_value is not None and required is not None:
                status = "met" if company_value >= required else "not_met"

        findings.append({"field": rule.field, "status": status, "profile_value": actual,
                         "required_value": expected, "source_url": rule.source_url,
                         "reason": "Compared against reviewer-supplied official-page evidence; not independently authenticated."})
    statuses = [f["status"] for f in findings]
    summary = ("reviewed_requirement_conflict" if "not_met" in statuses else
               "potential_fit_needs_confirmation")
    if not findings:
        summary = "no_verified_requirements"
    return {"summary": summary, "criteria": findings,
            "qualification": "Never treat this as full eligibility; unlisted rules may apply."}


def strategic_fit(profile: BusinessProfile, instrument: str | None, noncash: bool | None) -> str:
    """Preferences are distinct from mandatory eligibility."""
    if instrument is None or noncash is None:
        return "unknown"
    if profile.exclude_noncash_programs and noncash:
        return "not_a_strategic_fit"
    wanted = profile.discovery.funding_type.strip().casefold()
    return "potential_fit" if wanted == instrument.strip().casefold() else "not_a_strategic_fit"
