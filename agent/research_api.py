"""Transport-neutral Deep Research API adapter.

This module does not create HTTP routes, jobs, credentials or live providers.
Callers inject an existing ``ResearchEngine`` configured with mocked or approved
providers. Web/API infrastructure can wrap the stable mapping contract later.
"""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, Mapping, Protocol

from research_contracts import (
    FinancingConstraints, FounderProfile, Money, ProgressEvent, ResearchResult,
)
from research_engine import ResearchEngine


API_SCHEMA_VERSION = "funding-scout.research.v1"


class ProfileContractError(ValueError):
    """Safe field-level profile validation error."""

    def __init__(self, message: str, *, field: str, category: str):
        super().__init__(message)
        self.field = field
        self.category = category


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _money(value: Any, field: str) -> Money | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ProfileContractError(
            "Money fields must be objects with value and currency",
            field=field, category="type_mismatch",
        )
    try:
        return Money.from_mapping(dict(value), source="user_supplied")
    except (KeyError, TypeError, ValueError) as exc:
        raise ProfileContractError(
            "Money field is invalid", field=field, category="invalid_money",
        ) from exc


def _string_tuple(value: Any, field: str, *, required: bool = False) -> tuple[str, ...]:
    if value is None and not required:
        return ()
    if not isinstance(value, (list, tuple)) or isinstance(value, (str, bytes)):
        raise ProfileContractError(
            f"{field} must be an array", field=field, category="type_mismatch",
        )
    if not all(isinstance(item, str) for item in value):
        raise ProfileContractError(
            f"{field} entries must be text", field=field, category="type_mismatch",
        )
    result = tuple(value)
    if required and not result:
        raise ProfileContractError(
            f"{field} must not be empty", field=field, category="missing_value",
        )
    return result


