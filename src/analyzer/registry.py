"""Extensible registry for implemented language analyzer functions."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

Analyzer = Callable[[Path, str, str], list[dict]]

class AnalyzerRegistry:
    def __init__(self):
        self._analyzers: dict[str, Analyzer] = {}

    def register(self, language: str, analyzer: Analyzer) -> None:
        key=language.strip().casefold()
        if not key:
            raise ValueError("Language name cannot be empty.")
        if key in self._analyzers:
            raise ValueError(f"Analyzer already registered for {key}.")
        self._analyzers[key]=analyzer

    def get(self, language: str) -> Analyzer | None:
        return self._analyzers.get(language.casefold())

    @property
    def supported_languages(self) -> tuple[str, ...]:
        return tuple(sorted(self._analyzers))

def create_default_registry() -> AnalyzerRegistry:
    from src.analyzer.universal_analyzer import analyze_source
    registry=AnalyzerRegistry()
    for language in ("python","java","javascript","typescript","c","cpp","go","php","ruby"):
        registry.register(language,analyze_source)
    return registry

DEFAULT_ANALYZER_REGISTRY=create_default_registry()
