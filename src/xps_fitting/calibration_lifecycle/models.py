"""Immutable records for planning and persisting sample calibration."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .._version import __version__

CALIBRATION_RECORD_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class CalibrationPlan:
    """Preview a sample-wide rigid energy shift before any files are written.

    Centres, target, and offset are binding energies in eV. ``applied_regions``
    preserves manifest iteration order so confirmation and persistence agree.
    """

    sample: str
    reference_region: str
    reference_component: str
    reference_component_label: str
    reference_center_before_eV: float
    target_energy_eV: float
    energy_offset_eV: float
    applied_regions: tuple[str, ...]
    missing_regions: tuple[str, ...]

    def format_text(self) -> str:
        """Format the proposed shift and its unchanged quantities for confirmation."""
        exact_offset = repr(self.energy_offset_eV)
        if not exact_offset.startswith("-"):
            exact_offset = "+" + exact_offset
        lines = [
            f"Exact fitted reference centre: {self.reference_center_before_eV!r} eV",
            f"Requested target:              {self.target_energy_eV!r} eV",
            f"Calculated common shift:       {exact_offset} eV",
            "",
            "This shift will be applied to:",
            *(f"- {region}" for region in self.applied_regions),
        ]
        if self.missing_regions:
            lines.extend(["", "Missing required regions:", *(f"- {region}" for region in self.missing_regions)])
        lines.extend(
            [
                "",
                "The following will not change:",
                "- intensity",
                "- background",
                "- component shapes",
                "- residuals",
                "- widths",
                "- areas",
            ]
        )
        return "\n".join(lines)


@dataclass(frozen=True)
class CalibrationRecord:
    """Persist the approved shift, rationale, and immutable artifact lineage.

    The record hashes both reviewed inputs and calibrated outputs; all energy
    fields are in eV and the explicit sign convention is stored with the record.
    """

    sample: str
    reference_region: str
    reference_component: str
    reference_component_label: str
    reference_center_before_eV: float
    target_energy_eV: float
    energy_offset_eV: float
    sign_convention: str
    applied_regions: tuple[str, ...]
    missing_regions: tuple[str, ...]
    calibration_date: str
    reviewer: str
    scientific_rationale: str
    source_reviewed_bundle_sha256: dict[str, str]
    calibrated_bundle_sha256: dict[str, str]
    software_version: str = __version__
    schema_version: int = CALIBRATION_RECORD_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible calibration record."""
        return asdict(self)


@dataclass(frozen=True)
class CalibrationOutcome:
    """Report the plan, record, and calibrated bundles created by a run."""

    plan: CalibrationPlan
    record: CalibrationRecord
    calibration_record: Path
    calibrated_bundles: dict[str, Path]
