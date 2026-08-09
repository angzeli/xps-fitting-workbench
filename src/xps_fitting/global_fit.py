"""Consensus and simultaneous constrained fitting for related spectra."""

from __future__ import annotations

import platform
from copy import deepcopy
from statistics import mean
from typing import Any, Mapping

import numpy as np
import scipy
from scipy.optimize import least_squares

from ._version import __version__
from .backgrounds import evaluate_background, get_background_model
from .configuration import FitConfig
from .diagnostics import statistics
from .global_result import GlobalFitResult, spectrum_sha256
from .models import evaluate_peak, resolve_links
from .optimiser import _independent_names, _parameter_table, fit_spectrum
from .result import FitResult
from .spectrum import Spectrum


def _free_parameter_names(config: FitConfig) -> list[str]:
    """Return the final independently optimised names for one local model."""
    if any(peak.line_shape in {"asymmetric_gaussian", "doniach_sunjic"} for peak in config.peaks):
        stage = "asymmetries"
    elif config.release_fraction:
        stage = "fractions"
    else:
        stage = "widths"
    return _independent_names(config.peaks, stage, config.release_fraction)


def _component_curves(
    energy: np.ndarray,
    config: FitConfig,
    values: dict[str, float],
) -> dict[str, np.ndarray]:
    """Evaluate each configured component after local link resolution."""
    return {peak.label: evaluate_peak(energy, peak, values) for peak in config.peaks}


def _covariance_from_jacobian(
    jacobian: np.ndarray | None,
    residual: np.ndarray,
    parameter_count: int,
) -> tuple[np.ndarray | None, bool]:
    """Estimate scaled covariance and report Jacobian rank deficiency."""
    if jacobian is None or jacobian.size == 0 or residual.size <= parameter_count:
        return None, False
    information = jacobian.T @ jacobian
    rank_deficient = bool(np.linalg.matrix_rank(information) < parameter_count)
    degrees_of_freedom = residual.size - parameter_count
    scale = float(residual @ residual) / degrees_of_freedom
    return np.linalg.pinv(information) * scale, rank_deficient


