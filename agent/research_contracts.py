"""Typed, provider-neutral contracts for offline Deep Research.

Facts from sources, assessments made by Funding Scout, and founder-supplied
financials remain distinct. These contracts do not imply live availability or
formal eligibility.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any


INSTRUMENTS = frozenset({
    "grant", "equity", "debt", "asset_finance", "project_finance",
    "guarantee", "blended_finance", "catalytic_capital", "advisory",
    "in_kind", "other",
})


def _money_value(raw: str | int | float | Decimal) -> Decimal:
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError("Money value must be numeric") from exc
    if not value.is_finite() or value < 0:
        raise ValueError("Money value must be finite and non-negative")
    return value


@dataclass(frozen=True)
class Money:
    value: Decimal
    currency: str
    source: str = "source_evidence"

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _money_value(self.value))
        currency = self.currency.strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("Currency must be a three-letter code")
        object.__setattr__(self, "currency", currency)

    @classmethod
    def from_mapping(cls, value: dict[str, Any], *, source: str) -> "Money":
        return cls(value=value["value"], currency=str(value["currency"]), source=source)


@dataclass(frozen=True)
class FinancingConstraints:
    annual_revenue: Money | None = None
    matching_funds: Money | None = None
    repayment_capacity: str | None = None
    collateral_available: bool | None = None


@dataclass(frozen=True)
class FounderProfile:
    operating_countries: tuple[str, ...]
    sector: str
    stage: str
    traction: str = ""
    funding_target: Money | None = None
    funding_use: str = ""
    preferred_instruments: tuple[str, ...] = ()
    excluded_instruments: tuple[str, ...] = ()
    constraints: FinancingConstraints = field(default_factory=FinancingConstraints)

    def __post_init__(self) -> None:
        if not self.operating_countries or not all(x.strip() for x in self.operating_countries):
            raise ValueError("At least one operating country is required")
        if not self.sector.strip() or not self.stage.strip():
            raise ValueError("Sector and stage are required")
        preferred = tuple(x.strip().lower() for x in self.preferred_instruments)
        excluded = tuple(x.strip().lower() for x in self.excluded_instruments)
        unknown = (set(preferred) | set(excluded)) - INSTRUMENTS
        if unknown:
            raise ValueError("Unsupported funding instrument: " + ", ".join(sorted(unknown)))
        if set(preferred) & set(excluded):
            raise ValueError("An instrument cannot be both preferred and excluded")
        object.__setattr__(self, "preferred_instruments", preferred)
        object.__setattr__(self, "excluded_instruments", excluded)


@dataclass(frozen=True)
class ResearchLane:
    lane_id: str
    purpose: str
    query: str
    instruments: tuple[str, ...]
    search_intent: str = "funding_discovery"
    provider_archetype: str = "capital_provider"


@dataclass(frozen=True)
class ResearchPlan:
    lanes: tuple[ResearchLane, ...]
    rationale: str = ""


@dataclass(frozen=True)
class SourceEvidence:
    source_id: str
    title: str
    url: str
    source_type: str
    official_source_likelihood: str
    authority_status: str
    retrieved_text: str
    checked_on: date
    page_role: str = "unknown"
    engagement_mode: str = "unknown"


@dataclass(frozen=True)
class Claim:
    claim_id: str
    kind: str
    value: Any
    source_id: str
    quote: str


@dataclass(frozen=True)
class EligibilityFinding:
    criterion: str
    status: str
    profile_value: Any
    required_value: Any
    claim_id: str


@dataclass(frozen=True)
class FundingLead:
    title: str
    instrument: str
    source_ids: tuple[str, ...]
    claims: tuple[Claim, ...]
    availability: str
    formal_eligibility: str
    eligibility_findings: tuple[EligibilityFinding, ...]
    strategic_fit: str
    financing_constraints: tuple[str, ...]
    missing_information: tuple[str, ...]
    recommendation: str
    next_steps: tuple[str, ...]
    funding_route: str = "unknown"
    engagement_mode: str = "unknown"
    authority_status: str = "unverified"


@dataclass(frozen=True)
class CandidateDisposition:
    """Why a discovered candidate did or did not become a funding lead."""

    candidate_id: str
    title: str
    url: str
    lane_id: str
    page_role: str
    engagement_mode: str
    authority_status: str
    status: str
    reason: str
    next_action: str


@dataclass(frozen=True)
class ResearchPointer:
    """A cited discovery clue that is not yet a validated funding opportunity."""

    title: str
    url: str
    lane_id: str
    source_type: str
    official_source_likelihood: str
    authority_status: str
    reason: str
    followup_query: str = ""
    next_step: str = "Locate and review the funder's own current programme page."


@dataclass(frozen=True)
class FundingStrategyRecommendation:
    """Profile- or evidence-supported preparation advice, never a funding claim."""

    title: str
    rationale: str
    actions: tuple[str, ...]
    basis: str
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class FundingBrief:
    checked_on: date
    profile: FounderProfile
    plan: ResearchPlan
    sources: tuple[SourceEvidence, ...]
    leads: tuple[FundingLead, ...]
    warnings: tuple[str, ...]
    research_pointers: tuple[ResearchPointer, ...] = ()
    strategy_recommendations: tuple[FundingStrategyRecommendation, ...] = ()
    claim_rejection_counts: dict[str, int] = field(default_factory=dict)
    candidate_dispositions: tuple[CandidateDisposition, ...] = ()
    incomplete: bool = False


@dataclass(frozen=True)
class ProgressEvent:
    sequence: int
    stage: str
    status: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class ResearchResult:
    status: str
    events: tuple[ProgressEvent, ...]
    brief: FundingBrief | None = None
    failure_code: str | None = None
    diagnostics: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ResearchLimits:
    max_model_calls: int = 3
    max_search_calls: int = 6
    max_followup_search_calls: int = 2
    max_extract_calls: int = 3
    max_lanes: int = 4
    max_candidates: int = 12
    max_candidates_per_lane: int = 3
    max_followup_candidates: int = 6
    max_extracted_sources: int = 6
    max_evidence_chars_per_source: int = 8000
    max_evidence_chars_total: int = 48000
    max_execution_seconds: int = 255

    def __post_init__(self) -> None:
        maximums = {
            "max_model_calls": 10,
            "max_search_calls": 10,
            "max_followup_search_calls": 10,
            "max_extract_calls": 10,
            "max_lanes": 10,
            "max_candidates": 100,
            "max_candidates_per_lane": 20,
            "max_followup_candidates": 100,
            "max_extracted_sources": 20,
            "max_evidence_chars_per_source": 15000,
            "max_evidence_chars_total": 250000,
            "max_execution_seconds": 900,
        }
        for name, value in self.__dict__.items():
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= maximums[name]:
                raise ValueError(f"{name} must be an integer between 1 and {maximums[name]}")
        if self.max_evidence_chars_per_source > self.max_evidence_chars_total:
            raise ValueError("Per-source evidence characters cannot exceed the total evidence budget")
