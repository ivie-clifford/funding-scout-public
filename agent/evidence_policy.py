"""Deterministic evidence and qualification controls for Deep Research."""
from __future__ import annotations

from html import unescape
import re
import unicodedata
from typing import Any

from research_contracts import (
    Claim, EligibilityFinding, FounderProfile, Money, SourceEvidence,
)


FACTUAL_CLAIM_KINDS = frozenset({
    "availability", "funding_amount", "eligibility_requirement",
    "financing_constraint", "engagement_route",
})
AVAILABILITY_VALUES = frozenset({
    "page_says_open", "page_says_closed", "conflicting",
    "rolling_engagement", "unknown",
})


def _normalized(value: str) -> str:
    value = unescape(unicodedata.normalize("NFKC", value))
    value = re.sub(r"!\[[^\]]*\]\([^\n]*?\)", " ", value)
    value = re.sub(r"\[([^\]]+)\]\([^\n]*?\)", r"\1", value)
    value = value.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    value = re.sub(r"[*_`~]", "", value)
    return " ".join(value.casefold().split())


def quote_is_supported(quote: str, source: SourceEvidence) -> bool:
    return bool(quote.strip()) and _normalized(quote) in _normalized(source.retrieved_text)


def _availability_supported(value: str, quote: str) -> bool:
    text = _normalized(quote)
    if value == "page_says_open":
        return bool(re.search(
            r"\b(?:applications?|call|proposals?)\b.{0,60}\b(?:open|accepting|invited)\b|"
            r"\b(?:open|accepting)\b.{0,40}\b(?:applications?|proposals?)\b", text,
        ))
    if value == "page_says_closed":
        return bool(re.search(
            r"\b(?:applications?|call|deadline)\b.{0,60}\b(?:closed|ended|passed|expired)\b", text
        ))
    if value == "rolling_engagement":
        return "rolling" in text or "contact" in text or "apply at any time" in text
    if value == "conflicting":
        return "open" in text and "closed" in text
    return value == "unknown"


def _amount_supported(value: Any, quote: str) -> bool:
    try:
        money = Money.from_mapping(value, source="source_evidence")
    except (KeyError, TypeError, ValueError):
        return False
    number = format(money.value, "f")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    compact_quote = unicodedata.normalize("NFKC", quote).replace(",", "").upper()
    if not re.search(rf"(?<!\d){re.escape(number)}(?!\d)", compact_quote):
        return False
    aliases = {
        "USD": ("USD", "US$", "US DOLLAR", "US DOLLARS"),
        "EUR": ("EUR", "€", "EURO", "EUROS"),
        "GBP": ("GBP", "£", "POUND STERLING"),
        "GHS": ("GHS", "GH₵", "GH¢", "GHANA CEDI", "GHANA CEDIS"),
    }
    return any(alias in compact_quote for alias in aliases.get(money.currency, (money.currency,)))


def validate_claim_with_reason(
    raw: dict[str, Any], sources: dict[str, SourceEvidence]
) -> tuple[Claim | None, str | None]:
    """Validate a factual claim and return a safe machine-readable rejection reason."""
    try:
        claim_id = str(raw["claim_id"]).strip()
        kind = str(raw["kind"]).strip()
        source_id = str(raw["source_id"]).strip()
        quote = str(raw["quote"]).strip()
        value = raw["value"]
    except (KeyError, TypeError):
        return None, "invalid_claim_schema"
    source = sources.get(source_id)
    if not claim_id or kind not in FACTUAL_CLAIM_KINDS:
        return None, "invalid_claim_schema"
    if source is None:
        return None, "unknown_source"
    if not quote_is_supported(quote, source):
        return None, "quote_mismatch"
    if kind == "availability":
        if value not in AVAILABILITY_VALUES or not _availability_supported(str(value), quote):
            return None, "unsupported_availability"
    if kind == "funding_amount":
        if not _amount_supported(value, quote):
            return None, "unsupported_amount_or_currency"
        value = Money.from_mapping(value, source="source_evidence")
    if kind == "eligibility_requirement":
        if not isinstance(value, dict) or not {"criterion", "profile_field", "operator", "required"} <= set(value):
            return None, "invalid_eligibility_schema"
    return Claim(claim_id=claim_id, kind=kind, value=value, source_id=source_id, quote=quote), None


def validate_claim(raw: dict[str, Any], sources: dict[str, SourceEvidence]) -> Claim | None:
    claim, _ = validate_claim_with_reason(raw, sources)
    return claim


def _profile_value(profile: FounderProfile, field: str) -> Any:
    if field == "operating_country":
        return profile.operating_countries
    if field in {"sector", "stage", "funding_use", "funding_target"}:
        return getattr(profile, field)
    if field in {"annual_revenue", "matching_funds", "repayment_capacity", "collateral_available"}:
        return getattr(profile.constraints, field)
    return None


def _money_compare(actual: Money, required: dict[str, Any], operator: str) -> str:
    try:
        threshold = Money.from_mapping(required, source="source_evidence")
    except (KeyError, TypeError, ValueError):
        return "unknown"
    if actual.currency != threshold.currency:
        return "unknown"
    if operator == "gte":
        return "met" if actual.value >= threshold.value else "not_met"
    if operator == "lte":
        return "met" if actual.value <= threshold.value else "not_met"
    return "unknown"


def evaluate_requirement(profile: FounderProfile, claim: Claim) -> EligibilityFinding:
    rule = claim.value
    field = str(rule["profile_field"])
    operator = str(rule["operator"])
    required = rule["required"]
    actual = _profile_value(profile, field)
    status = "unknown"
    if isinstance(actual, Money) and isinstance(required, dict):
        status = _money_compare(actual, required, operator)
    elif actual is not None and operator == "equals":
        status = "met" if str(actual).casefold() == str(required).casefold() else "not_met"
    elif isinstance(actual, tuple) and operator == "includes":
        status = "met" if str(required).casefold() in {x.casefold() for x in actual} else "not_met"
    elif isinstance(actual, bool) and isinstance(required, bool) and operator == "equals":
        status = "met" if actual == required else "not_met"
    return EligibilityFinding(
        criterion=str(rule["criterion"]), status=status,
        profile_value=actual, required_value=required, claim_id=claim.claim_id,
    )


def eligibility_summary(findings: list[EligibilityFinding]) -> str:
    if not findings:
        return "no_supported_requirements"
    statuses = {item.status for item in findings}
    if "not_met" in statuses:
        return "reviewed_requirement_conflict"
    return "potential_fit_needs_confirmation"


def strategic_fit(profile: FounderProfile, instrument: str) -> str:
    if instrument in profile.excluded_instruments:
        return "excluded_by_founder"
    if profile.preferred_instruments:
        return "potential_fit" if instrument in profile.preferred_instruments else "needs_review"
    return "needs_review"
