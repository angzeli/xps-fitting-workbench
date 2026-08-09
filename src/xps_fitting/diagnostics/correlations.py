"""Correlation-matrix diagnostics for fitted independent parameters."""

from __future__ import annotations

import math
from typing import Any

from ..result import FitResult
from .warnings import DiagnosticFinding

EXTREME_CORRELATION_WARNING = 0.95


def diagnose_correlations(result: FitResult) -> tuple[dict[str, Any], tuple[DiagnosticFinding, ...]]:
    """Find unique parameter pairs with extreme absolute correlation."""
    pairs: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    maximum = 0.0
    for first, row in result.correlation_matrix.items():
        for second, raw_value in row.items():
            if first == second:
                continue
            ordered = sorted((str(first), str(second)))
            pair = (ordered[0], ordered[1])
            if pair in seen:
                continue
            seen.add(pair)
            value = float(raw_value)
            if not math.isfinite(value):
                continue
            maximum = max(maximum, abs(value))
            if abs(value) >= EXTREME_CORRELATION_WARNING:
                pairs.append({"first": pair[0], "second": pair[1], "correlation": value})
    pairs.sort(key=lambda item: (-abs(item["correlation"]), item["first"], item["second"]))
    metrics: dict[str, Any] = {
        "matrix_available": bool(result.correlation_matrix),
        "maximum_absolute_off_diagonal_correlation": maximum,
        "extremely_correlated_pairs": pairs,
    }
    findings = (
        (
            DiagnosticFinding(
                "extreme_parameter_correlation",
                "correlations",
                "warning",
                "Extremely correlated fitted parameters may not be independently identifiable.",
                {"pairs": pairs},
            ),
        )
        if pairs
        else ()
    )
    return metrics, findings
