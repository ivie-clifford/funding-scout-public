"""Vercel-compatible HTTP adapter for the transport-neutral Quick Scout service."""
from __future__ import annotations

from hashlib import sha256
from http.server import BaseHTTPRequestHandler
import hmac
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
import requests
from typing import Any

# The repository's hosted `agent.py` is a module, not a Python package. Import
# the transport-neutral adapter directly so Vercel never executes hosted agent
# registration as an import side effect.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from quick_scout_api import (  # type: ignore  # noqa: E402
    API_SCHEMA_VERSION, InMemoryRateLimiter, MockQuickScoutProvider,
    QuickScoutApiAdapter, TavilyQuickScoutProvider, _read_with_backup, _reader_on,
)


MAX_BODY_BYTES = 16_384


def _requests_per_minute() -> int:
    try:
        return max(1, min(60, int(os.getenv("QUICK_SCOUT_REQUESTS_PER_MINUTE", "10"))))
    except ValueError:
        return 10


_RATE_LIMITER = InMemoryRateLimiter(
    requests_per_minute=_requests_per_minute()
)


def _mock_provider() -> MockQuickScoutProvider:
    return MockQuickScoutProvider([
        [{
            "title": "Example Climate Fund programme overview",
            "url": "https://example.org/news/example-climate-fund",
            "content": "An informational announcement about a founder funding programme.",
        }],
        [{
            "title": "Example Climate Fund applications",
            "url": "https://example.org/apply/climate-fund?round=2027",
            "content": "Applications are now open. Eligible applicants must operate in Africa.",
        }],
    ])


