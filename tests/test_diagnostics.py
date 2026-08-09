"""Exercise analyst-facing diagnostics without making chemical decisions."""

import copy
import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import numpy as np
import pytest

from xps_fitting.cli import main
from xps_fitting.configuration import FitConfig, PeakConfig
from xps_fitting.diagnostics import build_diagnostic_report, load_diagnostic_report, save_diagnostic_report
from xps_fitting.diagnostics.residuals import (
    AUTOCORRELATION_WARNING,
    DURBIN_WATSON_HIGH,
    DURBIN_WATSON_LOW,
)
from xps_fitting.export import save_fit_bundle
from xps_fitting.lineshapes import gaussian
from xps_fitting.optimiser import fit_spectrum
from xps_fitting.spectrum import Spectrum


def _configuration(*, multistart: int = 2) -> FitConfig:
    """Return one bounded Gaussian candidate for deterministic C 1s tests."""
    return FitConfig(
        "clean-c1s",
        "C 1s",
        [
            PeakConfig(
                "C-C",
                284.9,
                (284.4, 285.6),
                900.0,
                area_bounds=(100.0, 1800.0),
                fwhm=1.4,
                fwhm_bounds=(0.7, 2.2),
                line_shape="gaussian",
                fraction=0.0,
                fixed=("fraction",),
            )
        ],
        multistart=multistart,
        random_seed=17,
    )


@pytest.fixture(scope="module")
def clean_result():
    """Fit one correctly specified synthetic peak with low unstructured noise."""
    energy = np.linspace(280.0, 292.0, 241)
    background = np.linspace(15.0, 18.0, energy.size)
    rng = np.random.default_rng(23)
    noise = rng.normal(0.0, 0.04, energy.size)
    noise[[0, -1]] = 0.0
    intensity = background + gaussian(energy, 1000.0, 285.0, 1.2) + noise
    return fit_spectrum(
        Spectrum(energy, intensity, region="C 1s", metadata={"data_origin": "synthetic"}),
        _configuration(),
    )


def test_clean_synthetic_fit_has_small_unstructured_residuals(clean_result) -> None:
    report = build_diagnostic_report(clean_result, created_at="2026-08-09T00:00:00+00:00")
    residuals = report.metrics["residuals"]

    assert residuals["rmse"] < 0.08
    assert residuals["mae"] < 0.07
    assert residuals["max_abs_residual"] < 0.2
    assert abs(residuals["autocorrelation"]["1"]) < AUTOCORRELATION_WARNING
    assert DURBIN_WATSON_LOW < residuals["durbin_watson"] < DURBIN_WATSON_HIGH
    assert residuals["normality"]["applicable"] is True
    assert residuals["structured_residual_detected"] is False
    assert report.summary["chemical_correctness_assessed"] is False
    assert "chemical correctness" in report.summary["interpretation"]


def test_misspecified_model_flags_localized_and_sequential_structure() -> None:
    energy = np.linspace(280.0, 292.0, 241)
    background = np.linspace(15.0, 18.0, energy.size)
    intensity = background + gaussian(energy, 1000.0, 285.0, 1.2) + gaussian(energy, 450.0, 288.1, 1.0)
    result = fit_spectrum(Spectrum(energy, intensity, region="C 1s"), _configuration(multistart=1))
    report = build_diagnostic_report(result, created_at="2026-08-09T00:00:00+00:00")
    codes = {warning.code for warning in report.warnings}
    residuals = report.metrics["residuals"]

    assert residuals["structured_residual_detected"] is True
    assert (
        abs(residuals["autocorrelation"]["1"]) >= AUTOCORRELATION_WARNING
        or residuals["durbin_watson"] <= DURBIN_WATSON_LOW
        or residuals["durbin_watson"] >= DURBIN_WATSON_HIGH
    )
    assert "structured_residual_sequence" in codes
    assert "localized_positive_residual" in codes
    assert report.summary["chemical_correctness_assessed"] is False


