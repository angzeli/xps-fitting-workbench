"""Exercise the complete workflow on a reduced measured C 1s spectrum."""

import json
import math
from pathlib import Path

import pytest

from xps_fitting.artifacts import save_candidate_bundle, validate_fit_bundle
from xps_fitting.calibration_workflow import calibrate_reviewed_sample
from xps_fitting.configuration import load_config
from xps_fitting.diagnostics import build_diagnostic_report
from xps_fitting.export import load_fit_bundle
from xps_fitting.integrity import sha256_file
from xps_fitting.io import read_csv
from xps_fitting.optimiser import fit_spectrum
from xps_fitting.plotting import validate_result_curves
from xps_fitting.plotting.configuration import PlotConfig
from xps_fitting.publication import plot_publication_region
from xps_fitting.review import review_candidate
from xps_fitting.sample_manifest import activate_reviewed_bundle, create_sample_manifest, load_sample_manifest

pytestmark = pytest.mark.real_benchmark

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_DIRECTORY = Path(__file__).with_name("sample_001")
SOURCE_PATH = SAMPLE_DIRECTORY / "spectrum.csv"


def _assert_in_range(value: float, limits: dict[str, float], *, label: str) -> None:
    """Assert that one finite regression metric lies inside its inclusive window."""
    assert math.isfinite(value), f"{label} is not finite"
    assert limits["min"] <= value <= limits["max"], (
        f"{label}={value!r} is outside [{limits['min']!r}, {limits['max']!r}]"
    )


@pytest.fixture(scope="module")
def fitted_benchmark():
    """Load and fit the measured fixture once for all benchmark assertions."""
    expected = json.loads((SAMPLE_DIRECTORY / "expected_metrics.json").read_text(encoding="utf-8"))
    spectrum = read_csv(
        SOURCE_PATH,
        region="C 1s",
        sample_name="sample_001",
        metadata={
            "data_origin": "experimental",
            "benchmark_fixture": "sample_001",
            "intensity_scale": "source-defined measured intensity; not normalized",
        },
    )
    configuration = load_config(SAMPLE_DIRECTORY / "configuration.json")
    result = fit_spectrum(spectrum, configuration, backend=expected["fit"]["backend"])
    return expected, configuration, result


def test_real_spectrum_fit_stays_within_regression_ranges(fitted_benchmark) -> None:
    """Check convergence and physically interpretable parameter ranges, not exact floats."""
    expected, configuration, result = fitted_benchmark

    assert len(result.energy) == expected["spectrum"]["point_count"]
    _assert_in_range(result.energy.min(), expected["spectrum"]["energy_min_eV"], label="minimum energy (eV)")
    _assert_in_range(result.energy.max(), expected["spectrum"]["energy_max_eV"], label="maximum energy (eV)")
    assert len(configuration.peaks) == len(result.components) == expected["fit"]["peak_count"]
    assert result.convergence["success"] is expected["fit"]["convergence_success"]
    assert result.convergence["backend"] == expected["fit"]["backend"]
    _assert_in_range(result.fit_statistics["rms_residual"], expected["fit"]["rmse"], label="RMSE")

    parameter_suffixes = {"area": "area", "centre_eV": "centre", "fwhm_eV": "fwhm"}
    for component, parameter_ranges in expected["parameters"].items():
        for range_name, suffix in parameter_suffixes.items():
            _assert_in_range(
                result.fitted_parameters[f"{component}.{suffix}"],
                parameter_ranges[range_name],
                label=f"{component}.{suffix}",
            )


