"""Resolve and validate reviewed artifacts used as calibration inputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..artifact_lifecycle.provenance import discover_project_root, resolve_recorded_path
from ..artifacts import canonical_region, validate_fit_bundle
from ..export import load_fit_bundle
from ..sample_manifest import SampleManifest
from ..spectrum_artifacts import load_spectrum_bundle, validate_spectrum_bundle


def repository_root(anchor: Path, explicit: str | Path | None) -> Path | None:
    """Prefer an explicit project root, then discover one from ``anchor``."""
    return discover_project_root(anchor, explicit)


def resolve_path(value: str, anchor: Path, project_root: Path | None) -> Path:
    """Resolve an artifact path by absolute, project, then manifest location."""
    roots = [project_root] if project_root is not None else []
    roots.append(anchor)
    resolved = resolve_recorded_path(value, relative_roots=roots)
    if resolved is not None:
        return resolved
    raise FileNotFoundError(f"artifact path from sample manifest does not resolve: {value}")


def reviewed_inputs(
    manifest_path: Path,
    manifest: SampleManifest,
    project_root: Path | None,
) -> tuple[dict[str, Path], dict[str, Any], dict[str, Any]]:
    """Load active reviewed fit and raw-spectrum bundles after lineage validation."""
    paths: dict[str, Path] = {}
    results: dict[str, Any] = {}
    spectra: dict[str, Any] = {}
    for region, value in manifest.reviewed_uncalibrated.items():
        canonical = canonical_region(region)
        bundle = resolve_path(value, manifest_path.parent, project_root)
        raw_manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        report: Any
        if raw_manifest.get("format") == "xps-fitting-workbench-fit-bundle":
            report = validate_fit_bundle(bundle, repository_root=project_root)
            results[canonical] = load_fit_bundle(bundle)
        elif raw_manifest.get("format") == "xps-fitting-workbench-spectrum-bundle":
            report = validate_spectrum_bundle(bundle, repository_root=project_root)
            spectra[canonical] = load_spectrum_bundle(bundle)
        else:
            raise ValueError(f"unsupported active reviewed artifact: {bundle}")
        if report.errors or not report.publication_eligible:
            reasons = (*report.errors, *report.publication_reasons)
            raise ValueError(f"active reviewed {canonical} bundle is invalid:\n" + "\n".join(reasons))
        if report.sample != manifest.sample or report.calibration_status != "uncalibrated":
            raise ValueError(f"active reviewed {canonical} bundle has inconsistent sample or calibration state")
        paths[canonical] = bundle
    return paths, results, spectra
