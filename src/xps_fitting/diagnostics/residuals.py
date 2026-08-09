"""Residual metrics and conservative structure indicators for XPS fits."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats as scipy_stats

from .warnings import DiagnosticFinding

AUTOCORRELATION_WARNING = 0.35
DURBIN_WATSON_LOW = 1.2
DURBIN_WATSON_HIGH = 2.8
RELATIVE_BIAS_WARNING = 0.25
LOCAL_WINDOW_WARNING = 1.25
EDGE_MISMATCH_WARNING = 0.5
RUNS_Z_WARNING = 2.0
NORMALITY_P_WARNING = 0.01


def statistics(residual: np.ndarray, n_parameters: int) -> dict[str, float]:
    """Summarise a 1D residual using RSS-based criteria and fitted degrees of freedom.

    The reduced-chi-square field is unweighted RSS divided by degrees of freedom;
    it is not an uncertainty-weighted goodness-of-fit statistic.
    """
    values = np.asarray(residual, dtype=float)
    n = values.size
    rss = float(values @ values)
    dof = n - n_parameters
    safe = max(rss / n, np.finfo(float).tiny)
    aic = n * np.log(safe) + 2 * n_parameters
    aicc = aic + (2 * n_parameters * (n_parameters + 1) / (n - n_parameters - 1) if n > n_parameters + 1 else np.inf)
    bic = n * np.log(safe) + n_parameters * np.log(n)
    durbin_watson = float(np.diff(values) @ np.diff(values) / rss) if rss else 2.0
    signs = values >= 0
    runs = int(1 + np.count_nonzero(signs[1:] != signs[:-1])) if n else 0
    return {
        "rss": rss,
        "rms_residual": float(np.sqrt(rss / n)) if n else np.nan,
        "residual_mean": float(np.mean(values)) if n else np.nan,
        "max_abs_residual": float(np.max(np.abs(values))) if n else np.nan,
        "reduced_chi_square": rss / dof if dof > 0 else np.nan,
        "aic": float(aic),
        "aicc": float(aicc),
        "bic": float(bic),
        "durbin_watson": durbin_watson,
        "residual_runs": float(runs),
        "n_parameters": float(n_parameters),
        "n_points": float(n),
    }


def _autocorrelation(values: np.ndarray, max_lag: int) -> list[float]:
    """Return centred residual autocorrelation from lag zero through ``max_lag``."""
    centred = values - np.mean(values)
    denominator = float(centred @ centred)
    if denominator <= np.finfo(float).eps:
        return [1.0] + [0.0] * max_lag
    return [1.0] + [float(centred[:-lag] @ centred[lag:] / denominator) for lag in range(1, max_lag + 1)]


def _runs_z_score(values: np.ndarray) -> tuple[int, float]:
    """Return sign-run count and its normal-approximation z score."""
    positive = int(np.count_nonzero(values >= 0))
    negative = int(values.size - positive)
    runs = int(1 + np.count_nonzero((values[1:] >= 0) != (values[:-1] >= 0)))
    if positive == 0 or negative == 0 or values.size < 3:
        return runs, 0.0
    expected = 1.0 + 2.0 * positive * negative / values.size
    variance = (
        2.0 * positive * negative * (2.0 * positive * negative - values.size) / (values.size**2 * (values.size - 1))
    )
    return runs, float((runs - expected) / np.sqrt(variance)) if variance > 0 else 0.0


def _window_extrema(values: np.ndarray) -> tuple[int, float, float]:
    """Return a scale-aware local window and its largest signed mean residuals."""
    window = min(values.size, max(3, min(11, values.size // 10)))
    means = np.convolve(values, np.ones(window) / window, mode="valid")
    return window, float(np.max(means)), float(np.min(means))


def diagnose_residuals(
    residual: np.ndarray, *, max_lag: int = 10
) -> tuple[dict[str, Any], tuple[DiagnosticFinding, ...]]:
    """Calculate residual metrics and flag reproducible non-random structure.

    Residual values retain the source intensity scale. Pattern labels describe
    model-data mismatch only; they do not identify a missing chemical species.
    """
    values = np.asarray(residual, dtype=float)
    if values.ndim != 1 or values.size < 3 or not np.all(np.isfinite(values)):
        raise ValueError("residual diagnostics require at least three finite 1D values")
    if max_lag < 1:
        raise ValueError("max_lag must be positive")

    rmse = float(np.sqrt(np.mean(values**2)))
    mae = float(np.mean(np.abs(values)))
    maximum = float(np.max(np.abs(values)))
    mean = float(np.mean(values))
    standard_deviation = float(np.std(values, ddof=1))
    lag_limit = min(max_lag, values.size - 1)
    autocorrelation = _autocorrelation(values, lag_limit)
    rss = float(values @ values)
    durbin_watson = float(np.diff(values) @ np.diff(values) / rss) if rss else 2.0
    runs, runs_z = _runs_z_score(values)
    window, positive_window, negative_window = _window_extrema(values)
    edge_width = min(values.size // 3, max(3, values.size // 10))
    edge_mean = float(np.mean(np.concatenate((values[:edge_width], values[-edge_width:]))))
    centre_mean = float(np.mean(values[edge_width:-edge_width])) if values.size > 2 * edge_width else mean

    normality_applicable = bool(values.size >= 8 and standard_deviation > np.finfo(float).eps)
    if normality_applicable:
        skewness = float(scipy_stats.skew(values, bias=False))
        excess_kurtosis = float(scipy_stats.kurtosis(values, fisher=True, bias=False))
        jarque_bera = scipy_stats.jarque_bera(values)
        jarque_bera_statistic = float(jarque_bera.statistic)
        jarque_bera_p = float(jarque_bera.pvalue)
    else:
        skewness = 0.0
        excess_kurtosis = 0.0
        jarque_bera_statistic = 0.0
        jarque_bera_p = 1.0

    scale = max(rmse, np.finfo(float).eps)
    biased = abs(mean) / scale >= RELATIVE_BIAS_WARNING
    autocorrelated = (
        abs(autocorrelation[1]) >= AUTOCORRELATION_WARNING
        or durbin_watson < DURBIN_WATSON_LOW
        or durbin_watson > DURBIN_WATSON_HIGH
    )
    unusual_runs = abs(runs_z) >= RUNS_Z_WARNING
    localized_positive = positive_window / scale >= LOCAL_WINDOW_WARNING
    localized_negative = abs(negative_window) / scale >= LOCAL_WINDOW_WARNING
    edge_mismatch = abs(edge_mean - centre_mean) / scale >= EDGE_MISMATCH_WARNING
    non_normal = normality_applicable and (
        jarque_bera_p < NORMALITY_P_WARNING or abs(skewness) > 1.0 or abs(excess_kurtosis) > 3.0
    )
    structured = any((biased, autocorrelated, unusual_runs, localized_positive, localized_negative, edge_mismatch))

    metrics: dict[str, Any] = {
        "rmse": rmse,
        "mae": mae,
        "max_abs_residual": maximum,
        "mean_residual": mean,
        "residual_standard_deviation": standard_deviation,
        "durbin_watson": durbin_watson,
        "autocorrelation": {str(lag): value for lag, value in enumerate(autocorrelation)},
        "max_abs_autocorrelation_nonzero_lag": max(abs(value) for value in autocorrelation[1:]),
        "sign_runs": runs,
        "sign_runs_z_score": runs_z,
        "local_window_points": window,
        "max_positive_window_mean": positive_window,
        "min_negative_window_mean": negative_window,
        "edge_mean_residual": edge_mean,
        "centre_mean_residual": centre_mean,
        "normality": {
            "applicable": normality_applicable,
            "skewness": skewness,
            "excess_kurtosis": excess_kurtosis,
            "jarque_bera_statistic": jarque_bera_statistic,
            "jarque_bera_p_value": jarque_bera_p,
        },
        "structured_residual_detected": structured,
    }

    findings: list[DiagnosticFinding] = []
    if biased:
        direction = "underestimates" if mean > 0 else "overestimates"
        findings.append(
            DiagnosticFinding(
                "residual_bias",
                "residuals",
                "warning",
                f"The fitted model systematically {direction} the measured intensity on average.",
                {"mean_residual": mean, "rmse": rmse, "mean_to_rmse": mean / scale},
            )
        )
    if autocorrelated or unusual_runs:
        findings.append(
            DiagnosticFinding(
                "structured_residual_sequence",
                "residuals",
                "warning",
                "Residuals are sequentially structured; peak coverage, line shape, crop, or background may be inadequate.",
                {"lag_1_autocorrelation": autocorrelation[1], "durbin_watson": durbin_watson, "runs_z_score": runs_z},
            )
        )
    if localized_positive:
        findings.append(
            DiagnosticFinding(
                "localized_positive_residual",
                "residuals",
                "warning",
                "A localized positive residual band indicates unmodelled intensity without identifying its chemical origin.",
                {"window_points": window, "maximum_window_mean": positive_window, "rmse": rmse},
            )
        )
    if localized_negative:
        findings.append(
            DiagnosticFinding(
                "localized_negative_residual",
                "residuals",
                "warning",
                "A localized negative residual band indicates that the model exceeds the measured intensity in part of the fit window.",
                {"window_points": window, "minimum_window_mean": negative_window, "rmse": rmse},
            )
        )
    if edge_mismatch:
        findings.append(
            DiagnosticFinding(
                "edge_background_mismatch",
                "residuals",
                "warning",
                "Residual levels differ between the spectral edges and centre, which may indicate crop or background mismatch.",
                {"edge_mean_residual": edge_mean, "centre_mean_residual": centre_mean, "rmse": rmse},
            )
        )
    if non_normal:
        findings.append(
            DiagnosticFinding(
                "residual_distribution_non_normal",
                "residuals",
                "info",
                "The residual distribution departs from a normal-like shape; uncertainty summaries may be less representative.",
                {"skewness": skewness, "excess_kurtosis": excess_kurtosis, "jarque_bera_p_value": jarque_bera_p},
            )
        )
    return metrics, tuple(findings)