def test_real_spectrum_artifact_provenance_and_publication_plot(
    fitted_benchmark,
    tmp_path,
    monkeypatch,
) -> None:
    """Exercise measured data through review, calibration, diagnostics, and publication."""
    expected, _, result = fitted_benchmark
    bundle = tmp_path / "sample_001.candidate.bundle"
    save_candidate_bundle(
        result,
        bundle,
        sample="sample_001",
        region="C1s",
        source_path=SOURCE_PATH,
        repository_root=REPOSITORY_ROOT,
        created_at="2026-08-09T00:00:00+00:00",
    )

    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    artifact_schema = expected["artifact"]
    assert manifest["format"] == artifact_schema["format"]
    assert manifest["format_version"] == artifact_schema["format_version"]
    assert manifest["artifact"]["schema_version"] == artifact_schema["artifact_schema_version"]
    assert manifest["artifact"]["source"]["point_count"] == expected["spectrum"]["point_count"]

    validation = validate_fit_bundle(bundle, repository_root=REPOSITORY_ROOT)
    assert not validation.errors
    assert validation.classification == "experimental"
    assert validation.source_sha256 == sha256_file(SOURCE_PATH)
    assert validation.source_file == SOURCE_PATH.relative_to(REPOSITORY_ROOT).as_posix()
    assert validation.artifact_state == "candidate"
    assert not validation.publication_eligible
    assert "scientifically reviewed" in " ".join(validation.publication_reasons)

    reloaded = load_fit_bundle(bundle)
    validate_result_curves(reloaded)
    diagnostics = build_diagnostic_report(
        reloaded,
        source_bundle=bundle,
        created_at="2026-08-09T00:00:00+00:00",
    )
    assert diagnostics.summary["chemical_correctness_assessed"] is False
    candidate_hashes = {member.name: sha256_file(member) for member in bundle.iterdir() if member.is_file()}

    promotion = review_candidate(
        bundle,
        tmp_path / "reviewed",
        decision="accepted",
        reviewer="Automated benchmark reviewer fixture",
        notes=("Workflow regression acceptance; not a chemical assignment.",),
        residual_inspection_status="approved",
        background_approval_status="approved",
        component_assignment_approval_status="approved",
        constraints_reviewed=True,
        warnings_acknowledged=True,
        repository_root=REPOSITORY_ROOT,
        review_date="2026-08-09T00:01:00+00:00",
    )
    assert promotion is not None
    reviewed_hashes = {
        member.name: sha256_file(member) for member in promotion.reviewed_bundle.iterdir() if member.is_file()
    }
    sample_manifest = tmp_path / "reviewed" / "sample_001" / "sample_manifest.json"
    create_sample_manifest(
        "sample_001",
        SAMPLE_DIRECTORY,
        sample_manifest,
        repository_root=REPOSITORY_ROOT,
        created_at="2026-08-09T00:02:00+00:00",
    )
    activate_reviewed_bundle(
        sample_manifest,
        promotion.reviewed_bundle,
        repository_root=REPOSITORY_ROOT,
    )
    outcome = calibrate_reviewed_sample(
        sample_manifest,
        reference_region="C1s",
        reference_component="C-C_C=C",
        reference_component_label="C 1s benchmark reference component",
        target_energy_eV=284.8,
        required_regions=("C1s",),
        reviewer="Automated benchmark reviewer fixture",
        scientific_rationale="Exercise the persisted calibration workflow on the measured benchmark fixture.",
        confirmed=True,
        repository_root=REPOSITORY_ROOT,
        calibration_date="2026-08-09T00:03:00+00:00",
    )
    monkeypatch.setattr(
        "xps_fitting.optimiser.fit_spectrum",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("publication generation must not refit")),
    )
    recipe = PlotConfig(
        output_filename="sample_001-publication",
        output_formats=("png", "pdf"),
        core_level="C 1s",
        component_colour_overrides={
            "C-C_C=C": "#0072B2",
            "C-N": "#009E73",
            "N-C=O": "#D55E00",
            "O-C=O": "#CC79A7",
        },
        show_sample_title=False,
        dpi=72,
    ).save(tmp_path / "publication.json")
    figure, axis, figure_paths, provenance = plot_publication_region(
        sample_manifest,
        "C1s",
        recipe,
        tmp_path / "publication",
        repository_root=REPOSITORY_ROOT,
        include_diagnostics=True,
    )
    import matplotlib.pyplot as plt

    plt.close(figure)

    assert axis.get_xlim()[0] > axis.get_xlim()[1]
    assert set(figure_paths) == {
        "png",
        "pdf",
        "diagnostics_json",
        "diagnostics_markdown",
        "provenance",
    }
    assert all(path.is_file() for path in figure_paths.values())
    assert figure_paths["png"].stat().st_size > 10000
    assert provenance["energy_offset_eV"] == pytest.approx(284.8 - result.fitted_parameters["C-C_C=C.centre"])
    assert provenance["diagnostics"]["summary"]["chemical_correctness_assessed"] is False
    assert load_sample_manifest(sample_manifest).calibration_status == "calibrated"
    assert validate_fit_bundle(
        outcome.calibrated_bundles["C1s"],
        require_calibrated=True,
        repository_root=REPOSITORY_ROOT,
    ).publication_eligible
    assert candidate_hashes == {member.name: sha256_file(member) for member in bundle.iterdir() if member.is_file()}
    assert reviewed_hashes == {
        member.name: sha256_file(member) for member in promotion.reviewed_bundle.iterdir() if member.is_file()
    }
    assert sha256_file(SOURCE_PATH) == validation.source_sha256
