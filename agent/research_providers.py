"""Discovery/extraction boundary and offline Tavily-shaped mock."""
from __future__ import annotations

from copy import deepcopy
from typing import Protocol


class ResearchProviderError(RuntimeError):
    pass


class ResearchProvider(Protocol):
    def search(self, query: str) -> list[dict]: ...
    def extract(self, urls: list[str]) -> list[dict]: ...


class MockTavilyProvider:
    """Scripted Tavily-shaped results. It cannot contact a network."""

    def __init__(self, *, searches: dict[str, list[dict] | Exception], pages: dict[str, dict | Exception]):
        self.searches = searches
        self.pages = pages
        self.search_calls: list[str] = []
        self.extract_calls: list[tuple[str, ...]] = []

    def search(self, query: str) -> list[dict]:
        self.search_calls.append(query)
        value = self.searches.get(query)
        if value is None:
            # Offline fixtures may name the model's base query while production
            # orchestration appends profile grounding. Match only an unambiguous
            # configured base phrase; this mock behavior never affects live I/O.
            matches = [value for key, value in self.searches.items() if key and key in query]
            value = matches[0] if len(matches) == 1 else []
        if isinstance(value, Exception):
            raise ResearchProviderError(type(value).__name__) from value
        return deepcopy(value)

    def extract(self, urls: list[str]) -> list[dict]:
        self.extract_calls.append(tuple(urls))
        results = []
        for url in urls:
            value = self.pages.get(url)
            if isinstance(value, Exception):
                raise ResearchProviderError(type(value).__name__) from value
            if isinstance(value, dict):
                results.append(deepcopy(value))
        return results
