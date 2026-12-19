"""Offline evaluation helpers; never imported by production discovery code."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from research_contracts import ResearchResult


@dataclass(frozen=True)
class EvaluationDimension:
    passed: bool
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvaluationReport:
    retrieval_relevance: EvaluationDimension
    source_authority: EvaluationDimension
    evidence_validation: EvaluationDimension
    recommendation_usefulness: EvaluationDimension

    @property
    def passed(self) -> bool:
        return all((
            self.retrieval_relevance.passed, self.source_authority.passed,
            self.evidence_validation.passed, self.recommendation_usefulness.passed,
        ))


def evaluate_positive_control(result: ResearchResult, expected: dict[str, Any]) -> EvaluationReport:
    """Score four concerns independently against fixture-authored ground truth."""
    brief = result.brief
    if brief is None:
        failed = EvaluationDimension(False, {"reason": "missing_brief"})
        return EvaluationReport(failed, failed, failed, failed)

    expected_url = str(expected["source_url"])
    expected_role = str(expected["page_role"])
    matching_sources = [source for source in brief.sources if source.url == expected_url]
    role_matches = [source for source in matching_sources if source.page_role == expected_role]
    retrieval = EvaluationDimension(bool(role_matches), {
        "expected_url_retrieved": bool(matching_sources),
        "expected_page_role": expected_role,
        "actual_roles": [source.page_role for source in matching_sources],
    })

    expected_authority = str(expected["authority_status"])
    authority_matches = [source for source in matching_sources if source.authority_status == expected_authority]
    authority = EvaluationDimension(bool(authority_matches), {
        "expected_authority": expected_authority,
        "actual_authorities": [source.authority_status for source in matching_sources],
        "official_likelihoods": [source.official_source_likelihood for source in matching_sources],
    })

    accepted = [
        item for item in result.diagnostics
        if item.get("category") == "claim_validation" and item.get("status") == "accepted"
    ]
    rejected = [
        item for item in result.diagnostics
        if item.get("category") == "claim_validation" and item.get("status") == "rejected"
    ]
    expected_claim_ids = set(expected.get("accepted_claim_ids", []))
    actual_claim_ids = {str(item.get("claim_id")) for item in accepted}
    expected_rejection = str(expected.get("rejected_claim_reason", ""))
    rejected_reasons = {str(item.get("reason")) for item in rejected}
    evidence = EvaluationDimension(
        expected_claim_ids <= actual_claim_ids and expected_rejection in rejected_reasons,
        {
            "expected_accepted_claim_ids": sorted(expected_claim_ids),
            "actual_accepted_claim_ids": sorted(actual_claim_ids),
            "rejected_reasons": sorted(rejected_reasons),
        },
    )

    lead = next((lead for lead in brief.leads if expected_claim_ids <= {c.claim_id for c in lead.claims}), None)
    useful_disposition = any(
        item.status == "evidence_backed_lead" for item in brief.candidate_dispositions
    )
    useful_strategy = any(item.actions for item in brief.strategy_recommendations)
    usefulness = EvaluationDimension(
        bool(lead and lead.next_steps and useful_disposition and useful_strategy),
        {
            "lead_present": lead is not None,
            "actionable_next_steps": bool(lead and lead.next_steps),
            "evidence_backed_disposition": useful_disposition,
            "strategy_present": useful_strategy,
        },
    )
    return EvaluationReport(retrieval, authority, evidence, usefulness)