class SharedUsageGuard:
    """Atomic fixed-window counters via Redis REST; fail closed."""
    def __init__(self):
        self.url = (os.getenv("KV_REST_API_URL") or os.getenv("UPSTASH_REDIS_REST_URL", "")).rstrip("/")
        self.token = os.getenv("KV_REST_API_TOKEN") or os.getenv("UPSTASH_REDIS_REST_TOKEN", "")
        if not self.url.startswith("https://") or not self.token:
            raise RuntimeError("usage_guard_not_configured")

    def reserve(self, key: str, limit: int, ttl: int) -> bool:
        script = ("local n=tonumber(redis.call('GET',KEYS[1]) or '0'); "
                  "if n>=tonumber(ARGV[1]) then return 0 end; "
                  "redis.call('INCR',KEYS[1]); "
                  "if n==0 then redis.call('EXPIRE',KEYS[1],ARGV[2]) end; return 1")
        response = requests.post(
            self.url, headers={"Authorization": "Bearer " + self.token},
            json=["EVAL", script, "1", key, str(limit), str(ttl)], timeout=3, allow_redirects=False,
        )
        response.raise_for_status()
        result = response.json().get("result")
        if type(result) is not int or result not in (0, 1):
            raise RuntimeError("usage_guard_invalid_response")
        return result == 1

    def allow(self, client_key: str) -> bool:
        return self.reserve("funding-scout:ip:" + client_key + ":" + str(int(time.time()) // 3600), 10, 3600)

    def allow_search(self) -> bool:
        return self.reserve("funding-scout:daily:" + str(int(time.time()) // 86400), 200, 86400)


    def allow_read(self) -> bool:
        """A separate daily cap on ASI:One readings, so public traffic can't run up the model bill."""
        try:
            limit = max(0, min(2000, int(os.getenv("QUICK_SCOUT_READS_PER_DAY", "300"))))
        except ValueError:
            limit = 300
        return limit > 0 and self.reserve("funding-scout:reads:" + str(int(time.time()) // 86400), limit, 86400)


def _guarded_reader(guard: SharedUsageGuard):
    """Read with ASI:One while the cap allows it; otherwise the service uses its rules."""
    if os.getenv("QUICK_SCOUT_AI_READING") != "1" or not _reader_on():
        return None  # Off until the owner switches it on for public traffic.

    def read(messages, asked="", notes=None):
        try:
            allowed = guard.allow_read()
        except (requests.RequestException, RuntimeError, ValueError, TypeError, AttributeError):
            allowed = False
        if not allowed:
            if notes is not None:
                notes.append("Funding Scout reader outcome=daily_cap")
            return None
        return _read_with_backup(messages, asked, notes)
    return read


class GuardedProvider(TavilyQuickScoutProvider):
    def __init__(self, guard: SharedUsageGuard):
        super().__init__()
        self.guard = guard
        self.blocked = None

    def search(self, query: str, *, timeout: int, domains=None):
        try:
            allowed = self.guard.allow_search()
        except (requests.RequestException, RuntimeError, ValueError, TypeError, AttributeError):
            self.blocked = "usage_guard_unavailable"
            raise RuntimeError(self.blocked) from None
        if not allowed:
            self.blocked = "daily_budget_reached"
            raise RuntimeError(self.blocked)
        return super().search(query, timeout=timeout, domains=domains)


def _guard_error(code: str, message: str):
    return {
        "schema_version": API_SCHEMA_VERSION, "status": "failed",
        "result_kind": "error", "message": message, "progress": [],
        "results": {"candidates": [], "monitoring_leads": [], "research_pointers": []},
        "next_steps": [], "context": {"client_must_resubmit_context": True},
        "failure": {"code": code}, "usage": {"search_calls": 0, "max_search_calls": 2},
    }


def build_adapter() -> QuickScoutApiAdapter:
    factory = _mock_provider if os.getenv("QUICK_SCOUT_MOCK_MODE") == "1" else TavilyQuickScoutProvider
    return QuickScoutApiAdapter(factory, rate_limiter=_RATE_LIMITER)


def execute_http_payload(payload: Any, *, client_key: str) -> tuple[int, dict[str, Any]]:
    if os.getenv("QUICK_SCOUT_MOCK_MODE") != "1" and os.getenv("QUICK_SCOUT_API_ENABLED") != "1":
        return 503, {
            "schema_version": API_SCHEMA_VERSION,
            "status": "failed", "result_kind": "error",
            "message": "Quick Scout API execution is not enabled.",
            "progress": [],
            "results": {"candidates": [], "monitoring_leads": [], "research_pointers": []},
            "next_steps": [], "context": {"client_must_resubmit_context": True},
            "failure": {"code": "service_disabled"},
            "usage": {"search_calls": 0, "max_search_calls": 2},
        }
    if os.getenv("QUICK_SCOUT_MOCK_MODE") == "1":
        response = build_adapter().execute(payload, client_key=client_key)
    else:
        try:
            guard = SharedUsageGuard()
            if not guard.allow(client_key):
                return 429, _guard_error("rate_limited", "Too many requests. Please try again later.")
        except (requests.RequestException, RuntimeError, ValueError, TypeError, AttributeError):
            return 503, _guard_error("usage_guard_unavailable", "Search is temporarily unavailable. Please try again later.")
        provider = GuardedProvider(guard)
        response = QuickScoutApiAdapter(lambda: provider, reader=_guarded_reader(guard)).execute(payload, client_key=client_key)
        if provider.blocked:
            daily = provider.blocked == "daily_budget_reached"
            message = ("Today's search budget has been reached. Please try again tomorrow (UTC)."
                       if daily else "Search is temporarily unavailable. Please try again later.")
            if response.get("status") == "partial":
                response["message"] += "\n\n" + message
                response["failure"] = {"code": provider.blocked}
                return 200, response
            error = _guard_error(provider.blocked, message)
            error["usage"] = dict(provider.usage_report())
            return (429 if daily else 503), error
    code = response.get("failure", {}).get("code") if response.get("failure") else None
    status = 400 if code == "invalid_request" else 429 if code == "rate_limited" else 503 if code == "search_unavailable" else 200
    return status, response


class handler(BaseHTTPRequestHandler):
    """Stateless Vercel Python Function entry point."""

    def _origin(self) -> str | None:
        origin = self.headers.get("Origin", "")
        allowed = {
            value.strip() for value in os.getenv("QUICK_SCOUT_ALLOWED_ORIGINS", "").split(",")
            if value.strip()
        }
        return origin if origin and origin in allowed else None

    def _write(self, status: int, payload: MappingLike) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        origin = self._origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        if not self._origin():
            self._write(403, {"error": "origin_not_allowed"})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self._origin() or "")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_POST(self) -> None:
        if self.headers.get("Origin") and not self._origin():
            self._write(403, {"error": "origin_not_allowed"})
            return
        configured_token = os.getenv("QUICK_SCOUT_API_BEARER_TOKEN", "")
        supplied_token = self.headers.get("Authorization", "")
        if configured_token and not hmac.compare_digest(supplied_token, "Bearer " + configured_token):
            self._write(401, {"error": "unauthorized"})
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().casefold() != "application/json":
            self._write(415, {"error": "unsupported_media_type"})
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._write(400, {"error": "invalid_content_length"})
            return
        if content_length < 1 or content_length > MAX_BODY_BYTES:
            self._write(413, {"error": "request_too_large"})
            return
        try:
            payload = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._write(400, {"error": "invalid_json"})
            return
        forwarded = self.headers.get("X-Vercel-Forwarded-For", "").strip()
        try:
            address = ipaddress.ip_address(forwarded)
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            identity = str(address)
        except ValueError:
            identity = "anonymous"
        client_key = sha256(identity.encode("utf-8")).hexdigest()
        status, response = execute_http_payload(payload, client_key=client_key)
        self._write(status, response)


MappingLike = dict[str, Any]