def fit_spectra_jointly(
    spectra: Mapping[str, Spectrum],
    configurations: Mapping[str, FitConfig],
    *,
    shared_parameters: tuple[str, ...],
    local_parameters: Mapping[str, tuple[str, ...]] | None = None,
    global_configuration: dict[str, Any] | None = None,
) -> GlobalFitResult:
    """Fit all spectra in one least-squares problem with exact shared values.

    Spectrum IDs define deterministic concatenation order. Shared parameter names
    use the ordinary ``<peak>.<parameter>`` form and must be independently
    optimisable in every local model. Remaining independent parameters are local
    unless an explicit per-spectrum ``local_parameters`` mapping is supplied.
    Each spectrum retains its own energy grid, component areas, and background.
    """
    spectrum_ids = list(spectra)
    if len(spectrum_ids) < 2:
        raise ValueError("global fitting requires at least two spectra")
    if set(configurations) != set(spectrum_ids):
        raise ValueError("spectra and configurations must use identical spectrum IDs")
    if not shared_parameters or len(set(shared_parameters)) != len(shared_parameters):
        raise ValueError("shared_parameters must contain unique parameter names")
    losses = {config.robust_loss for config in configurations.values()}
    if len(losses) != 1:
        raise ValueError("all local configurations must use the same robust loss")

    initial_values: dict[str, dict[str, float]] = {}
    parameter_bounds: dict[str, dict[str, tuple[float, float]]] = {}
    free_names: dict[str, list[str]] = {}
    for spectrum_id in spectrum_ids:
        values, bounds = _parameter_table(configurations[spectrum_id].peaks)
        initial_values[spectrum_id] = values
        parameter_bounds[spectrum_id] = bounds
        free_names[spectrum_id] = _free_parameter_names(configurations[spectrum_id])

    for name in shared_parameters:
        missing = [spectrum_id for spectrum_id in spectrum_ids if name not in free_names[spectrum_id]]
        if missing:
            raise ValueError(f"shared parameter {name!r} is not independently fitted in: {', '.join(missing)}")

    resolved_local_names: dict[str, tuple[str, ...]] = {}
    for spectrum_id in spectrum_ids:
        expected = [name for name in free_names[spectrum_id] if name not in shared_parameters]
        declared = tuple(expected) if local_parameters is None else tuple(local_parameters.get(spectrum_id, ()))
        if len(set(declared)) != len(declared) or set(declared) != set(expected):
            raise ValueError(
                f"local parameters for {spectrum_id!r} must declare every non-shared independent parameter"
            )
        resolved_local_names[spectrum_id] = declared

    vector_names: list[str] = []
    vector_initial: list[float] = []
    vector_lower: list[float] = []
    vector_upper: list[float] = []
    for name in shared_parameters:
        lower = max(parameter_bounds[spectrum_id][name][0] for spectrum_id in spectrum_ids)
        upper = min(parameter_bounds[spectrum_id][name][1] for spectrum_id in spectrum_ids)
        if lower > upper:
            raise ValueError(f"shared parameter {name!r} has incompatible bounds")
        initial = float(np.mean([initial_values[spectrum_id][name] for spectrum_id in spectrum_ids]))
        vector_names.append(f"shared:{name}")
        vector_initial.append(float(np.clip(initial, lower, upper)))
        vector_lower.append(float(lower))
        vector_upper.append(float(upper))
    for spectrum_id in spectrum_ids:
        for name in resolved_local_names[spectrum_id]:
            lower, upper = parameter_bounds[spectrum_id][name]
            vector_names.append(f"local:{spectrum_id}:{name}")
            vector_initial.append(initial_values[spectrum_id][name])
            vector_lower.append(float(lower))
            vector_upper.append(float(upper))

    background_models = {
        spectrum_id: get_background_model(configurations[spectrum_id].background_model.type)
        for spectrum_id in spectrum_ids
    }
    fixed_backgrounds = {
        spectrum_id: evaluate_background(
            configurations[spectrum_id].background_model,
            spectra[spectrum_id].binding_energy,
            spectra[spectrum_id].intensity,
        )
        for spectrum_id in spectrum_ids
    }
    history: list[dict[str, float | int]] = []

    def unpack(vector: np.ndarray) -> dict[str, dict[str, float]]:
        """Expand the joint vector into linked parameter maps for each spectrum."""
        shared_values = dict(zip(shared_parameters, vector[: len(shared_parameters)]))
        offset = len(shared_parameters)
        expanded: dict[str, dict[str, float]] = {}
        for spectrum_id in spectrum_ids:
            current = dict(initial_values[spectrum_id])
            current.update(shared_values)
            names = resolved_local_names[spectrum_id]
            current.update(zip(names, vector[offset : offset + len(names)]))
            offset += len(names)
            expanded[spectrum_id] = resolve_links(configurations[spectrum_id].peaks, current)
        return expanded

    def local_projection(
        spectrum_id: str,
        values: dict[str, float],
    ) -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray]:
        """Return components, local background, and physical residual."""
        spectrum = spectra[spectrum_id]
        config = configurations[spectrum_id]
        components = _component_curves(spectrum.binding_energy, config, values)
        component_sum = sum(components.values(), start=np.zeros_like(spectrum.binding_energy))
        if background_models[spectrum_id].iterative:
            background = evaluate_background(
                config.background_model,
                spectrum.binding_energy,
                spectrum.intensity - component_sum,
            )
        else:
            background = fixed_backgrounds[spectrum_id]
        return components, background, spectrum.intensity - background - component_sum

    def joint_residual(vector: np.ndarray) -> np.ndarray:
        """Concatenate physical residuals and configured width penalties."""
        expanded = unpack(vector)
        residual_blocks: list[np.ndarray] = []
        for spectrum_id in spectrum_ids:
            config = configurations[spectrum_id]
            _, _, residual = local_projection(spectrum_id, expanded[spectrum_id])
            residual_blocks.append(residual)
            if config.width_penalty > 0 and len(config.peaks) > 1:
                widths = np.array(
                    [expanded[spectrum_id][f"{peak.label}.fwhm"] for peak in config.peaks]
                )
                residual_blocks.append(np.sqrt(config.width_penalty) * np.diff(widths))
        joined = np.concatenate(residual_blocks)
        history.append({"evaluation": len(history) + 1, "rss": float(joined @ joined)})
        return joined

    raw_result = least_squares(
        joint_residual,
        np.asarray(vector_initial),
        bounds=(np.asarray(vector_lower), np.asarray(vector_upper)),
        loss=next(iter(losses)),
    )
    fitted_by_spectrum = unpack(raw_result.x)
    covariance, rank_deficient = _covariance_from_jacobian(
        raw_result.jac,
        np.asarray(raw_result.fun),
        len(vector_names),
    )
    standard_errors = (
        np.sqrt(np.maximum(np.diag(covariance), 0)) if covariance is not None else np.full(len(vector_names), np.nan)
    )
    uncertainty_by_vector_name = dict(zip(vector_names, standard_errors))

    spectrum_results: dict[str, FitResult] = {}
    physical_residuals: list[np.ndarray] = []
    local_output: dict[str, dict[str, float]] = {}
    for spectrum_id in spectrum_ids:
        spectrum = spectra[spectrum_id]
        config = configurations[spectrum_id]
        fitted = fitted_by_spectrum[spectrum_id]
        components, background, residual = local_projection(spectrum_id, fitted)
        total = spectrum.intensity - residual
        physical_residuals.append(residual)
        local_output[spectrum_id] = {
            name: float(fitted[name]) for name in resolved_local_names[spectrum_id]
        }
        uncertainties: dict[str, float | None] = {name: None for name in fitted}
        for name in free_names[spectrum_id]:
            vector_name = f"shared:{name}" if name in shared_parameters else f"local:{spectrum_id}:{name}"
            uncertainty = uncertainty_by_vector_name.get(vector_name, np.nan)
            uncertainties[name] = float(uncertainty) if np.isfinite(uncertainty) else None
        warnings: list[str] = []
        if not raw_result.success:
            warnings.append(f"Global convergence warning: {raw_result.message}")
        if rank_deficient:
            warnings.append("Global Jacobian is rank deficient; covariance may not identify all parameters.")
        local_parameter_count = len(resolved_local_names[spectrum_id]) + len(shared_parameters)
        spectrum_results[spectrum_id] = FitResult(
            energy=spectrum.binding_energy,
            raw_intensity=spectrum.intensity,
            background=background,
            components=components,
            total_fit=total,
            residual=residual,
            fitted_parameters={name: float(value) for name, value in fitted.items()},
            parameter_uncertainties=uncertainties,
            correlation_matrix={},
            fit_statistics=statistics(residual, local_parameter_count),
            warnings=warnings,
            configuration={
                **config.to_dict(),
                "global_fit": {
                    "spectrum_id": spectrum_id,
                    "shared_parameters": list(shared_parameters),
                    "local_parameters": list(resolved_local_names[spectrum_id]),
                },
            },
            metadata={**spectrum.metadata, "global_fit_spectrum_id": spectrum_id},
            convergence={
                "success": bool(raw_result.success),
                "message": str(raw_result.message),
                "evaluations": int(raw_result.nfev),
                "backend": "scipy_joint_least_squares",
            },
            software_versions={
                "xps_fitting": __version__,
                "python": platform.python_version(),
                "numpy": np.__version__,
                "scipy": scipy.__version__,
            },
        )

    combined_residual = np.concatenate(physical_residuals)
    global_statistics = statistics(combined_residual, len(vector_names))
    global_statistics["spectrum_count"] = len(spectrum_ids)
    global_warnings: list[str] = []
    if not raw_result.success:
        global_warnings.append(f"Global convergence warning: {raw_result.message}")
    if rank_deficient:
        global_warnings.append("Global Jacobian is rank deficient; covariance may not identify all parameters.")
    configuration_record = global_configuration or {
        "spectra": {spectrum_id: configurations[spectrum_id].to_dict() for spectrum_id in spectrum_ids},
        "shared_parameters": list(shared_parameters),
        "local_parameters": {
            spectrum_id: list(resolved_local_names[spectrum_id]) for spectrum_id in spectrum_ids
        },
    }
    return GlobalFitResult(
        spectrum_hashes={spectrum_id: spectrum_sha256(spectra[spectrum_id]) for spectrum_id in spectrum_ids},
        shared_parameters={
            name: float(raw_result.x[index]) for index, name in enumerate(shared_parameters)
        },
        local_parameters=local_output,
        covariance=covariance,
        covariance_parameter_order=tuple(vector_names),
        optimisation_history=history,
        spectrum_results=spectrum_results,
        fit_statistics=global_statistics,
        warnings=global_warnings,
        configuration=configuration_record,
        convergence={
            "success": bool(raw_result.success),
            "message": str(raw_result.message),
            "evaluations": int(raw_result.nfev),
            "residual_evaluations": len(history),
            "backend": "scipy_joint_least_squares",
            "optimality": float(raw_result.optimality),
            "cost": float(raw_result.cost),
        },
        software_versions={
            "xps_fitting": __version__,
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
    )


def fit_shared_shapes(
    spectra: list[Spectrum], config: FitConfig, *, shared: tuple[str, ...] = ("fwhm", "fraction")
) -> list[FitResult]:
    """Two-pass fits with consensus shape values fixed in pass two.

    Pass one fits each spectrum independently. Pass two fixes requested shape
    parameters to their pass-one arithmetic means while areas and centres remain
    spectrum-specific. This is not a simultaneous joint covariance model.
    """
    if not spectra:
        raise ValueError("at least one spectrum is required")
    unsupported = set(shared) - {"fwhm", "fraction", "asymmetry"}
    if unsupported:
        raise ValueError(f"unsupported shared parameter classes: {sorted(unsupported)}")
    # Estimate a consensus from independent fits without mutating caller inputs.
    first = [fit_spectrum(spectrum, deepcopy(config)) for spectrum in spectra]
    linked = deepcopy(config)
    for peak in linked.peaks:
        fixed = set(peak.fixed)
        for kind in shared:
            key = f"{peak.label}.{kind}"
            setattr(peak, kind, mean(result.fitted_parameters[key] for result in first))
            fixed.add(kind)
        peak.fixed = tuple(sorted(fixed))
    # Refit with consensus shapes fixed; existing centre-offset links stay exact.
    results = [fit_spectrum(spectrum, deepcopy(linked)) for spectrum in spectra]
    for result in results:
        result.metadata["global_fit_method"] = "two-pass consensus shared shapes"
        result.warnings.append("Global fit is a two-pass consensus approximation; joint covariance is not available.")
    return results
