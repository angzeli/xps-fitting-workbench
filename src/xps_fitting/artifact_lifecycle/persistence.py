"""Candidate artifact construction and persistence."""

from __future__ import annotations

import copy
from pathlib import Path

from ..export import save_fit_bundle
from ..integrity import sha256_file, sha256_json, validate_result_integrity
from ..naming import safe_slug
from ..result import FitResult
from .identity import canonical_region, classify_origin, fit_configuration_sha256, portable_path, utc_now
from .models import ArtifactDescriptor


def _descriptor_for_candidate(
    result: FitResult,
    *,
    sample: str,
    region: str,
    source_path: str | Path,
    repository_root: str | Path | None,
    created_at: str | None,
) -> ArtifactDescriptor:
    """Build the immutable provenance descriptor for an experimental candidate."""
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(f"experimental source file is missing: {source}")
    if classify_origin(result.metadata.get("data_origin")) != "experimental":
        raise ValueError("candidate artifacts require explicit data_origin='experimental'")
    timestamp = created_at or utc_now()
    configuration_sha256 = fit_configuration_sha256(result)
    source_sha256 = sha256_file(source)
    identity = sha256_json(
        {
            "sample": sample,
            "region": canonical_region(region),
            "model": result.configuration.get("name", "model"),
            "source_sha256": source_sha256,
            "configuration_sha256": configuration_sha256,
            "created_at": timestamp,
        }
    )[:16]
    return ArtifactDescriptor(
        artifact_id=f"{safe_slug(sample)}-{safe_slug(region)}-{identity}",
        state="candidate",
        sample=sample,
        region=canonical_region(region),
        model=str(result.configuration.get("name") or "model"),
        created_at=timestamp,
        data_origin="experimental",
        source_path=portable_path(source, repository_root),
        source_sha256=source_sha256,
        configuration_sha256=configuration_sha256,
        review_status="candidate",
        calibration_status="uncalibrated",
        source_point_count=int(result.energy.size),
        lineage={
            "historical_result_recovered": False,
            "review_generation": "new_review",
            "replaces_unrecoverable_historical_plot": True,
        },
    )


def save_candidate_bundle(
    result: FitResult,
    directory: str | Path,
    *,
    sample: str,
    region: str,
    source_path: str | Path,
    repository_root: str | Path | None = None,
    created_at: str | None = None,
    overwrite: bool = False,
) -> dict[str, Path]:
    """Persist an experimental candidate without mutating the in-memory result."""
    validate_result_integrity(result)
    descriptor = _descriptor_for_candidate(
        result,
        sample=sample,
        region=region,
        source_path=source_path,
        repository_root=repository_root,
        created_at=created_at,
    )
    stored = copy.deepcopy(result)
    stored.metadata.update(
        {
            "artifact_id": descriptor.artifact_id,
            "artifact_state": descriptor.state,
            "review_status": descriptor.review_status,
            "calibration_status": descriptor.calibration_status,
            "publication_eligible": False,
            "sample_name": descriptor.sample,
            "region": descriptor.region,
            "source_file": descriptor.source_path,
            "source_sha256": descriptor.source_sha256,
            "configuration_sha256": descriptor.configuration_sha256,
            "artifact_created_at": descriptor.created_at,
            **descriptor.lineage,
        }
    )
    return save_fit_bundle(stored, directory, artifact=descriptor.to_dict(), overwrite=overwrite)
