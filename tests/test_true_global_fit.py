"""Exercise true simultaneous fitting, persistence, configuration, and CLI use."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from xps_fitting.cli import main
from xps_fitting.configuration import FitConfig, PeakConfig
from xps_fitting.constraints import cl2p_doublet
from xps_fitting.diagnostics import build_diagnostic_report
from xps_fitting.global_configuration import load_global_config
from xps_fitting.global_fit import fit_spectra_jointly
from xps_fitting.global_result import load_global_fit_result, save_global_fit_result
from xps_fitting.lineshapes import gaussian, pseudo_voigt
from xps_fitting.optimiser import fit_spectrum
from xps_fitting.spectrum import Spectrum


def _three_spectrum_problem() -> tuple[dict[str, Spectrum], dict[str, FitConfig], float, float]:
    """Return deterministic spectra with one true shared centre and FWHM."""
    energy = np.linspace(280.0, 291.0, 161)
    true_centre = 285.1
    true_fwhm = 1.25
    cases = (
        ("PDI-Me", 120.0, 2.5, 284.75, 0.85),
        ("PDI-H", 500.0, 1.5, 285.35, 1.60),
        ("PDI-OMe", 1100.0, 1.0, 284.90, 1.00),
    )
    spectra: dict[str, Spectrum] = {}
    configurations: dict[str, FitConfig] = {}
    for index, (spectrum_id, area, noise_scale, initial_centre, initial_fwhm) in enumerate(cases):
        rng = np.random.default_rng(200 + index)
        noise = rng.normal(0.0, noise_scale, energy.size)
        noise[[0, -1]] = 0.0
        intensity = (
            np.linspace(8.0 + index, 10.0 + index, energy.size) + gaussian(energy, area, true_centre, true_fwhm) + noise
        )
        spectra[spectrum_id] = Spectrum(energy, intensity, region="C 1s", sample_name=spectrum_id)
        configurations[spectrum_id] = FitConfig(
            spectrum_id,
            "C 1s",
            [
                PeakConfig(
                    "aromatic",
                    initial_centre,
                    (284.5, 285.7),
                    0.8 * area,
                    area_bounds=(20.0, 1600.0),
                    fwhm=initial_fwhm,
                    fwhm_bounds=(0.6, 2.0),
                    line_shape="gaussian",
                    fixed=("fraction",),
                )
            ],
        )
    return spectra, configurations, true_centre, true_fwhm


def test_joint_fit_improves_shared_parameter_recovery_over_independent_fits() -> None:
    spectra, configurations, true_centre, true_fwhm = _three_spectrum_problem()
    independent = {
        spectrum_id: fit_spectrum(spectra[spectrum_id], configurations[spectrum_id], backend="scipy")
        for spectrum_id in spectra
    }

    global_result = fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=("aromatic.centre", "aromatic.fwhm"),
    )

    independent_error = np.mean(
        [
            (result.fitted_parameters["aromatic.centre"] - true_centre) ** 2
            + (result.fitted_parameters["aromatic.fwhm"] - true_fwhm) ** 2
            for result in independent.values()
        ]
    )
    global_error = (global_result.shared_parameters["aromatic.centre"] - true_centre) ** 2 + (
        global_result.shared_parameters["aromatic.fwhm"] - true_fwhm
    ) ** 2

    assert global_error < 0.05 * independent_error
    assert global_result.shared_parameters["aromatic.centre"] == pytest.approx(true_centre, abs=0.002)
    assert global_result.shared_parameters["aromatic.fwhm"] == pytest.approx(true_fwhm, abs=0.002)
    assert set(global_result.local_parameters) == set(spectra)
    assert all(tuple(parameters) == ("aromatic.area",) for parameters in global_result.local_parameters.values())
    assert all(
        result.fitted_parameters["aromatic.centre"] == global_result.shared_parameters["aromatic.centre"]
        for result in global_result.spectrum_results.values()
    )
    assert global_result.covariance is not None
    assert global_result.covariance.shape == (5, 5)
    np.testing.assert_allclose(global_result.covariance, global_result.covariance.T)
    assert len(global_result.optimisation_history) > global_result.convergence["evaluations"]
    assert (
        min(item["rss"] for item in global_result.optimisation_history) < global_result.optimisation_history[0]["rss"]
    )
    assert len(set(global_result.spectrum_hashes.values())) == 3


def test_joint_fit_preserves_local_peak_links_and_shared_master_parameters() -> None:
    energy = np.linspace(196.0, 205.0, 181)
    spectra: dict[str, Spectrum] = {}
    configurations: dict[str, FitConfig] = {}
    for index, (spectrum_id, area) in enumerate((("sample-a", 500.0), ("sample-b", 800.0))):
        peaks = cl2p_doublet("Cl", 200.0, area, fwhm=1.1, fraction=0.35)
        intensity = 5.0 + pseudo_voigt(energy, area, 200.0, 1.1, 0.35)
        intensity += pseudo_voigt(energy, area / 2, 201.6, 1.1, 0.35)
        spectra[spectrum_id] = Spectrum(energy, intensity, region="Cl 2p", sample_name=spectrum_id)
        configurations[spectrum_id] = FitConfig(
            f"doublet-{index}",
            "Cl 2p",
            peaks,
        )

    result = fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=("Cl_2p3/2.centre", "Cl_2p3/2.fwhm"),
    )

    for fitted in result.spectrum_results.values():
        parameters = fitted.fitted_parameters
        assert parameters["Cl_2p1/2.centre"] - parameters["Cl_2p3/2.centre"] == pytest.approx(1.6)
        assert parameters["Cl_2p1/2.area"] == pytest.approx(0.5 * parameters["Cl_2p3/2.area"])
        assert parameters["Cl_2p1/2.fwhm"] == parameters["Cl_2p3/2.fwhm"]


def test_global_result_persistence_is_deterministic(tmp_path: Path) -> None:
    spectra, configurations, _, _ = _three_spectrum_problem()
    result = fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=("aromatic.centre", "aromatic.fwhm"),
    )

    first = save_global_fit_result(result, tmp_path / "first.json")
    second = save_global_fit_result(result, tmp_path / "second.json")
    loaded = load_global_fit_result(first)

    assert first.read_bytes() == second.read_bytes()
    assert loaded.to_dict() == result.to_dict()
    with pytest.raises(FileExistsError):
        save_global_fit_result(result, first)


def test_joint_fit_is_invariant_to_spectrum_order_with_labelled_covariance() -> None:
    spectra, configurations, _, _ = _three_spectrum_problem()
    forward = fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=("aromatic.centre", "aromatic.fwhm"),
    )
    reversed_ids = tuple(reversed(tuple(spectra)))
    reverse = fit_spectra_jointly(
        {spectrum_id: spectra[spectrum_id] for spectrum_id in reversed_ids},
        {spectrum_id: configurations[spectrum_id] for spectrum_id in reversed_ids},
        shared_parameters=("aromatic.centre", "aromatic.fwhm"),
    )

    assert reverse.shared_parameters == pytest.approx(forward.shared_parameters, rel=1e-9, abs=1e-10)
    for spectrum_id in spectra:
        assert reverse.local_parameters[spectrum_id] == pytest.approx(
            forward.local_parameters[spectrum_id], rel=1e-9, abs=1e-10
        )
    assert reverse.spectrum_hashes == forward.spectrum_hashes
    assert forward.covariance is not None and reverse.covariance is not None
    reverse_indices = [reverse.covariance_parameter_order.index(name) for name in forward.covariance_parameter_order]
    reordered_reverse = reverse.covariance[np.ix_(reverse_indices, reverse_indices)]
    np.testing.assert_allclose(reordered_reverse, forward.covariance, rtol=1e-6, atol=1e-10)


def test_shared_parameter_tension_remains_visible_in_local_diagnostics() -> None:
    spectra, configurations, _, _ = _three_spectrum_problem()
    shifted = spectra["PDI-OMe"]
    energy = shifted.binding_energy
    intensity = np.linspace(10.0, 12.0, energy.size) + gaussian(energy, 1100.0, 285.55, 1.25)
    spectra["PDI-OMe"] = Spectrum(
        energy,
        intensity,
        region="C 1s",
        sample_name="PDI-OMe",
    )

    result = fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=("aromatic.centre", "aromatic.fwhm"),
    )
    reports = {
        spectrum_id: build_diagnostic_report(
            fitted,
            created_at="2026-08-09T00:00:00+00:00",
        )
        for spectrum_id, fitted in result.spectrum_results.items()
    }

    assert result.convergence["success"] is True
    assert 285.1 < result.shared_parameters["aromatic.centre"] < 285.55
    assert all(report.metrics["residuals"]["structured_residual_detected"] is True for report in reports.values())
    assert max(report.metrics["residuals"]["rmse"] for report in reports.values()) > 10.0


def _write_cli_inputs(tmp_path: Path) -> Path:
    """Write a minimal two-spectrum global model using paths relative to its JSON."""
    energy = np.linspace(280.0, 290.0, 101)
    local_config = {
        "name": "shared-c1s",
        "region": "C 1s",
        "background": "linear",
        "peaks": [
            {
                "label": "aromatic",
                "centre": 285.0,
                "centre_bounds": [284.5, 285.5],
                "area": 300.0,
                "area_bounds": [50.0, 800.0],
                "fwhm": 1.0,
                "fwhm_bounds": [0.7, 1.8],
                "line_shape": "gaussian",
                "fixed": ["fraction"],
            }
        ],
    }
    (tmp_path / "local.json").write_text(json.dumps(local_config), encoding="utf-8")
    for spectrum_id, area in (("PDI-Me", 250.0), ("PDI-H", 500.0)):
        table = pd.DataFrame(
            {
                "binding_energy_eV": energy,
                "intensity": np.linspace(4.0, 5.0, energy.size) + gaussian(energy, area, 285.1, 1.2),
            }
        )
        table.to_csv(tmp_path / f"{spectrum_id}.csv", index=False)
    global_model = {
        "name": "pdi-c1s-global",
        "spectra": [
            {"id": spectrum_id, "spectrum": f"{spectrum_id}.csv", "configuration": "local.json"}
            for spectrum_id in ("PDI-Me", "PDI-H")
        ],
        "shared_parameters": ["*.centre", "*.fwhm"],
        "local_parameters": ["*.area", "background"],
    }
    path = tmp_path / "global_model.json"
    path.write_text(json.dumps(global_model), encoding="utf-8")
    return path


def test_global_configuration_and_cli_workflow(tmp_path: Path, capsys) -> None:
    model_path = _write_cli_inputs(tmp_path)
    output = tmp_path / "result.global-fit.json"
    config = load_global_config(model_path)

    assert [entry.id for entry in config.spectra] == ["PDI-Me", "PDI-H"]
    assert all(entry.spectrum.is_absolute() for entry in config.spectra)
    assert main(["global-fit", str(model_path), "--output", str(output), "--dry-run"]) == 0
    dry_run = json.loads(capsys.readouterr().out)
    assert dry_run["optimizer_ran"] is False
    assert dry_run["shared_parameters"] == ["aromatic.centre", "aromatic.fwhm"]
    assert not output.exists()

    assert main(["global-fit", str(model_path), "--output", str(output)]) == 0
    summary = json.loads(capsys.readouterr().out)
    loaded = load_global_fit_result(output)
    assert summary["success"] is True
    assert loaded.convergence["backend"] == "scipy_joint_least_squares"
    assert loaded.shared_parameters["aromatic.centre"] == pytest.approx(285.1, abs=1e-5)
    assert set(loaded.local_parameters) == {"PDI-Me", "PDI-H"}


def test_global_configuration_rejects_incomplete_local_parameter_declarations(tmp_path: Path) -> None:
    model_path = _write_cli_inputs(tmp_path)
    data = json.loads(model_path.read_text(encoding="utf-8"))
    data["local_parameters"] = ["background"]
    model_path.write_text(json.dumps(data), encoding="utf-8")

    assert main(["global-fit", str(model_path), "--dry-run"]) == 2


def test_global_configuration_rejects_missing_inputs_and_incompatible_shared_bounds(
    tmp_path: Path,
) -> None:
    model_path = _write_cli_inputs(tmp_path)
    data = json.loads(model_path.read_text(encoding="utf-8"))
    data["spectra"][0]["spectrum"] = "missing.csv"
    model_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="global spectrum file is missing"):
        load_global_config(model_path)

    spectra, configurations, _, _ = _three_spectrum_problem()
    configurations["PDI-Me"].peaks[0].centre_bounds = (284.5, 284.9)
    configurations["PDI-H"].peaks[0].centre_bounds = (285.2, 285.7)
    with pytest.raises(ValueError, match="incompatible bounds"):
        fit_spectra_jointly(
            spectra,
            configurations,
            shared_parameters=("aromatic.centre", "aromatic.fwhm"),
        )