def test_correlations_boundaries_and_multistart_instability_are_flagged(clean_result) -> None:
    result = copy.deepcopy(clean_result)
    result.correlation_matrix = {
        "C-C.area": {"C-C.area": 1.0, "C-C.fwhm": 0.98},
        "C-C.fwhm": {"C-C.area": 0.98, "C-C.fwhm": 1.0},
    }
    result.configuration["peaks"][0]["centre_bounds"] = [
        result.fitted_parameters["C-C.centre"],
        285.6,
    ]
    histories = copy.deepcopy(result.convergence["multistart_parameters"])
    histories[0]["C-C.fwhm"] = 0.8
    histories[1]["C-C.fwhm"] = 2.0
    result.convergence["multistart_parameters"] = histories

    report = build_diagnostic_report(result, created_at="2026-08-09T00:00:00+00:00")
    codes = {warning.code for warning in report.warnings}

    assert "extreme_parameter_correlation" in codes
    assert "parameters_at_bounds" in codes
    assert "multistart_parameter_instability" in codes
    assert report.metrics["correlations"]["extremely_correlated_pairs"][0]["correlation"] == 0.98


def test_overlap_redundancy_and_open_bounds_are_flagged(clean_result) -> None:
    result = copy.deepcopy(clean_result)
    original = result.components["C-C"].copy()
    result.components["C-C"] = 0.999 * original
    result.components["duplicate"] = 0.001 * original
    result.fitted_parameters.update(
        {
            "duplicate.area": result.fitted_parameters["C-C.area"] * 0.001,
            "duplicate.centre": result.fitted_parameters["C-C.centre"],
            "duplicate.fwhm": result.fitted_parameters["C-C.fwhm"],
            "duplicate.fraction": 0.0,
        }
    )
    result.configuration["peaks"].append(
        {
            "label": "duplicate",
            "centre": result.fitted_parameters["C-C.centre"],
            "centre_bounds": [284.4, 285.6],
            "area": result.fitted_parameters["duplicate.area"],
            "area_bounds": [0.0, None],
            "fwhm": result.fitted_parameters["duplicate.fwhm"],
            "fwhm_bounds": [0.7, 2.2],
            "line_shape": "gaussian",
            "fraction": 0.0,
            "fraction_bounds": [0.0, 1.0],
            "fixed": ["fraction"],
        }
    )
    report = build_diagnostic_report(result, created_at="2026-08-09T00:00:00+00:00")
    codes = {warning.code for warning in report.warnings}

    assert {"small_area_components", "high_component_overlap", "weak_parameter_constraints"} <= codes
    assert report.metrics["model_complexity"]["potentially_redundant_components"] == ("duplicate",)


def test_diagnostic_artifact_is_immutable_reproducible_and_cli_writable(clean_result, tmp_path, capsys) -> None:
    bundle = tmp_path / "clean.bundle"
    save_fit_bundle(clean_result, bundle)
    timestamp = "2026-08-09T00:00:00+00:00"
    first = build_diagnostic_report(clean_result, source_bundle=bundle, created_at=timestamp)
    second = build_diagnostic_report(clean_result, source_bundle=bundle, created_at=timestamp)
    first_paths = save_diagnostic_report(first, tmp_path / "first")
    second_paths = save_diagnostic_report(second, tmp_path / "second")

    assert first.to_dict() == second.to_dict()
    assert first_paths["json"].read_bytes() == second_paths["json"].read_bytes()
    assert first_paths["markdown"].read_bytes() == second_paths["markdown"].read_bytes()
    assert load_diagnostic_report(first_paths["json"]).to_dict() == first.to_dict()
    assert len(first.source_fit_result_sha256) == len(first.configuration_sha256) == 64
    assert first.source_fit_bundle_sha256 is not None and len(first.source_fit_bundle_sha256) == 64
    with pytest.raises(FrozenInstanceError):
        first.artifact_id = "changed"
    with pytest.raises(TypeError):
        first.metrics["changed"] = True

    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "cli"
    assert (
        main(
            [
                "--project",
                str(root),
                "diagnose",
                str(bundle),
                "--output-dir",
                str(output),
                "--output-name",
                "diagnostics",
            ]
        )
        == 0
    )
    cli_output = json.loads(capsys.readouterr().out)
    assert cli_output["summary"]["chemical_correctness_assessed"] is False
    assert (output / "diagnostics.json").is_file()
    assert (output / "diagnostics.md").is_file()
