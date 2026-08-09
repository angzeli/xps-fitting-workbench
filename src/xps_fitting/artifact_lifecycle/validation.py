"""Fit-bundle integrity, provenance, review, and publication validation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..export import load_fit_bundle, read_fit_bundle_manifest
from ..integrity import result_identity_metrics, sha256_file, validate_result_integrity
from ..result import FitResult
from .identity import canonical_region, classify_origin, fit_configuration_sha256
from .models import ArtifactDescriptor, BundleValidationReport
from .provenance import resolve_recorded_file


def _resolve_source(path: str, bundle: Path, repository_root: str | Path | None) -> Path | None:
    """Resolve recorded provenance using absolute, project, then bundle roots."""
    source = Path(path)
    roots = []
    if repository_root is not None:
        roots.append(Path(repository_root))
    roots.extend(parent for parent in bundle.resolve().parents if (parent / "project.yaml").is_file())
    roots.append(bundle.parent)
    return resolve_recorded_file(source, relative_roots=roots)


def validate_fit_bundle(
    directory: str | Path,
    *,
    require_calibrated: bool = False,
    repository_root: str | Path | None = None,
) -> BundleValidationReport:
    """Audit stored arrays and lineage, then derive publication eligibility.

    Validation preserves the diagnostic order: descriptor and numerical checks,
    identity/provenance checks, review evidence, then calibration evidence. The
    returned metrics compare curves in their stored source-defined intensity
    scale and report binding-energy limits in eV.
    """
    bundle = Path(directory).resolve()
    manifest = read_fit_bundle_manifest(bundle)
    result = load_fit_bundle(bundle)
    errors: list[str] = []
    publication_reasons: list[str] = []
    warnings: list[str] = list(result.warnings)
    artifact_data = manifest.get("artifact")
    descriptor: ArtifactDescriptor | None = None
    # Establish whether the manifest supplies a structurally valid artifact record.
    if artifact_data is None:
        publication_reasons.append("legacy bundle has no scientific artifact descriptor")
    else:
        try:
            descriptor = ArtifactDescriptor.from_dict(dict(artifact_data))
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"invalid artifact descriptor: {exc}")
    classification = classify_origin(result.metadata.get("data_origin"))
    if classification != "experimental":
        publication_reasons.append(f"data origin is {classification}, not experimental")
    try:
        validate_result_integrity(result)
    except ValueError as exc:
        errors.append(str(exc))
    if np.allclose(result.raw_intensity, result.total_fit, rtol=1e-10, atol=1e-12):
        publication_reasons.append("raw_intensity is identical to total_fit")
    background_span = float(np.ptp(result.background))
    background_scale = max(float(np.max(np.abs(result.background))), 1.0)
    if background_span <= 1e-10 * background_scale:
        publication_reasons.append("background is absent or numerically trivial")
    if not result.components:
        errors.append("bundle has no fitted component arrays")
    missing_centres = [label for label in result.components if f"{label}.centre" not in result.fitted_parameters]
    if missing_centres:
        errors.append("missing fitted centres: " + ", ".join(sorted(missing_centres)))
    sample = str(result.metadata.get("sample_name") or "")
    region = canonical_region(str(result.metadata.get("region") or result.configuration.get("region") or ""))
    model = str(result.configuration.get("name") or "")
    source_file = str(result.metadata.get("source_file") or "")
    source_sha256 = str(result.metadata.get("source_sha256") or "")
    state = "legacy"
    review_status = str(result.metadata.get("review_status") or "legacy")
    calibration_status = str(result.metadata.get("calibration_status") or "unknown")
    # Cross-check stored scientific identity before following review/calibration links.
    if descriptor is not None:
        state = descriptor.state
        if sample != descriptor.sample:
            errors.append("sample identity differs between metadata and manifest")
        if region != descriptor.region:
            errors.append("region identity differs between metadata and manifest")
        if model != descriptor.model:
            errors.append("model identity differs between configuration and manifest")
        if descriptor.configuration_sha256 != fit_configuration_sha256(result):
            errors.append("configuration SHA-256 does not match stored configuration")
        resolved_source = _resolve_source(descriptor.source_path, bundle, repository_root)
        if resolved_source is None:
            errors.append("source file does not resolve from recorded provenance")
        elif sha256_file(resolved_source) != descriptor.source_sha256:
            errors.append("source SHA-256 does not match the recorded raw file")
        if descriptor.source_point_count != result.energy.size:
            errors.append("point count differs from the artifact source record")
        source_file = descriptor.source_path
        source_sha256 = descriptor.source_sha256
        review_status = descriptor.review_status
        calibration_status = descriptor.calibration_status
        if state != "reviewed" or review_status != "reviewed":
            publication_reasons.append("artifact has not been scientifically reviewed")
        if state == "reviewed" and not descriptor.review_record:
            errors.append("reviewed artifact has no review record")
        elif state == "reviewed" and descriptor.review_record:
            resolved_review = _resolve_source(descriptor.review_record, bundle, repository_root)
            if resolved_review is None:
                errors.append("review record does not resolve from artifact provenance")
            else:
                expected_review_sha256 = descriptor.lineage.get("review_record_sha256")
                if not expected_review_sha256:
                    errors.append("review record SHA-256 is missing from artifact lineage")
                elif sha256_file(resolved_review) != expected_review_sha256:
                    errors.append("review record SHA-256 does not match the artifact lineage")
                try:
                    review = json.loads(resolved_review.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    errors.append(f"review record is unreadable: {exc}")
                else:
                    if review.get("decision") != "accepted" or review.get("review_status") != "reviewed":
                        errors.append("review record does not contain an accepted decision")
                    if (
                        review.get("sample") != descriptor.sample
                        or canonical_region(str(review.get("region"))) != region
                    ):
                        errors.append("review record sample or region does not match the bundle")
                    if review.get("selected_model") != descriptor.model:
                        errors.append("review record model does not match the bundle")
                    if review.get("source_sha256") != descriptor.source_sha256:
                        errors.append("review record source SHA-256 does not match the bundle")
                    reviewed_configuration_sha256 = descriptor.lineage.get(
                        "reviewed_configuration_sha256", descriptor.configuration_sha256
                    )
                    if review.get("configuration_sha256") != reviewed_configuration_sha256:
                        errors.append("review record configuration SHA-256 does not match the bundle")
                    parent_id = descriptor.lineage.get(
                        "review_candidate_artifact_id", descriptor.lineage.get("parent_artifact_id")
                    )
                    if review.get("candidate_artifact_id") != parent_id:
                        errors.append("review record candidate lineage does not match the bundle")
        if require_calibrated and calibration_status != "calibrated":
            publication_reasons.append("publication workflow requires a calibrated reviewed artifact")
        if calibration_status == "calibrated" and not descriptor.calibration_record:
            errors.append("calibrated artifact has no calibration record")
        elif calibration_status == "calibrated" and descriptor.calibration_record:
            resolved_calibration = _resolve_source(descriptor.calibration_record, bundle, repository_root)
            if resolved_calibration is None:
                errors.append("calibration record does not resolve from artifact provenance")
            else:
                expected_calibration_sha256 = descriptor.lineage.get("calibration_record_sha256")
                if not expected_calibration_sha256:
                    errors.append("calibration record SHA-256 is missing from artifact lineage")
                elif sha256_file(resolved_calibration) != expected_calibration_sha256:
                    errors.append("calibration record SHA-256 does not match the artifact lineage")
                try:
                    calibration = json.loads(resolved_calibration.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    errors.append(f"calibration record is unreadable: {exc}")
                else:
                    calibration_metadata = result.metadata.get("binding_energy_calibration", {})
                    if calibration.get("sample") != descriptor.sample:
                        errors.append("calibration record sample does not match the bundle")
                    if descriptor.region not in calibration.get("applied_regions", []):
                        errors.append("calibration record does not include the bundle region")
                    if calibration.get("energy_offset_eV") != calibration_metadata.get("offset_eV"):
                        errors.append("calibration record offset does not match bundle metadata")
    metrics = result_identity_metrics(result)
    return BundleValidationReport(
        bundle_path=str(bundle),
        classification=classification,
        sample=sample,
        region=region,
        model=model,
        source_file=source_file,
        source_sha256=source_sha256,
        point_count=int(result.energy.size),
        energy_min_eV=float(np.min(result.energy)),
        energy_max_eV=float(np.max(result.energy)),
        intensity_min=float(np.min(result.raw_intensity)),
        intensity_max=float(np.max(result.raw_intensity)),
        max_abs_raw_minus_total=float(np.max(np.abs(result.raw_intensity - result.total_fit))),
        background_min=float(np.min(result.background)),
        background_max=float(np.max(result.background)),
        component_envelope_error=metrics["max_abs_component_envelope_error"],
        residual_reconstruction_error=metrics["max_abs_residual_reconstruction_error"],
        artifact_state=state,
        review_status=review_status,
        calibration_status=calibration_status,
        publication_eligible=not errors and not publication_reasons,
        errors=tuple(errors),
        publication_reasons=tuple(publication_reasons),
        warnings=tuple(warnings),
    )


def load_publication_bundle(
    directory: str | Path,
    *,
    require_calibrated: bool = True,
    repository_root: str | Path | None = None,
) -> tuple[FitResult, BundleValidationReport]:
    """Load a result only after it passes the strict final-publication gate."""
    report = validate_fit_bundle(
        directory,
        require_calibrated=require_calibrated,
        repository_root=repository_root,
    )
    if not report.publication_eligible:
        reasons = (*report.errors, *report.publication_reasons)
        raise ValueError("bundle is not publication eligible:\n" + "\n".join(reasons))
    return load_fit_bundle(directory), report