def _text(value: Any, field: str, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise ProfileContractError(
            f"{field} must be text", field=field, category="type_mismatch",
        )
    if required and not value.strip():
        raise ProfileContractError(
            f"{field} must not be empty", field=field, category="missing_value",
        )
    return value


def profile_from_mapping(value: Mapping[str, Any]) -> FounderProfile:
    """Build the existing FounderProfile contract from an API-safe mapping."""
    if not isinstance(value, Mapping):
        raise ProfileContractError(
            "Profile must be an object", field="$", category="type_mismatch",
        )
    allowed = {
        "operating_countries", "sector", "stage", "traction", "funding_target",
        "funding_use", "preferred_instruments", "excluded_instruments", "constraints",
    }
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ProfileContractError(
            "Profile contains unsupported fields", field=unknown[0],
            category="unsupported_field",
        )
    for field in ("operating_countries", "sector", "stage"):
        if field not in value:
            raise ProfileContractError(
                "Required profile field is missing", field=field, category="missing_field",
            )
    constraints = value.get("constraints") or {}
    if not isinstance(constraints, Mapping):
        raise ProfileContractError(
            "constraints must be an object", field="constraints", category="type_mismatch",
        )
    allowed_constraints = {
        "annual_revenue", "matching_funds", "repayment_capacity", "collateral_available",
    }
    unknown_constraints = sorted(set(constraints) - allowed_constraints)
    if unknown_constraints:
        raise ProfileContractError(
            "constraints contains an unsupported field",
            field="constraints." + unknown_constraints[0], category="unsupported_field",
        )
    collateral = constraints.get("collateral_available")
    if collateral is not None and not isinstance(collateral, bool):
        raise ProfileContractError(
            "collateral_available must be boolean or null",
            field="constraints.collateral_available", category="type_mismatch",
        )
    repayment = constraints.get("repayment_capacity")
    if repayment is not None and not isinstance(repayment, str):
        raise ProfileContractError(
            "repayment_capacity must be text or null",
            field="constraints.repayment_capacity", category="type_mismatch",
        )
    try:
        return FounderProfile(
            operating_countries=_string_tuple(
                value.get("operating_countries"), "operating_countries", required=True,
            ),
            sector=_text(value["sector"], "sector", required=True),
            stage=_text(value["stage"], "stage", required=True),
            traction=_text(value.get("traction", ""), "traction"),
            funding_target=_money(value.get("funding_target"), "funding_target"),
            funding_use=_text(value.get("funding_use", ""), "funding_use"),
            preferred_instruments=_string_tuple(
                value.get("preferred_instruments"), "preferred_instruments",
            ),
            excluded_instruments=_string_tuple(
                value.get("excluded_instruments"), "excluded_instruments",
            ),
            constraints=FinancingConstraints(
                annual_revenue=_money(
                    constraints.get("annual_revenue"), "constraints.annual_revenue",
                ),
                matching_funds=_money(
                    constraints.get("matching_funds"), "constraints.matching_funds",
                ),
                repayment_capacity=repayment,
                collateral_available=collateral,
            ),
        )
    except ProfileContractError:
        raise
    except (TypeError, ValueError) as exc:
        raise ProfileContractError(
            "Profile violates the founder profile contract",
            field="$", category="contract_violation",
        ) from exc


class ResearchJobStore(Protocol):
    """Future durable lifecycle/progress/result persistence boundary."""

    def create(self, job_id: str, request_fingerprint: str) -> None: ...
    def append_event(self, job_id: str, event: Mapping[str, Any]) -> None: ...
    def complete(self, job_id: str, response: Mapping[str, Any]) -> None: ...
    def get(self, job_id: str) -> Mapping[str, Any] | None: ...


class ResearchAuthorizer(Protocol):
    """Future principal-to-job authorization boundary."""

    def authorize(self, principal_id: str, action: str, job_id: str | None = None) -> bool: ...


class IdempotencyRegistry(Protocol):
    """Future atomic key/fingerprint reservation boundary."""

    def reserve(self, scope: str, key: str, request_fingerprint: str) -> str | None: ...


class CancellationSignal(Protocol):
    """Future cooperative cancellation boundary; engine support is deferred."""

    def requested(self) -> bool: ...


EngineFactory = Callable[[Callable[[ProgressEvent], None]], ResearchEngine]
ProgressSink = Callable[[Mapping[str, Any]], None]


class ResearchApiAdapter:
    """Validate one profile, run one injected engine, return a JSON-safe envelope."""

    def __init__(self, engine_factory: EngineFactory):
        self.engine_factory = engine_factory

    @staticmethod
    def _failure_response(event: ProgressEvent, code: str, diagnostics=()) -> dict[str, Any]:
        return {
            "schema_version": API_SCHEMA_VERSION,
            "status": "failed",
            "partial": False,
            "progress": [_jsonable(event)],
            "result": None,
            "failure": {"code": code},
            "diagnostics": _jsonable(diagnostics),
            "usage": {"model": {}, "research": {}},
        }

    @staticmethod
    def _usage(engine: ResearchEngine) -> dict[str, Any]:
        usage = {}
        for key, target in (("model", engine.model), ("research", engine.provider)):
            reporter = getattr(target, "usage_report", None)
            usage[key] = _jsonable(reporter()) if callable(reporter) else {}
        return usage

    def execute(
        self, profile_payload: Mapping[str, Any], *, progress_sink: ProgressSink | None = None,
    ) -> dict[str, Any]:
        try:
            profile = profile_from_mapping(profile_payload)
        except ProfileContractError as exc:
            event = ProgressEvent(
                1, "validation", "failed", "Founder profile validation failed.",
                {"field": exc.field, "category": exc.category},
            )
            if progress_sink:
                progress_sink(_jsonable(event))
            return self._failure_response(event, "invalid_profile", ({
                "category": "profile_validation", "field": exc.field,
                "validation_category": exc.category,
            },))

        forwarded: list[dict[str, Any]] = []

        def emit(event: ProgressEvent) -> None:
            serialized = _jsonable(event)
            forwarded.append(serialized)
            if progress_sink:
                progress_sink(serialized)

        try:
            engine = self.engine_factory(emit)
            result: ResearchResult = engine.run(profile)
        except Exception:
            event = ProgressEvent(
                len(forwarded) + 1, "failed", "failed",
                "Research adapter failed safely before a result was produced.",
                {"code": "adapter_failed"},
            )
            emit(event)
            response = self._failure_response(event, "adapter_failed")
            response["progress"] = forwarded
            return response

        brief = _jsonable(result.brief) if result.brief is not None else None
        partial = result.status == "partial_failure" or bool(
            result.brief is not None and result.brief.incomplete
        )
        return {
            "schema_version": API_SCHEMA_VERSION,
            "status": result.status,
            "partial": partial,
            "progress": _jsonable(result.events),
            "result": brief,
            "failure": {"code": result.failure_code} if result.failure_code else None,
            "diagnostics": _jsonable(result.diagnostics),
            "usage": self._usage(engine),
        }
