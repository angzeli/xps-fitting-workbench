"""Model-size, component-overlap, and constraint-coverage diagnostics."""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

import numpy as np

from ..result import FitResult
from .parameters import parameter_definitions
from .warnings import DiagnosticFinding

PEAK_COUNT_WARNING = 8
POINTS_PER_PARAMETER_WARNING = 10.0
REDUNDANT_AREA_FRACTION_WARNING = 0.01
COMPONENT_COSINE_OVERLAP_WARNING = 0.97


def _component_overlap(first: np.ndarray, second: np.ndarray) -> float:
    """Return cosine overlap for two non-negative stored component curves."""
    denominator = float(np.linalg.norm(first) * np.linalg.norm(second))
    return float(first @ second / denominator) if denominator > np.finfo(float).eps else 0.0


def diagnose_model_complexity(result: FitResult) -> tuple[dict[str, Any], tuple[DiagnosticFinding, ...]]:
    """Flag weakly constrained or potentially redundant model structure."""
    peaks = list(result.configuration.get("peaks", []))
    definitions = parameter_definitions(result.configuration)
    free_parameters = [name for name, definition in definitions.items() if definition.get("independent", True)]
    points_per_parameter = len(result.energy) / max(len(free_parameters), 1)

    area_values = {
        name.removesuffix(".area"): max(0.0, float(value))
        for name, value in result.fitted_parameters.items()
        if name.endswith(".area")
    }
    total_area = sum(area_values.values())
    small_components = [
        {"component": label, "area_fraction": area / total_area}
        for label, area in area_values.items()
        if total_area > 0 and area / total_area < REDUNDANT_AREA_FRACTION_WARNING
    ]

    overlaps: list[dict[str, Any]] = []
    for first, second in combinations(result.components, 2):
        overlap = _component_overlap(np.asarray(result.components[first]), np.asarray(result.components[second]))
        if overlap >= COMPONENT_COSINE_OVERLAP_WARNING:
            overlaps.append({"first": first, "second": second, "cosine_overlap": overlap})
    overlaps.sort(key=lambda item: (-item["cosine_overlap"], item["first"], item["second"]))

    unconstrained: list[str] = []
    centre_bounds_outside_window: list[dict[str, Any]] = []
    energy_min = float(np.min(result.energy))
    energy_max = float(np.max(result.energy))
    for name in free_parameters:
        bounds = definitions[name].get("bounds")
        if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
            unconstrained.append(name)
            continue
        try:
            lower, upper = float(bounds[0]), float(bounds[1])
        except (TypeError, ValueError):
            unconstrained.append(name)
            continue
        finite_bounds = math.isfinite(lower) and math.isfinite(upper)
        if not finite_bounds:
            unconstrained.append(name)
        if finite_bounds and name.endswith(".centre") and (lower < energy_min or upper > energy_max):
            centre_bounds_outside_window.append(
                {"parameter": name, "bounds_eV": [lower, upper], "fit_window_eV": [energy_min, energy_max]}
            )

    excessive = len(peaks) > PEAK_COUNT_WARNING or points_per_parameter < POINTS_PER_PARAMETER_WARNING
    small_component_labels = {str(item["component"]) for item in small_components}
    potentially_redundant = sorted(
        small_component_labels
        | {
            str(component)
            for pair in overlaps
            for component in (pair["first"], pair["second"])
            if str(component) in small_component_labels
        }
    )
    metrics: dict[str, Any] = {
        "peak_count": len(peaks),
        "free_parameter_count": len(free_parameters),
        "points_per_free_parameter": points_per_parameter,
        "excessive_model_complexity_flag": excessive,
        "small_area_components": small_components,
        "potentially_redundant_components": potentially_redundant,
        "highly_overlapping_components": overlaps,
        "unconstrained_parameters": sorted(unconstrained),
        "centre_bounds_outside_fit_window": centre_bounds_outside_window,
    }

    findings: list[DiagnosticFinding] = []
    if excessive:
        findings.append(
            DiagnosticFinding(
                "high_model_complexity",
                "model_complexity",
                "warning",
                "The model has many peaks or few data points per free parameter; model-selection statistics may be fragile.",
                {
                    "peak_count": len(peaks),
                    "free_parameter_count": len(free_parameters),
                    "points_per_free_parameter": points_per_parameter,
                },
            )
        )
    if small_components:
        findings.append(
            DiagnosticFinding(
                "small_area_components",
                "model_complexity",
                "info",
                "One or more fitted components contribute less than 1% of total fitted area and may be numerically redundant.",
                {"components": small_components},
            )
        )
    if overlaps:
        findings.append(
            DiagnosticFinding(
                "high_component_overlap",
                "model_complexity",
                "warning",
                "Highly overlapping component curves may not be independently resolved by these data.",
                {"pairs": overlaps},
            )
        )
    if unconstrained or centre_bounds_outside_window:
        findings.append(
            DiagnosticFinding(
                "weak_parameter_constraints",
                "model_complexity",
                "warning",
                "Some free parameter bounds are open-ended or extend beyond the fitted energy window.",
                {
                    "unconstrained_parameters": sorted(unconstrained),
                    "centre_bounds_outside_fit_window": centre_bounds_outside_window,
                },
            )
        )
    return metrics, tuple(findings)
