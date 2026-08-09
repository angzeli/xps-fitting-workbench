"""Transactional persistence for calibrated sample artifact sets."""

from __future__ import annotations

import copy
import json
import shutil
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from ..artifacts import (
    ArtifactDescriptor,
    bundle_scientific_sha256,
    fit_configuration_sha256,
    portable_path,
    utc_now,
)
from ..calibration import calibrate_sample_binding_energy
from ..export import load_fit_bundle, read_fit_bundle_manifest, save_fit_bundle
from ..integrity import sha256_file
from ..sample_manifest import EXPECTED_REGIONS, load_sample_manifest, save_sample_manifest
from ..spectrum_artifacts import (
    SPECTRUM_CONFIGURATION_SHA256,
    load_spectrum_bundle,
    read_spectrum_bundle_manifest,
    save_spectrum_bundle,
)
from .models import CalibrationOutcome, CalibrationRecord
from .planning import prepare_sample_calibration
from .sources import repository_root as discover_repository_root
from .sources import reviewed_inputs
from .validation import validate_fit_pair, validate_spectrum_pair


def _patch_calibration_record_hash(bundle: Path, record_sha256: str) -> None:
    """Atomically attach the final calibration-record hash to a staged manifest."""
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifact"].setdefault("lineage", {})["calibration_record_sha256"] = record_sha256
    temporary = manifest_path.with_name(".manifest.json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)


def calibrate_reviewed_sample(
    manifest_path: str | Path,
    *,
    reference_region: str,
    reference_component: str,
    reference_component_label: str,
    reviewer: str,
    scientific_rationale: str,
    target_energy_eV: float = 284.8,
    required_regions: tuple[str, ...] = EXPECTED_REGIONS,
    allow_incomplete: bool = False,
    confirmed: bool = False,
    repository_root: str | Path | None = None,
    calibration_date: str | None = None,
) -> CalibrationOutcome:
    """Create calibrated copies only after the caller records confirmation.

    Planning and user-input gates precede all writes. Outputs are assembled and
    checked in a temporary directory, promoted in region order, and only then
    linked from the sample manifest. Any failure before promotion removes the
    temporary staging tree and leaves reviewed inputs untouched.
    """
    path = Path(manifest_path).resolve()
    plan = prepare_sample_calibration(
        path,
        reference_region=reference_region,
        reference_component=reference_component,
        reference_component_label=reference_component_label,
        target_energy_eV=target_energy_eV,
        required_regions=required_regions,
        allow_incomplete=allow_incomplete,
        repository_root=repository_root,
    )
    if not confirmed:
        raise PermissionError("calibration confirmation is required; no files were written")
    if not reviewer.strip() or not scientific_rationale.strip():
        raise ValueError("calibration requires both a reviewer and a scientific rationale")
    # Re-read active lineage after confirmation, before constructing shifted copies.
    manifest = load_sample_manifest(path)
    if manifest.calibration is not None or manifest.calibration_status == "calibrated":
        raise FileExistsError("sample calibration already exists; reviewed uncalibrated artifacts were not changed")
    root = discover_repository_root(path.parent, repository_root)
    source_paths, source_results, source_spectra = reviewed_inputs(path, manifest, root)
    calibrated_results, calibrated_spectra, numerical = calibrate_sample_binding_energy(
        source_results,
        spectra=source_spectra,
        reference_core_level=plan.reference_region,
        reference_component=plan.reference_component,
        target_eV=plan.target_energy_eV,
    )
    if not np.isclose(numerical.offset_eV, plan.energy_offset_eV, rtol=0.0, atol=1e-12):
        raise RuntimeError("calibration plan changed before persistence")
    for region in plan.applied_regions:
        if region in source_results:
            validate_fit_pair(source_results[region], calibrated_results[region], plan.energy_offset_eV)
        else:
            validate_spectrum_pair(source_spectra[region], calibrated_spectra[region], plan.energy_offset_eV)

    calibrated_directory = path.parent / "calibrated"
    calibration_record_path = path.parent / "calibration.json"
    final_bundles = {}
    for region in plan.applied_regions:
        suffix = "bundle" if region in source_results else "spectrum"
        final_bundles[region] = (
            calibrated_directory / f"{region}.review-v{manifest.active_review_versions[region]}.{suffix}"
        )
    collisions = [
        destination for destination in (*final_bundles.values(), calibration_record_path) if destination.exists()
    ]
    if collisions:
        raise FileExistsError("calibration output already exists: " + ", ".join(str(item) for item in collisions))

    timestamp = calibration_date or utc_now()
    record_reference = portable_path(calibration_record_path, root)
    staging = path.parent / f".calibration-{uuid.uuid4().hex}.tmp"
    staging.mkdir(parents=True)
    staged_bundles: dict[str, Path] = {}
    try:
        # Build and verify every calibrated bundle before promoting any output.
        for region in plan.applied_regions:
            is_fit_result = region in source_results
            source_manifest = (
                read_fit_bundle_manifest(source_paths[region])
                if is_fit_result
                else read_spectrum_bundle_manifest(source_paths[region])
            )
            source_descriptor = ArtifactDescriptor.from_dict(dict(source_manifest["artifact"]))
            calibrated_id = f"{source_descriptor.artifact_id}-calibrated"
            calibrated: Any
            if is_fit_result:
                calibrated = copy.deepcopy(calibrated_results[region])
                calibrated_configuration_sha256 = fit_configuration_sha256(calibrated)
                calibrated.metadata.update(
                    {
                        "artifact_id": calibrated_id,
                        "artifact_state": "reviewed",
                        "review_status": "reviewed",
                        "calibration_status": "calibrated",
                        "calibration_record": record_reference,
                        "configuration_sha256": calibrated_configuration_sha256,
                        "publication_eligible": True,
                    }
                )
            else:
                shifted_spectrum = calibrated_spectra[region]
                calibrated_configuration_sha256 = SPECTRUM_CONFIGURATION_SHA256
                calibrated = replace(
                    shifted_spectrum,
                    metadata={
                        **shifted_spectrum.metadata,
                        "artifact_id": calibrated_id,
                        "artifact_state": "reviewed",
                        "review_status": "reviewed",
                        "calibration_status": "calibrated",
                        "calibration_record": record_reference,
                        "publication_eligible": True,
                    },
                )
            descriptor = ArtifactDescriptor(
                artifact_id=calibrated_id,
                state="reviewed",
                sample=source_descriptor.sample,
                region=source_descriptor.region,
                model=source_descriptor.model,
                created_at=timestamp,
                data_origin=source_descriptor.data_origin,
                source_path=source_descriptor.source_path,
                source_sha256=source_descriptor.source_sha256,
                configuration_sha256=calibrated_configuration_sha256,
                review_status="reviewed",
                calibration_status="calibrated",
                source_point_count=source_descriptor.source_point_count,
                lineage={
                    **source_descriptor.lineage,
                    "parent_artifact_id": source_descriptor.artifact_id,
                    **(
                        {
                            "review_candidate_artifact_id": source_descriptor.lineage.get("parent_artifact_id"),
                            "reviewed_configuration_sha256": source_descriptor.configuration_sha256,
                        }
                        if is_fit_result
                        else {}
                    ),
                    "source_reviewed_bundle_sha256": bundle_scientific_sha256(source_paths[region]),
                    "energy_offset_eV": plan.energy_offset_eV,
                },
                review_record=source_descriptor.review_record,
                calibration_record=record_reference,
            )
            staged = staging / final_bundles[region].name
            if is_fit_result:
                save_fit_bundle(calibrated, staged, artifact=descriptor.to_dict())
                validate_fit_pair(source_results[region], load_fit_bundle(staged), plan.energy_offset_eV)
            else:
                save_spectrum_bundle(calibrated, staged, artifact=descriptor.to_dict())
                validate_spectrum_pair(source_spectra[region], load_spectrum_bundle(staged), plan.energy_offset_eV)
            staged_bundles[region] = staged

        record = CalibrationRecord(
            sample=plan.sample,
            reference_region=plan.reference_region,
            reference_component=plan.reference_component,
            reference_component_label=plan.reference_component_label,
            reference_center_before_eV=plan.reference_center_before_eV,
            target_energy_eV=plan.target_energy_eV,
            energy_offset_eV=plan.energy_offset_eV,
            sign_convention="calibrated_energy = uncalibrated_energy + energy_offset_eV",
            applied_regions=plan.applied_regions,
            missing_regions=plan.missing_regions,
            calibration_date=timestamp,
            reviewer=reviewer,
            scientific_rationale=scientific_rationale,
            source_reviewed_bundle_sha256={
                region: bundle_scientific_sha256(source_paths[region]) for region in plan.applied_regions
            },
            calibrated_bundle_sha256={
                region: bundle_scientific_sha256(staged_bundles[region]) for region in plan.applied_regions
            },
        )
        staged_record = staging / "calibration.json"
        staged_record.write_text(json.dumps(record.to_dict(), indent=2) + "\n", encoding="utf-8")
        record_sha256 = sha256_file(staged_record)
        for bundle in staged_bundles.values():
            _patch_calibration_record_hash(bundle, record_sha256)

        # Promote verified bundles and their shared record in deterministic order.
        calibrated_directory.mkdir(parents=True, exist_ok=True)
        for region, staged in staged_bundles.items():
            staged.replace(final_bundles[region])
        staged_record.replace(calibration_record_path)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    # Publish active calibrated lineage only after every artifact is durable.
    manifest.calibrated = {region: portable_path(bundle, root) for region, bundle in final_bundles.items()}
    manifest.calibration = portable_path(calibration_record_path, root)
    manifest.calibration_status = "calibrated"
    manifest.energy_offset_eV = plan.energy_offset_eV
    manifest.calibrated_at = timestamp
    manifest.updated_at = timestamp
    save_sample_manifest(manifest, path, overwrite=True)
    return CalibrationOutcome(plan, record, calibration_record_path, final_bundles)
