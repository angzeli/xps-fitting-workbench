"""Immutable analyst-facing findings produced by numerical diagnostics."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np


def freeze_value(value: Any) -> Any:
    """Recursively convert JSON-like containers to immutable equivalents."""
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Mapping):
        return MappingProxyType({str(key): freeze_value(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_value(item) for item in value)
    return value


def thaw_value(value: Any) -> Any:
    """Return mutable JSON-compatible containers from an immutable value."""
    if isinstance(value, Mapping):
        return {str(key): thaw_value(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [thaw_value(item) for item in value]
    return value


@dataclass(frozen=True)
class DiagnosticFinding:
    """Describe one reproducible statistical, numerical, or modelling concern."""

    code: str
    category: str
    severity: str
    message: str
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate the finding vocabulary and freeze nested evidence."""
        if self.severity not in {"info", "warning"}:
            raise ValueError("diagnostic severity must be 'info' or 'warning'")
        if not self.code or not self.category or not self.message:
            raise ValueError("diagnostic code, category, and message are required")
        object.__setattr__(self, "evidence", freeze_value(self.evidence))

    def to_dict(self) -> dict[str, Any]:
        """Return the stable JSON representation used by report artifacts."""
        return {
            "code": self.code,
            "category": self.category,
            "severity": self.severity,
            "message": self.message,
            "evidence": thaw_value(self.evidence),
        }
