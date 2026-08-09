"""Regression tests for versioned backgrounds and asymmetric peak models."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from xps_fitting.backgrounds import resolve_background_config, tougaard
from xps_fitting.configuration import FitConfig, PeakConfig
from xps_fitting.diagnostics import build_diagnostic_report
from xps_fitting.export import load_fit_bundle, save_fit_bundle
from xps_fitting.integrity import sha256_json
from xps_fitting.lineshapes import asymmetric_gaussian, doniach_sunjic, gaussian, lorentzian
from xps_fitting.optimiser import fit_spectrum
from xps_fitting.spectrum import Spectrum


def _integral(x: np.ndarray, y: np.ndarray) -> float:
    """Integrate samples with the trapezoid rule without a NumPy-version dependency."""
    return float(np.sum(0.5 * (y[:-1] + y[1:]) * np.diff(x)))


def test_symmetric_case_is_recovered_without_asymmetric_flexibility() -> None:
    energy = np.linspace(280.0, 292.0, 241)
    intensity = np.linspace(8.0, 10.0, energy.size) + gaussian(energy, 800.0, 285.2, 1.3)
    config = FitConfig(
        "symmetric-c1s",
        "C 1s",
        [
            PeakConfig(
                "C-C",
                285.0,
                (284.5, 285.8),
                700.0,
                area_bounds=(400.0, 1200.0),
                fwhm=1.1,
                fwhm_bounds=(0.7, 2.0),
                line_shape="gaussian",
                fixed=("fraction",),
            )
        ],
    )

    result = fit_spectrum(Spectrum(energy, intensity), config, backend="scipy")

    assert result.fit_statistics["rms_residual"] < 1e-7
    assert result.fitted_parameters["C-C.area"] == pytest.approx(800.0, rel=1e-6)
    assert result.fitted_parameters["C-C.centre"] == pytest.approx(285.2, abs=1e-6)
    assert result.fitted_parameters["C-C.fwhm"] == pytest.approx(1.3, rel=1e-6)
    np.testing.assert_allclose(
        asymmetric_gaussian(energy, 800.0, 285.2, 1.3, 0.0),
        gaussian(energy, 800.0, 285.2, 1.3),
    )


def test_asymmetric_gaussian_recovers_parameters_and_removes_residual_structure() -> None:
    energy = np.linspace(280.0, 292.0, 241)
    rng = np.random.default_rng(123)
    noise = rng.normal(0.0, 0.02, energy.size)
    noise[[0, -1]] = 0.0
    intensity = np.linspace(8.0, 10.0, energy.size) + asymmetric_gaussian(energy, 800.0, 285.2, 1.3, 0.32) + noise

    def configuration(line_shape: str) -> FitConfig:
        advanced = (
            {
                "asymmetry": 0.12,
                "asymmetry_bounds": (0.0, 0.6),
                "asymmetry_justification": "A reproducible high-binding-energy tail remains with symmetric models.",
            }
            if line_shape == "asymmetric_gaussian"
            else {}
        )
        return FitConfig(
            line_shape,
            "C 1s",
            [
                PeakConfig(
                    "C-C",
                    285.0,
                    (284.5, 285.8),
                    700.0,
                    area_bounds=(400.0, 1200.0),
                    fwhm=1.1,
                    fwhm_bounds=(0.7, 2.0),
                    line_shape=line_shape,
                    fixed=("fraction",),
                    **advanced,
                )
            ],
        )

    symmetric = fit_spectrum(Spectrum(energy, intensity), configuration("gaussian"), backend="scipy")
    asymmetric = fit_spectrum(Spectrum(energy, intensity), configuration("asymmetric_gaussian"), backend="scipy")
    symmetric_report = build_diagnostic_report(symmetric, created_at="2026-08-09T00:00:00+00:00")
    asymmetric_report = build_diagnostic_report(asymmetric, created_at="2026-08-09T00:00:00+00:00")

    assert asymmetric.fit_statistics["rms_residual"] < 0.01 * symmetric.fit_statistics["rms_residual"]
    assert asymmetric.fitted_parameters["C-C.asymmetry"] == pytest.approx(0.32, abs=0.002)
    assert asymmetric.fitted_parameters["C-C.centre"] == pytest.approx(285.2, abs=0.002)
    assert symmetric_report.metrics["residuals"]["structured_residual_detected"] is True
    assert asymmetric_report.metrics["residuals"]["structured_residual_detected"] is False
    assert asymmetric_report.summary["chemical_correctness_assessed"] is False


def test_tougaard_case_improves_fit_and_records_versioned_parameters() -> None:
    energy = np.linspace(280.0, 300.0, 201)
    component = gaussian(energy, 600.0, 285.0, 1.2)
    intensity = component + 6.0
    for _ in range(20):
        intensity = component + tougaard(energy, intensity, b=1200.0, c=800.0, offset=6.0)

    def configuration(background: str | dict[str, object]) -> FitConfig:
        return FitConfig(
            "tougaard-c1s",
            "C 1s",
            [
                PeakConfig(
                    "C-C",
                    285.1,
                    (284.5, 285.5),
                    550.0,
                    area_bounds=(300.0, 900.0),
                    fwhm=1.0,
                    fwhm_bounds=(0.7, 1.8),
                    line_shape="gaussian",
                    fixed=("fraction",),
                )
            ],
            background=background,
        )

    simple = fit_spectrum(Spectrum(energy, intensity), configuration("linear"), backend="scipy")
    background_specification: dict[str, object] = {
        "type": "tougaard",
        "parameters": {"b": 1200.0, "c": 800.0, "offset": 6.0},
    }
    first = fit_spectrum(Spectrum(energy, intensity), configuration(background_specification), backend="scipy")
    second = fit_spectrum(Spectrum(energy, intensity), configuration(background_specification), backend="scipy")
    replaced = replace(configuration(background_specification), multistart=2)

    assert first.fit_statistics["rms_residual"] < 0.01 * simple.fit_statistics["rms_residual"]
    assert first.fitted_parameters["C-C.area"] == pytest.approx(600.0, rel=1e-6)
    assert first.fitted_parameters["C-C.centre"] == pytest.approx(285.0, abs=1e-6)
    assert first.fitted_parameters["C-C.fwhm"] == pytest.approx(1.2, rel=1e-6)
    assert first.configuration["background"] == {
        "type": "tougaard",
        "parameters": {"b": 1200.0, "c": 800.0, "offset": 6.0},
        "implementation_version": "1",
    }
    assert replaced.to_dict()["background"] == first.configuration["background"]
    assert first.to_dict() == second.to_dict()
    assert sha256_json(first.to_dict()) == sha256_json(second.to_dict())


def test_doniach_sunjic_is_finite_window_normalised_and_serialised() -> None:
    energy = np.linspace(275.0, 305.0, 601)
    symmetric = doniach_sunjic(energy, 12.0, 285.0, 1.2, 0.0)
    asymmetric = doniach_sunjic(energy, 12.0, 285.0, 1.2, 0.2)
    reference = lorentzian(energy, 1.0, 285.0, 1.2)
    reference *= 12.0 / _integral(energy, reference)
    config = FitConfig(
        "metal",
        "metal core level",
        [
            PeakConfig(
                "metal",
                285.0,
                (284.5, 285.5),
                12.0,
                area_bounds=(1.0, 30.0),
                fwhm=1.2,
                fwhm_bounds=(0.5, 2.0),
                line_shape="doniach_sunjic",
                asymmetry=0.2,
                asymmetry_bounds=(0.0, 0.4),
                asymmetry_justification="Metallic final-state line shape is an explicit candidate hypothesis.",
                fixed=("fraction",),
            )
        ],
    )

    assert _integral(energy, symmetric) == pytest.approx(12.0)
    assert _integral(energy, asymmetric) == pytest.approx(12.0)
    np.testing.assert_allclose(symmetric, reference)
    assert config.to_dict()["peaks"][0]["asymmetry"] == 0.2
    assert config.to_dict()["peaks"][0]["asymmetry_bounds"] == (0.0, 0.4)


def test_doniach_sunjic_fit_recovers_parameters_and_round_trips(tmp_path: Path) -> None:
    """Exercise optimisation and persistence, not only line-shape evaluation."""
    energy = np.linspace(200.0, 500.0, 601)
    intensity = np.linspace(5.0, 6.0, energy.size)
    intensity += doniach_sunjic(energy, 120.0, 285.2, 1.15, 0.18)
    config = FitConfig(
        "metal-recovery",
        "metal core level",
        [
            PeakConfig(
                "metal",
                285.0,
                (284.5, 285.8),
                100.0,
                area_bounds=(50.0, 180.0),
                fwhm=1.0,
                fwhm_bounds=(0.7, 1.7),
                line_shape="doniach_sunjic",
                asymmetry=0.12,
                asymmetry_bounds=(0.0, 0.35),
                asymmetry_justification="Metallic final-state line shape is the tested model hypothesis.",
                fixed=("fraction",),
            )
        ],
    )

    result = fit_spectrum(Spectrum(energy, intensity), config, backend="scipy")
    first = save_fit_bundle(result, tmp_path / "first.bundle")
    second = save_fit_bundle(result, tmp_path / "second.bundle")

    assert result.convergence["success"] is True
    assert result.fit_statistics["rms_residual"] < 0.06
    assert result.fitted_parameters["metal.area"] == pytest.approx(120.0, rel=0.06)
    assert result.fitted_parameters["metal.centre"] == pytest.approx(285.2, abs=0.02)
    assert result.fitted_parameters["metal.fwhm"] == pytest.approx(1.15, rel=0.04)
    assert result.fitted_parameters["metal.asymmetry"] == pytest.approx(0.18, abs=0.02)
    assert first["manifest"].read_bytes() == second["manifest"].read_bytes()
    assert first["curves"].read_bytes() == second["curves"].read_bytes()
    assert first["metadata"].read_bytes() == second["metadata"].read_bytes()
    assert load_fit_bundle(tmp_path / "first.bundle").to_dict() == result.to_dict()


def test_advanced_model_validation_and_review_warnings() -> None:
    with pytest.raises(ValueError, match="Doniach-Sunjic"):
        PeakConfig(
            "invalid",
            285.0,
            (284.0, 286.0),
            100.0,
            line_shape="doniach_sunjic",
            asymmetry=0.2,
            asymmetry_bounds=(-0.1, 0.4),
        )
    with pytest.raises(ValueError, match=r"2\*c"):
        resolve_background_config({"type": "tougaard", "parameters": {"b": 4000.0, "c": 1000.0}})
    with pytest.raises(ValueError, match="implementation version"):
        resolve_background_config({"type": "tougaard", "implementation_version": "obsolete"})

    energy = np.linspace(282.0, 288.0, 31)
    intensity = 3.0 + asymmetric_gaussian(energy, 100.0, 285.0, 1.0, 0.2)
    config = FitConfig(
        "review-warning",
        "C 1s",
        [
            PeakConfig(
                "candidate",
                285.0,
                (284.5, 285.5),
                90.0,
                area_bounds=(50.0, 150.0),
                fwhm=1.1,
                fwhm_bounds=(0.6, 1.8),
                line_shape="asymmetric_gaussian",
                asymmetry=0.1,
                asymmetry_bounds=(0.0, 0.5),
                fixed=("fraction",),
            )
        ],
    )
    result = fit_spectrum(Spectrum(energy, intensity), config, backend="scipy")
    report = build_diagnostic_report(result, created_at="2026-08-09T00:00:00+00:00")
    codes = {finding.code for finding in report.warnings}

    assert "asymmetric_model_without_justification" in codes
    assert "excessive_shape_flexibility" in codes
    assert report.metrics["scientific_safeguards"]["chemical_correctness_assessed"] is False
