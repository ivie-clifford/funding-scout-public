"""Controlled local Deep Research runner. Makes live calls only with --confirm-live."""
from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from typing import Any

from provider_adapters import (
    ASI1Config, ASI1ModelGateway, ProviderConfigurationError,
    TavilyConfig, TavilyResearchProvider,
)
from research_contracts import FinancingConstraints, FounderProfile, Money, ResearchLimits
from research_engine import ResearchEngine


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _money(value: Any) -> Money | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Money fields must be objects with value and currency")
    return Money.from_mapping(value, source="user_supplied")


def load_profile(path: str) -> FounderProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Profile must be a JSON object")
    constraints = data.get("constraints") or {}
    if not isinstance(constraints, dict):
        raise ValueError("constraints must be an object")
    return FounderProfile(
        operating_countries=tuple(data["operating_countries"]),
        sector=str(data["sector"]), stage=str(data["stage"]),
        traction=str(data.get("traction", "")), funding_target=_money(data.get("funding_target")),
        funding_use=str(data.get("funding_use", "")),
        preferred_instruments=tuple(data.get("preferred_instruments", [])),
        excluded_instruments=tuple(data.get("excluded_instruments", [])),
        constraints=FinancingConstraints(
            annual_revenue=_money(constraints.get("annual_revenue")),
            matching_funds=_money(constraints.get("matching_funds")),
            repayment_capacity=constraints.get("repayment_capacity"),
            collateral_available=constraints.get("collateral_available"),
        ),
    )


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Run one controlled Funding Scout deep-research request.")
    result.add_argument("--profile", required=True, help="Path to a founder-profile JSON file")
    result.add_argument("--confirm-live", action="store_true", help="Required acknowledgement that provider calls may consume credits")
    result.add_argument("--model", choices=("asi1-mini", "asi1"), default=os.getenv("FUNDING_SCOUT_ASI_MODEL", "asi1-mini"))
    result.add_argument("--max-model-calls", type=int, default=3)
    result.add_argument("--max-output-tokens", type=int, default=1800)
    result.add_argument("--max-input-chars", type=int, default=80000)
    result.add_argument("--max-search-calls", type=int, default=6)
    result.add_argument("--max-followup-search-calls", type=int, default=2)
    result.add_argument("--max-extract-calls", type=int, default=3)
    result.add_argument("--max-results", type=int, default=3, help="Maximum results retained per search")
    result.add_argument("--max-candidates", type=int, default=12)
    result.add_argument("--max-extracted-sources", type=int, default=6)
    result.add_argument("--max-evidence-chars-per-source", type=int, default=8000)
    result.add_argument("--max-evidence-chars-total", type=int, default=48000)
    result.add_argument("--max-execution-seconds", type=int, default=255)
    result.add_argument("--asi-timeout", type=float, default=45)
    result.add_argument("--tavily-search-timeout", type=float, default=10)
    result.add_argument("--tavily-extract-timeout", type=float, default=20)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.confirm_live:
        print("Refusing provider execution without --confirm-live.", file=sys.stderr)
        return 2
    try:
        profile = load_profile(args.profile)
        limits = ResearchLimits(
            max_model_calls=args.max_model_calls,
            max_search_calls=args.max_search_calls,
            max_followup_search_calls=args.max_followup_search_calls,
            max_extract_calls=args.max_extract_calls,
            max_lanes=min(4, args.max_search_calls),
            max_candidates=args.max_candidates,
            max_candidates_per_lane=args.max_results,
            max_followup_candidates=args.max_followup_search_calls * args.max_results,
            max_extracted_sources=args.max_extracted_sources,
            max_evidence_chars_per_source=args.max_evidence_chars_per_source,
            max_evidence_chars_total=args.max_evidence_chars_total,
            max_execution_seconds=args.max_execution_seconds,
        )
        model = ASI1ModelGateway(ASI1Config.from_env(
            model=args.model, max_calls=args.max_model_calls,
            max_output_tokens=args.max_output_tokens, max_input_chars=args.max_input_chars,
            timeout_seconds=args.asi_timeout,
        ))
        provider = TavilyResearchProvider(TavilyConfig.from_env(
            max_search_calls=args.max_search_calls, max_extract_calls=args.max_extract_calls,
            max_results=args.max_results, max_urls_per_extract=2,
            search_timeout_seconds=args.tavily_search_timeout,
            extract_timeout_seconds=args.tavily_extract_timeout,
        ))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, ProviderConfigurationError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    def progress(event):
        print(json.dumps({"type": "progress", **_jsonable(event)}), file=sys.stderr, flush=True)

    engine = ResearchEngine(model=model, provider=provider, limits=limits, event_sink=progress)
    result = engine.run(profile)
    output = {
        "result": _jsonable(result),
        "usage": {"model": model.usage_report(), "research": provider.usage_report()},
    }
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0 if result.status == "completed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
