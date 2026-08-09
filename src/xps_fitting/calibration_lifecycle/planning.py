"""Read-only planning for a sample-wide binding-energy calibration."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ..artifacts import canonical_region
from ..sample_manifest import EXPECTED_REGIONS, load_sample_manifest
from .models import CalibrationPlan
from .sources import repository_root as discover_repository_root
from .sources import reviewed_inputs


def prepare_sample_calibration(
    manifest_path: str | Path,
    *,
    reference_region: str,
    reference_component: str,
    reference_component_label: str,
    target_energy_eV: float = 284.8,
    required_regions: tuple[str, ...] = EXPECTED_REGIONS,
    allow_incomplete: bool = False,
    repository_root: str | Path | None = None,
) -> CalibrationPlan:
    """Validate reviewed inputs and calculate a sample-wide energy-shift plan.

    The returned plan is read-only: preparation never calibrates arrays or writes
    artifact bundles. Missing required regions block the plan unless the caller
    explicitly allows an incomplete sample.
    """
    path = Path(manifest_path).resolve()
    manifest = load_sample_manifest(path)
    root = discover_repository_root(path.parent, repository_root)
    _, results, spectra = reviewed_inputs(path, manifest, root)
    reference = canonical_region(reference_region)
    required = tuple(canonical_region(region) for region in required_regions)
    available = (*results, *spectra)
    missing = tuple(region for region in required if region not in available)
    if missing and not allow_incomplete:
        raise ValueError(
            "sample is incomplete; missing reviewed regions: "
            + ", ".join(missing)
            + "; explicitly allow an incomplete calibration to continue"
        )
    if reference not in results:
        raise KeyError(f"reviewed reference region is unavailable: {reference}")
    centre_key = f"{reference_component}.centre"
    if centre_key not in results[reference].fitted_parameters:
        raise KeyError(f"fitted reference centre is unavailable: {centre_key}")
    observed = float(results[reference].fitted_parameters[centre_key])
    if not np.isfinite(observed) or not np.isfinite(target_energy_eV):
        raise ValueError("reference and target energies must be finite")
    return CalibrationPlan(
        sample=manifest.sample,
        reference_region=reference,
        reference_component=reference_component,
        reference_component_label=reference_component_label,
        reference_center_before_eV=observed,
        target_energy_eV=float(target_energy_eV),
        energy_offset_eV=float(target_energy_eV - observed),
        applied_regions=tuple(available),
        missing_regions=missing,
    )
