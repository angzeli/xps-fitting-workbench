"""Guided beginner workflow orchestration for the CLI."""

from __future__ import annotations

import argparse

from .cli_fit import run_fit_sample
from .cli_plot import run_plot_region
from .cli_review import candidate_paths, run_calibrate, run_review, run_review_spectrum, yes
from .cli_support import json_output, project
from .project_workflow import ensure_sample_manifest, inspect_sample, sample_manifest_path, validate_sample
from .sample_manifest import load_sample_manifest


def run_wizard(args: argparse.Namespace) -> int:
    """Guide fitting, review, calibration, plotting, and final validation."""
    # Sample selection precedes every workflow that can write project state.
    active_project = project(args)
    root = active_project.root
    samples = sorted(path.name for path in active_project.data_raw.iterdir() if path.is_dir())
    print("Available samples:")
    for index, sample in enumerate(samples, 1):
        print(f"[{index}] {sample}")
    print(f"[{len(samples) + 1}] Cancel")
    choice = input("Choose a sample number: ").strip()
    if not choice.isdigit() or int(choice) not in range(1, len(samples) + 1):
        print("Wizard cancelled; no files were changed.")
        return 0
    sample = samples[int(choice) - 1]
    json_output(inspect_sample(root, sample))
    ensure_sample_manifest(root, sample)
    # Candidate generation and region reviews retain their standalone prompt order.
    if not candidate_paths(root, sample, "C1s") and yes("Fit the configured candidate models now?"):
        run_fit_sample(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                overwrite_candidates=False,
                overwrite_figures=False,
            )
        )
    for region in ("C1s", "N1s", "O1s", "Cl2p"):
        manifest = load_sample_manifest(sample_manifest_path(root, sample))
        if candidate_paths(root, sample, region) and region not in manifest.reviewed_uncalibrated:
            if yes(f"Review persisted {region} candidates now?"):
                run_review(
                    argparse.Namespace(
                        project=str(root),
                        sample=sample,
                        region=region,
                        candidate=None,
                        reviewer=None,
                        note=None,
                        approve=False,
                        confirm_checks=False,
                        replace_active=False,
                    )
                )
    manifest = load_sample_manifest(sample_manifest_path(root, sample))
    if "Survey" not in manifest.reviewed_uncalibrated and yes("Review the raw Survey acquisition now?"):
        run_review_spectrum(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                region="Survey",
                reviewer=None,
                note=None,
                approve=False,
                replace_active=False,
            )
        )
    manifest = load_sample_manifest(sample_manifest_path(root, sample))
    missing = [
        region for region in ("C1s", "N1s", "O1s", "Cl2p", "Survey") if region not in manifest.reviewed_uncalibrated
    ]
    if missing:
        print("Calibration is not ready. Missing reviewed regions: " + ", ".join(missing))
        print("No region was silently omitted. Fit and review the missing regions, then rerun the wizard.")
        return 0
    # Calibration and publication remain unavailable until every region is reviewed.
    if manifest.calibration_status != "calibrated" and yes("Prepare sample-wide calibration now?"):
        component = input("C 1s reference component key: ").strip()
        label = input("Reference component display label: ").strip()
        run_calibrate(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                reference_region="C1s",
                reference_component=component,
                reference_component_label=label,
                target_energy=284.8,
                reviewer=None,
                rationale=None,
                allow_incomplete=False,
                yes=False,
            )
        )
    manifest = load_sample_manifest(sample_manifest_path(root, sample))
    if manifest.calibration_status == "calibrated" and yes("Generate the final C 1s PNG and PDF now?"):
        run_plot_region(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                region="C1s",
                recipe=str(active_project.configs / "plots" / "c1s_publication.json"),
                output_dir=None,
                overwrite=False,
                dry_run=False,
            )
        )
    validation = validate_sample(root, sample, require_calibrated=manifest.calibration_status == "calibrated")
    json_output(validation)
    print("Back up data/raw, artifacts/reviewed, and configs. Plots can be regenerated.")
    return 0
