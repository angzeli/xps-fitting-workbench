"""Lock public boundaries before maintainability-only module moves."""

from __future__ import annotations

import argparse
import copy
import inspect

from xps_fitting import CalibrationOutcome, CalibrationPlan, CalibrationRecord
from xps_fitting.artifacts import (
    ArtifactDescriptor,
    BundleValidationReport,
    bundle_scientific_sha256,
    canonical_region,
    classify_origin,
    display_region,
    fit_configuration_sha256,
    load_publication_bundle,
    portable_path,
    save_candidate_bundle,
    utc_now,
    validate_fit_bundle,
)
from xps_fitting.calibration_workflow import calibrate_reviewed_sample, prepare_sample_calibration
from xps_fitting.cli import _build_parser, main
from xps_fitting.plotting.annotations import (
    COMPONENT_DISPLAY_LABELS,
    PDI_H_C1S_LABELS,
    SEMANTIC_ANNOTATION_DEFAULTS,
    PeakAnnotationOptions,
    annotate_peak_positions,
    statistics_text,
    validate_peak_annotation_options,
)


def test_artifact_lifecycle_public_surface_and_descriptor_schema_are_stable() -> None:
    public_functions = (
        bundle_scientific_sha256,
        canonical_region,
        classify_origin,
        display_region,
        fit_configuration_sha256,
        load_publication_bundle,
        portable_path,
        save_candidate_bundle,
        utc_now,
        validate_fit_bundle,
    )
    assert all(callable(function) for function in public_functions)
    assert inspect.signature(save_candidate_bundle).parameters.keys() == {
        "result",
        "directory",
        "sample",
        "region",
        "source_path",
        "repository_root",
        "created_at",
        "overwrite",
    }
    descriptor = ArtifactDescriptor(
        artifact_id="sample-c1s-identity",
        state="candidate",
        sample="sample",
        region="C1s",
        model="model",
        created_at="2026-08-09T00:00:00+00:00",
        data_origin="experimental",
        source_path="data/raw/sample/C1s.csv",
        source_sha256="a" * 64,
        configuration_sha256="b" * 64,
        review_status="candidate",
        calibration_status="uncalibrated",
        source_point_count=101,
        lineage={"parent": "raw"},
    )

    nested = descriptor.to_dict()

    assert nested["source"] == {
        "path": "data/raw/sample/C1s.csv",
        "sha256": "a" * 64,
        "point_count": 101,
    }
    assert nested["configuration"] == {"sha256": "b" * 64}
    assert ArtifactDescriptor.from_dict(nested) == descriptor
    assert BundleValidationReport.__dataclass_fields__["energy_min_eV"].name == "energy_min_eV"


def test_calibration_public_surface_and_plan_text_are_stable() -> None:
    assert CalibrationOutcome and CalibrationRecord
    assert inspect.signature(prepare_sample_calibration).parameters.keys() == {
        "manifest_path",
        "reference_region",
        "reference_component",
        "reference_component_label",
        "target_energy_eV",
        "required_regions",
        "allow_incomplete",
        "repository_root",
    }
    assert "confirmed" in inspect.signature(calibrate_reviewed_sample).parameters
    plan = CalibrationPlan(
        sample="sample",
        reference_region="C1s",
        reference_component="aromatic",
        reference_component_label="Aromatic carbon",
        reference_center_before_eV=284.3762,
        target_energy_eV=284.8,
        energy_offset_eV=0.4238,
        applied_regions=("C1s", "O1s"),
        missing_regions=("N1s",),
    )

    assert plan.format_text() == "\n".join(
        (
            "Exact fitted reference centre: 284.3762 eV",
            "Requested target:              284.8 eV",
            "Calculated common shift:       +0.4238 eV",
            "",
            "This shift will be applied to:",
            "- C1s",
            "- O1s",
            "",
            "Missing required regions:",
            "- N1s",
            "",
            "The following will not change:",
            "- intensity",
            "- background",
            "- component shapes",
            "- residuals",
            "- widths",
            "- areas",
        )
    )


def test_annotation_public_surface_and_validation_are_stable() -> None:
    assert PDI_H_C1S_LABELS is COMPONENT_DISPLAY_LABELS
    assert callable(annotate_peak_positions) and callable(statistics_text)
    supplied = {
        "aromatic": {
            "offset_points": (-12, 18),
            "connector": True,
            "horizontal_alignment": "right",
            "vertical_alignment": "bottom",
        }
    }
    before = copy.deepcopy(supplied)

    normalised = validate_peak_annotation_options(
        supplied,
        default_connector=False,
        max_connector_points=30.0,
    )

    assert supplied == before
    assert normalised == {
        "aromatic": PeakAnnotationOptions(
            offset_points=(-12.0, 18.0),
            connector=True,
            horizontal_alignment="right",
            vertical_alignment="bottom",
        )
    }
    assert "methoxy_C" in SEMANTIC_ANNOTATION_DEFAULTS


def test_cli_command_surface_remains_stable() -> None:
    assert callable(main)
    parser = _build_parser()
    subparsers = next(
        action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
    )
    assert set(subparsers.choices) == {
        "init",
        "plot",
        "inspect-sample",
        "doctor",
        "fit-region",
        "fit-sample",
        "global-fit",
        "review-region",
        "review-spectrum",
        "calibrate-sample",
        "plot-region",
        "plot-sample",
        "validate-bundle",
        "diagnose",
        "validate-sample",
        "validate-calibration",
        "clean-generated",
        "wizard",
    }
    parsed = parser.parse_args(["--project", "/tmp/project", "fit-region", "--sample", "S", "--region", "C1s"])
    assert (parsed.command, parsed.project, parsed.sample, parsed.region) == (
        "fit-region",
        "/tmp/project",
        "S",
        "C1s",
    )
