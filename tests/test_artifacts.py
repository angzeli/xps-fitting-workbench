"""Exercise fit-artifact hashing, tamper detection, and publication gating."""

import copy
import json

import numpy as np
import pytest

from xps_fitting.artifacts import save_candidate_bundle, validate_fit_bundle
from xps_fitting.export import load_fit_bundle, save_fit_bundle
from xps_fitting.integrity import sha256_file
from xps_fitting.result import FitResult
from xps_fitting.workflows import persist_candidate_results


def experimental_result() -> FitResult:
    """Return a compact experimental-style result with aligned stored curves."""
    energy = np.linspace(280.0, 292.0, 121)
    background = np.linspace(20.0, 35.0, energy.size)
    component = 100.0 * np.exp(-(((energy - 284.3762) / 0.8) ** 2))
    total = background + component
    residual = 0.2 * np.sin(energy)
    return FitResult(
        energy,
        total + residual,
        background,
        {"aromatic_C-C_C=C": component},
        total,
        residual,
        {
            "aromatic_C-C_C=C.centre": 284.3762,
            "aromatic_C-C_C=C.area": 100.0,
            "aromatic_C-C_C=C.fwhm": 1.2,
        },
        configuration={
            "name": "C1s_candidate",
            "region": "C 1s",
            "peaks": [{"label": "aromatic_C-C_C=C", "centre": 284.3762}],
        },
        metadata={"data_origin": "experimental"},
    )


def test_candidate_bundle_has_hashes_round_trips_and_does_not_mutate(tmp_path) -> None:
    source = tmp_path / "C1s Scan.VGD"
    source.write_bytes(b"immutable experimental source")
    result = experimental_result()
    before = copy.deepcopy(result.to_dict())
    bundle = tmp_path / "artifacts" / "candidate.bundle"

    save_candidate_bundle(
        result,
        bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
        created_at="2026-07-21T00:00:00+00:00",
    )

    assert result.to_dict() == before
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert set(manifest["integrity"]) == {"curves.csv", "metadata.json"}
    assert manifest["artifact"]["state"] == "candidate"
    assert manifest["artifact"]["source"]["path"] == "C1s Scan.VGD"
    assert len(manifest["artifact"]["source"]["sha256"]) == 64
    reloaded = load_fit_bundle(bundle)
    np.testing.assert_array_equal(reloaded.raw_intensity, result.raw_intensity)
    assert reloaded.metadata["review_status"] == "candidate"
    assert reloaded.metadata["historical_result_recovered"] is False

    report = validate_fit_bundle(bundle, repository_root=tmp_path)
    assert not report.errors
    assert not report.publication_eligible
    assert "scientifically reviewed" in " ".join(report.publication_reasons)
    assert report.component_envelope_error < 1e-12
    assert report.residual_reconstruction_error < 1e-12


def test_bundle_member_tampering_is_detected(tmp_path) -> None:
    source = tmp_path / "source.VGD"
    source.write_bytes(b"source")
    bundle = tmp_path / "candidate.bundle"
    save_candidate_bundle(
        experimental_result(),
        bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
    )
    with (bundle / "curves.csv").open("a", encoding="utf-8") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="member hash mismatch"):
        load_fit_bundle(bundle)


def _rewrite_bundle_metadata(bundle, mutate) -> None:
    """Change stored metadata while keeping member-level integrity internally consistent."""
    metadata_path = bundle / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    mutate(metadata)
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["integrity"]["metadata.json"] = sha256_file(metadata_path)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def test_source_and_configuration_hash_mismatches_are_detected(tmp_path) -> None:
    source = tmp_path / "source.VGD"
    source.write_bytes(b"original source")
    source_bundle = tmp_path / "source-mismatch.bundle"
    save_candidate_bundle(
        experimental_result(),
        source_bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
    )
    source.write_bytes(b"mutated source")
    source_report = validate_fit_bundle(source_bundle, repository_root=tmp_path)
    assert "source SHA-256 does not match the recorded raw file" in source_report.errors

    source.write_bytes(b"original source")
    config_bundle = tmp_path / "configuration-mismatch.bundle"
    save_candidate_bundle(
        experimental_result(),
        config_bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
    )
    _rewrite_bundle_metadata(
        config_bundle,
        lambda metadata: metadata["configuration"].update({"name": "tampered-model"}),
    )
    config_report = validate_fit_bundle(config_bundle, repository_root=tmp_path)
    assert "configuration SHA-256 does not match stored configuration" in config_report.errors


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("sample_name", "PDI-OTHER", "sample identity differs between metadata and manifest"),
        ("region", "O1s", "region identity differs between metadata and manifest"),
    ],
)
def test_metadata_sample_and_region_mismatches_are_detected(tmp_path, field, value, message) -> None:
    source = tmp_path / "source.VGD"
    source.write_bytes(b"source")
    bundle = tmp_path / f"{field}.bundle"
    save_candidate_bundle(
        experimental_result(),
        bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
    )
    _rewrite_bundle_metadata(
        bundle,
        lambda metadata: metadata["metadata"].update({field: value}),
    )

    report = validate_fit_bundle(bundle, repository_root=tmp_path)

    assert message in report.errors


def test_unbounded_configuration_is_hashed_from_its_stored_json_representation(tmp_path) -> None:
    source = tmp_path / "source.VGD"
    source.write_bytes(b"source")
    result = experimental_result()
    result.configuration["peaks"][0]["area_bounds"] = [0.0, float("inf")]
    bundle = tmp_path / "candidate.bundle"
    save_candidate_bundle(
        result,
        bundle,
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        repository_root=tmp_path,
    )
    reloaded = load_fit_bundle(bundle)
    assert reloaded.configuration["peaks"][0]["area_bounds"] == [0.0, None]
    assert not validate_fit_bundle(bundle, repository_root=tmp_path).errors


def test_legacy_and_synthetic_results_are_never_publication_eligible(tmp_path) -> None:
    result = experimental_result()
    legacy = tmp_path / "legacy.bundle"
    save_fit_bundle(result, legacy)
    legacy_report = validate_fit_bundle(legacy)
    assert not legacy_report.publication_eligible
    assert "legacy bundle" in " ".join(legacy_report.publication_reasons)

    result.metadata["data_origin"] = "deterministic synthetic test fixture"
    source = tmp_path / "synthetic.VGD"
    source.write_bytes(b"synthetic")
    with pytest.raises(ValueError, match="require explicit data_origin='experimental'"):
        save_candidate_bundle(
            result,
            tmp_path / "synthetic.bundle",
            sample="PDI-H-COOH",
            region="C1s",
            source_path=source,
        )


def test_all_candidates_exist_before_diagnostic_failure(tmp_path) -> None:
    source = tmp_path / "C1s Scan.VGD"
    source.write_bytes(b"experimental")
    four = experimental_result()
    five = copy.deepcopy(four)
    four.configuration["name"] = "C1s_4"
    five.configuration["name"] = "C1s_5"

    bundles = persist_candidate_results(
        {"C1s_4": four, "C1s_5": five},
        sample="PDI-H-COOH",
        region="C1s",
        source_path=source,
        artifacts_root=tmp_path / "artifacts" / "candidates",
        repository_root=tmp_path,
    )

    def failing_diagnostic() -> None:
        assert all((path / "manifest.json").is_file() for path in bundles.values())
        raise RuntimeError("renderer failed")

    with pytest.raises(RuntimeError, match="renderer failed"):
        failing_diagnostic()
    assert all(load_fit_bundle(path).metadata["review_status"] == "candidate" for path in bundles.values())
