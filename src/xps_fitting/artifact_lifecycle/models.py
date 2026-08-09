"""Immutable artifact descriptors and validation report value objects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .identity import canonical_region

ARTIFACT_SCHEMA_VERSION = 1
ARTIFACT_STATES = {"candidate", "reviewed"}
CALIBRATION_STATES = {"uncalibrated", "calibrated"}


@dataclass(frozen=True)
class ArtifactDescriptor:
    """Describe the identity, provenance, and review state of a durable artifact.

    Source and configuration hashes cover the recorded experimental input and
    stored fit configuration. Paths are absolute or project-relative portable
    paths, while ``region`` uses the package's canonical core-level spelling.
    """

    artifact_id: str
    state: str
    sample: str
    region: str
    model: str
    created_at: str
    data_origin: str
    source_path: str
    source_sha256: str
    configuration_sha256: str
    review_status: str
    calibration_status: str
    source_point_count: int
    lineage: dict[str, Any] = field(default_factory=dict)
    review_record: str | None = None
    calibration_record: str | None = None
    schema_version: int = ARTIFACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Reject incomplete descriptors before they can be serialised."""
        if self.state not in ARTIFACT_STATES:
            raise ValueError(f"unsupported artifact state: {self.state}")
        if self.calibration_status not in CALIBRATION_STATES:
            raise ValueError(f"unsupported calibration state: {self.calibration_status}")
        if not self.sample or not self.region or not self.model:
            raise ValueError("artifact sample, region, and model must be non-empty")
        if len(self.source_sha256) != 64 or len(self.configuration_sha256) != 64:
            raise ValueError("artifact source and configuration SHA-256 values are required")

    def to_dict(self) -> dict[str, Any]:
        """Serialise the descriptor using the nested artifact-manifest schema."""
        data = asdict(self)
        data["source"] = {
            "path": data.pop("source_path"),
            "sha256": data.pop("source_sha256"),
            "point_count": data.pop("source_point_count"),
        }
        data["configuration"] = {"sha256": data.pop("configuration_sha256")}
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArtifactDescriptor":
        """Construct a descriptor from its nested artifact-manifest representation."""
        source = data.get("source", {})
        configuration = data.get("configuration", {})
        return cls(
            artifact_id=str(data["artifact_id"]),
            state=str(data["state"]),
            sample=str(data["sample"]),
            region=canonical_region(str(data["region"])),
            model=str(data["model"]),
            created_at=str(data["created_at"]),
            data_origin=str(data["data_origin"]),
            source_path=str(source["path"]),
            source_sha256=str(source["sha256"]),
            source_point_count=int(source["point_count"]),
            configuration_sha256=str(configuration["sha256"]),
            review_status=str(data["review_status"]),
            calibration_status=str(data["calibration_status"]),
            lineage=dict(data.get("lineage", {})),
            review_record=data.get("review_record"),
            calibration_record=data.get("calibration_record"),
            schema_version=int(data.get("schema_version", 0)),
        )


@dataclass(frozen=True)
class BundleValidationReport:
    """Collect integrity findings and publication blockers for one fit bundle.

    Energy bounds are binding energies in eV. Intensity and curve-error fields
    retain the source-defined intensity scale; no physical intensity unit is
    inferred. ``errors`` denote invalid evidence, whereas
    ``publication_reasons`` denote valid bundles that do not pass the requested
    publication gate.
    """

    bundle_path: str
    classification: str
    sample: str
    region: str
    model: str
    source_file: str
    source_sha256: str
    point_count: int
    energy_min_eV: float
    energy_max_eV: float
    intensity_min: float
    intensity_max: float
    max_abs_raw_minus_total: float
    background_min: float
    background_max: float
    component_envelope_error: float
    residual_reconstruction_error: float
    artifact_state: str
    review_status: str
    calibration_status: str
    publication_eligible: bool
    errors: tuple[str, ...] = ()
    publication_reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible mapping of all validation fields."""
        return asdict(self)

    def format_text(self) -> str:
        """Format the report as a stable, line-oriented diagnostic summary."""
        rows = [
            f"Bundle: {self.bundle_path}",
            f"Classification: {self.classification}",
            f"Sample: {self.sample or 'unknown'}",
            f"Region: {self.region or 'unknown'}",
            f"Model: {self.model or 'unknown'}",
            f"Source file: {self.source_file or 'unknown'}",
            f"Source SHA-256: {self.source_sha256 or 'missing'}",
            f"Points: {self.point_count}",
            f"Energy range: {self.energy_min_eV:.6g} to {self.energy_max_eV:.6g} eV",
            f"Intensity range: {self.intensity_min:.6g} to {self.intensity_max:.6g}",
            f"max(abs(raw - total)): {self.max_abs_raw_minus_total:.8g}",
            f"Background min/max: {self.background_min:.8g} / {self.background_max:.8g}",
            f"Component-envelope error: {self.component_envelope_error:.8g}",
            f"Residual reconstruction error: {self.residual_reconstruction_error:.8g}",
            f"Review state: {self.review_status}",
            f"Calibration state: {self.calibration_status}",
            f"Publication eligible: {'yes' if self.publication_eligible else 'no'}",
        ]
        rows.extend(f"ERROR: {message}" for message in self.errors)
        rows.extend(f"NOT PUBLICATION ELIGIBLE: {message}" for message in self.publication_reasons)
        rows.extend(f"WARNING: {message}" for message in self.warnings)
        return "\n".join(rows)
