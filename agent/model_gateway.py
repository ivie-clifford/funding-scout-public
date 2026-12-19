"""Provider-neutral model boundary and deterministic offline mock."""
from __future__ import annotations

from collections import defaultdict, deque
from copy import deepcopy
from typing import Any, Mapping, Protocol


class ModelGatewayError(RuntimeError):
    diagnostic_code = "model_gateway_error"


class ModelGateway(Protocol):
    def complete(self, task: str, payload: Mapping[str, Any]) -> Mapping[str, Any]: ...


class MockModelGateway:
    """Scripted model responses for offline tests; never performs I/O."""

    def __init__(self, responses: Mapping[str, list[Mapping[str, Any] | Exception]], *, max_calls: int = 3):
        self._responses = {key: deque(values) for key, values in responses.items()}
        self.max_calls = max_calls
        self.calls: list[tuple[str, Mapping[str, Any]]] = []
        self.call_counts: dict[str, int] = defaultdict(int)

    def complete(self, task: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        if len(self.calls) >= self.max_calls:
            raise ModelGatewayError("Model call ceiling reached")
        self.calls.append((task, deepcopy(dict(payload))))
        self.call_counts[task] += 1
        queue = self._responses.get(task)
        if not queue:
            raise ModelGatewayError(f"No mock response configured for {task}")
        response = queue.popleft()
        if isinstance(response, Exception):
            if isinstance(response, ModelGatewayError):
                raise response
            raise ModelGatewayError(type(response).__name__) from response
        if not isinstance(response, Mapping):
            raise ModelGatewayError("Model response must be a mapping")
        return deepcopy(dict(response))
