"""Parameter-bound, uncertainty, and multistart-stability diagnostics."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..result import FitResult
from .warnings import DiagnosticFinding

BOUND_RELATIVE_TOLERANCE = 1e-5
UNCERTAINTY_RATIO_WARNING = 0.5
MULTISTART_SPAN_WARNING = 0.1


def parameter_definitions(configuration: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return configuration metadata for independently fitted peak parameters."""
    definitions: dict[str, dict[str, Any]] = {}
    seen_width_groups: set[str] = set()
    seen_fraction_groups: set[str] = set()
    for peak in configuration.get("peaks", []):
        label = str(peak.get("label", ""))
        fixed = set(peak.get("fixed", []))
        line_shape = str(peak.get("line_shape", "pseudo_voigt"))
        parameters = ["area", "centre", "fwhm", "fraction"]
        if line_shape in {"asymmetric_gaussian", "doniach_sunjic"}:
            parameters.append("asymmetry")
        for parameter in parameters:
            independent = parameter not in fixed
            if parameter == "area" and peak.get("area_ratio_to"):
                independent = False
            elif parameter == "centre" and peak.get("centre_offset_from"):
                independent = False
            elif parameter == "fwhm" and peak.get("width_group"):
                group = str(peak["width_group"])
                independent = independent and group not in seen_width_groups
                seen_width_groups.add(group)
            elif parameter == "fraction" and peak.get("fraction_group"):
                group = str(peak["fraction_group"])
                independent = independent and group not in seen_fraction_groups
                seen_fraction_groups.add(group)
            if parameter == "fraction" and (
                line_shape != "pseudo_voigt" or not configuration.get("release_fraction", False)
            ):
                independent = False
            definitions[f"{label}.{parameter}"] = {
                "parameter": parameter,
                "bounds": peak.get(f"{parameter}_bounds"),
                "independent": independent,
            }
    return definitions


def _finite_bounds(value: Any) -> tuple[float, float] | None:
    """Return an ordered finite bound pair, or ``None`` when unavailable."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        lower, upper = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return None
    return (lower, upper) if math.isfinite(lower) and math.isfinite(upper) and upper >= lower else None


def diagnose_parameters(result: FitResult) -> tuple[dict[str, Any], tuple[DiagnosticFinding, ...]]:
    """Evaluate free fitted parameters without interpreting chemical assignments."""
    definitions = parameter_definitions(result.configuration)
    at_bounds: list[dict[str, Any]] = []
    uncertainty_ratios: dict[str, float | None] = {}
    high_uncertainty: list[dict[str, Any]] = []

    for name, value in result.fitted_parameters.items():
        definition = definitions.get(name, {})
        if not definition.get("independent", True):
            continue
        bounds = _finite_bounds(definition.get("bounds"))
        if bounds is not None:
            lower, upper = bounds
            tolerance = BOUND_RELATIVE_TOLERANCE * max(1.0, abs(value), abs(upper - lower))
            side = (
                "lower" if abs(value - lower) <= tolerance else ("upper" if abs(upper - value) <= tolerance else None)
            )
            if side:
                at_bounds.append({"parameter": name, "side": side, "value": float(value), "bounds": [lower, upper]})

        uncertainty = result.parameter_uncertainties.get(name)
        if uncertainty is None or not math.isfinite(float(uncertainty)):
            uncertainty_ratios[name] = None
            continue
        ratio = abs(float(uncertainty)) / max(abs(float(value)), np.finfo(float).eps)
        uncertainty_ratios[name] = ratio
        if ratio >= UNCERTAINTY_RATIO_WARNING:
            high_uncertainty.append(
                {
                    "parameter": name,
                    "value": float(value),
                    "uncertainty": float(uncertainty),
                    "relative_uncertainty": ratio,
                }
            )

    histories = result.convergence.get("multistart_parameters", [])
    unstable: list[dict[str, Any]] = []
    if isinstance(histories, list) and len(histories) > 1:
        for name, definition in definitions.items():
            if not definition.get("independent", True):
                continue
            values = [float(history[name]) for history in histories if isinstance(history, dict) and name in history]
            if len(values) != len(histories):
                continue
            bounds = _finite_bounds(definition.get("bounds"))
            median = float(np.median(values))
            scale = bounds[1] - bounds[0] if bounds and bounds[1] > bounds[0] else max(abs(median), 1.0)
            relative_span = float(np.ptp(values) / scale)
            if relative_span >= MULTISTART_SPAN_WARNING:
                unstable.append(
                    {
                        "parameter": name,
                        "minimum": min(values),
                        "maximum": max(values),
                        "span_relative_to_allowed_range": relative_span,
                    }
                )

    metrics: dict[str, Any] = {
        "parameters_evaluated": sum(bool(item.get("independent", True)) for item in definitions.values()),
        "at_bounds": at_bounds,
        "uncertainty_to_magnitude_ratio": uncertainty_ratios,
        "high_relative_uncertainty": high_uncertainty,
        "multistart_parameter_history_available": isinstance(histories, list) and len(histories) > 1,
        "unstable_multistart_parameters": unstable,
    }
    findings: list[DiagnosticFinding] = []
    if at_bounds:
        findings.append(
            DiagnosticFinding(
                "parameters_at_bounds",
                "parameters",
                "warning",
                "One or more free fitted parameters are at configured bounds; the optimum may be constraint-limited.",
                {"parameters": at_bounds},
            )
        )
    if high_uncertainty:
        findings.append(
            DiagnosticFinding(
                "high_relative_parameter_uncertainty",
                "parameters",
                "warning",
                "One or more parameter uncertainties are large relative to their fitted magnitudes.",
                {"parameters": high_uncertainty},
            )
        )
    if unstable:
        findings.append(
            DiagnosticFinding(
                "multistart_parameter_instability",
                "parameters",
                "warning",
                "Different initialisations produce materially different parameter values within the configured model.",
                {"parameters": unstable},
            )
        )
    return metrics, tuple(findings)
