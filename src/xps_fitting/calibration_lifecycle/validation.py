"""Numerical invariants for rigid binding-energy calibration."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..integrity import result_arrays_equal


def validate_fit_pair(original: Any, calibrated: Any, offset_eV: float) -> None:
    """Verify that a fitted artifact changed only in binding-energy coordinates."""
    if not result_arrays_equal(original, calibrated, energy_offset=offset_eV):
        raise RuntimeError("calibration changed intensity-domain FitResult arrays")
    for name, value in original.fitted_parameters.items():
        expected = float(value) + offset_eV if name.endswith(".centre") else value
        if not np.isclose(calibrated.fitted_parameters[name], expected, rtol=0.0, atol=1e-12):
            raise RuntimeError(f"calibration changed fitted parameter incorrectly: {name}")
    for unchanged in (
        "parameter_uncertainties",
        "correlation_matrix",
        "fit_statistics",
        "warnings",
        "convergence",
        "software_versions",
    ):
        if getattr(original, unchanged) != getattr(calibrated, unchanged):
            raise RuntimeError(f"calibration changed {unchanged}")


def validate_spectrum_pair(original: Any, calibrated: Any, offset_eV: float) -> None:
    """Verify that a raw spectrum retained every intensity array exactly."""
    if not np.allclose(calibrated.binding_energy, original.binding_energy + offset_eV, rtol=0.0, atol=1e-12):
        raise RuntimeError("calibration changed a spectrum energy axis incorrectly")
    if not np.array_equal(calibrated.intensity, original.intensity):
        raise RuntimeError("calibration changed spectrum intensity")
    if original.normalised_intensity is None:
        if calibrated.normalised_intensity is not None:
            raise RuntimeError("calibration created normalised spectrum intensity")
    elif not np.array_equal(calibrated.normalised_intensity, original.normalised_intensity):
        raise RuntimeError("calibration changed normalised spectrum intensity")
