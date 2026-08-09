"""Immutable analyst-facing findings produced by numerical diagnostics."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np

from ..result import FitResult

ASYMMETRIC_LINE_SHAPES = {"asymmetric_gaussian", "doniach_sunjic"}
POINTS_PER_FLEXIBLE_PARAMETER_WARNING = 10.0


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


def diagnose_scientific_safeguards(
    result: FitResult,
) -> tuple[dict[str, Any], tuple[DiagnosticFinding, ...]]:
    """Flag unsupported asymmetry and data-poor flexible models.

    These safeguards only request analyst review. They neither infer a chemical
    assignment nor reject an advanced model.
    """
    peaks = list(result.configuration.get("peaks", []))
    advanced = [peak for peak in peaks if peak.get("line_shape") in ASYMMETRIC_LINE_SHAPES]
    unjustified = [
        str(peak.get("label", ""))
        for peak in advanced
        if not str(peak.get("asymmetry_justification") or "").strip()
    ]
    fitted_names = set(result.fitted_parameters)
    free_parameter_names: list[str] = []
    seen_width_groups: set[str] = set()
    seen_fraction_groups: set[str] = set()
    for peak in peaks:
        label = str(peak.get("label", ""))
        fixed = set(peak.get("fixed", []))
        for parameter in ("area", "centre", "fwhm"):
            name = f"{label}.{parameter}"
            independent = name in fitted_names and parameter not in fixed
            if parameter == "area" and peak.get("area_ratio_to"):
                independent = False
            elif parameter == "centre" and peak.get("centre_offset_from"):
                independent = False
            elif parameter == "fwhm" and peak.get("width_group"):
                group = str(peak["width_group"])
                independent = independent and group not in seen_width_groups
                seen_width_groups.add(group)
            if independent:
                free_parameter_names.append(name)
        if (
            peak.get("line_shape") == "pseudo_voigt"
            and result.configuration.get("release_fraction", False)
            and "fraction" not in fixed
        ):
            group = str(peak.get("fraction_group") or "")
            if not group or group not in seen_fraction_groups:
                free_parameter_names.append(f"{label}.fraction")
            if group:
                seen_fraction_groups.add(group)
        if peak.get("line_shape") in ASYMMETRIC_LINE_SHAPES and "asymmetry" not in fixed:
            free_parameter_names.append(f"{label}.asymmetry")
    points_per_parameter = len(result.energy) / max(len(free_parameter_names), 1)
    excessive_flexibility = bool(
        advanced and points_per_parameter < POINTS_PER_FLEXIBLE_PARAMETER_WARNING
    )

    metrics: dict[str, Any] = {
        "advanced_asymmetric_peak_count": len(advanced),
        "unjustified_asymmetric_peaks": sorted(unjustified),
        "free_parameter_count": len(free_parameter_names),
        "points_per_free_parameter": points_per_parameter,
        "excessive_flexibility_flag": excessive_flexibility,
        "chemical_correctness_assessed": False,
    }
    findings: list[DiagnosticFinding] = []
    if unjustified:
        findings.append(
            DiagnosticFinding(
                "asymmetric_model_without_justification",
                "scientific_safeguards",
                "warning",
                "One or more asymmetric peak models lack a recorded analyst justification.",
                {"peaks": sorted(unjustified)},
            )
        )
    if excessive_flexibility:
        findings.append(
            DiagnosticFinding(
                "excessive_shape_flexibility",
                "scientific_safeguards",
                "warning",
                "The advanced model has fewer than 10 data points per free parameter and may overfit these data.",
                {
                    "free_parameter_count": len(free_parameter_names),
                    "points_per_free_parameter": points_per_parameter,
                },
            )
        )
    return metrics, tuple(findings)
