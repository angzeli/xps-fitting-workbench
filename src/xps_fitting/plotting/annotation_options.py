"""Semantic labels and validated configuration for peak annotations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from ..result import FitResult

COMPONENT_DISPLAY_LABELS = {
    "aromatic_C-C_C=C": "Aromatic C=C/C–C",
    "C-N_C-Cl": "C–N/C–Cl",
    "imide_N-C=O": "Imide N–C=O",
    "acid_O-C=O": "Carboxylic O–C=O",
    "pi-pi_star": r"$\pi$–$\pi^{*}$ satellite",
    "carbonyl_O": "Carbonyl O",
    "imide_carbonyl_O": "Imide C=O",
    "acid_carbonyl_O": "Acid C=O",
    "acid_hydroxyl_OH": "Acid O–H",
    "methoxy_C": "Methoxy C",
    "methoxy_O": "Methoxy O",
    "C-N_C-Cl_methoxy_C": "C–N/C–Cl/methoxy C",
}
PDI_H_C1S_LABELS = COMPONENT_DISPLAY_LABELS

SEMANTIC_ANNOTATION_DEFAULTS: dict[str, dict[str, object]] = {
    "C-N_C-Cl_methoxy_C": {
        "offset_points": (-20.0, 16.0),
        "connector": True,
        "horizontal_alignment": "right",
        "vertical_alignment": "bottom",
    },
    "methoxy_C": {
        "offset_points": (-18.0, 16.0),
        "connector": True,
        "horizontal_alignment": "right",
        "vertical_alignment": "bottom",
    },
    "methoxy_O": {
        "offset_points": (0.0, 16.0),
        "connector": True,
        "horizontal_alignment": "center",
        "vertical_alignment": "bottom",
    },
}

_HORIZONTAL_ALIGNMENTS = frozenset({"left", "center", "right"})
_VERTICAL_ALIGNMENTS = frozenset({"bottom", "center", "top"})
_PEAK_ANNOTATION_KEYS = frozenset({"offset_points", "connector", "horizontal_alignment", "vertical_alignment"})


@dataclass(frozen=True)
class PeakAnnotationOptions:
    """Hold point offsets, connector choice, and text alignment.

    Offsets and connector limits are measured in display points, independently
    of binding-energy and intensity data coordinates.
    """

    offset_points: tuple[float, float]
    connector: bool
    horizontal_alignment: str
    vertical_alignment: str


def validate_peak_annotation_options(
    options_by_label: Mapping[str, Mapping[str, object]],
    *,
    default_connector: bool,
    max_connector_points: float,
) -> dict[str, PeakAnnotationOptions]:
    """Validate exact per-component placement without changing label ordering."""
    normalised: dict[str, PeakAnnotationOptions] = {}
    for label, options in options_by_label.items():
        unknown = set(options) - _PEAK_ANNOTATION_KEYS
        if unknown:
            raise ValueError(f"unknown peak annotation option(s) for {label!r}: {', '.join(sorted(unknown))}")
        raw_offset = options.get("offset_points", (0.0, 0.0))
        if not isinstance(raw_offset, (list, tuple)) or len(raw_offset) != 2:
            raise ValueError(f"peak annotation offset for {label!r} must contain two finite values")
        raw_x, raw_y = raw_offset
        if any(isinstance(value, bool) for value in (raw_x, raw_y)):
            raise ValueError(f"peak annotation offset for {label!r} must contain two finite values")
        offset = (float(raw_x), float(raw_y))
        if not all(np.isfinite(value) for value in offset):
            raise ValueError(f"peak annotation offset for {label!r} must contain two finite values")
        connector = options.get("connector", default_connector)
        if not isinstance(connector, bool):
            raise ValueError(f"peak annotation connector for {label!r} must be true or false")
        if connector and float(np.hypot(*offset)) > max_connector_points:
            raise ValueError(
                f"peak annotation connector for {label!r} exceeds the {max_connector_points:g}-point limit"
            )
        horizontal_alignment = options.get("horizontal_alignment", "center")
        vertical_alignment = options.get("vertical_alignment", "bottom")
        if horizontal_alignment not in _HORIZONTAL_ALIGNMENTS:
            raise ValueError(f"invalid peak annotation horizontal alignment for {label!r}")
        if vertical_alignment not in _VERTICAL_ALIGNMENTS:
            raise ValueError(f"invalid peak annotation vertical alignment for {label!r}")
        normalised[label] = PeakAnnotationOptions(
            offset_points=offset,
            connector=connector,
            horizontal_alignment=str(horizontal_alignment),
            vertical_alignment=str(vertical_alignment),
        )
    return normalised


def with_semantic_annotation_defaults(
    annotation_options: Mapping[str, Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    """Merge recipe options over assignment-specific placement defaults."""
    merged = {label: dict(options) for label, options in SEMANTIC_ANNOTATION_DEFAULTS.items()}
    for label, options in annotation_options.items():
        merged[label] = {**merged.get(label, {}), **options}
    return merged


def statistics_text(result: FitResult) -> str:
    """Format available model-selection statistics as a compact multiline label."""
    parts = []
    for key, label in (("aicc", "AICc"), ("bic", "BIC"), ("reduced_chi_square", r"$\chi_\nu^2$")):
        if key in result.fit_statistics:
            parts.append(f"{label} = {result.fit_statistics[key]:.3g}")
    return "\n".join(parts)
