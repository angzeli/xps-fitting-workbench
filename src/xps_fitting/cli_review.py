"""Scientific review and calibration CLI commands."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from .artifacts import canonical_region
from .calibration_workflow import calibrate_reviewed_sample, prepare_sample_calibration
from .cli_support import json_output, repository
from .io_vgd import read_vgd
from .project import discover_project
from .project_workflow import ensure_sample_manifest, sample_manifest_path, sample_raw_directory
from .review import candidate_review_summary, reject_all_candidates, review_candidate
from .sample_manifest import activate_reviewed_bundle, discover_raw_regions
from .spectrum_artifacts import review_spectrum


def candidate_paths(root: Path, sample: str, region: str) -> list[Path]:
    """Return persisted candidate bundles in deterministic filename order."""
    active_project = discover_project(root)
    return sorted((active_project.artifacts / "candidates" / sample / canonical_region(region)).glob("*.bundle"))


def yes(prompt: str) -> bool:
    """Accept only explicit yes responses to a destructive or scientific gate."""
    return input(f"{prompt} [y/N] ").strip().casefold() in {"y", "yes"}


def run_review(args: argparse.Namespace) -> int:
    """Guide an explicit accept-one or reject-all candidate decision."""
    # Present stored evidence before collecting a selection or approval.
    root = repository(args)
    region = canonical_region(args.region)
    candidates = candidate_paths(root, args.sample, args.region)
    if not candidates:
        raise FileNotFoundError(f"no persisted candidates found for {args.sample} {args.region}")
    summaries = [candidate_review_summary(path) for path in candidates]
    reminders = {
        "N1s": (
            "PDI-H-COOH has one expected imide-N environment.",
            "Additional N 1s components require explicit spectral and chemical evidence.",
        ),
        "O1s": (
            "Two- and three-component models make different assumptions about carbonyl resolution.",
            "Adsorbate components require independent justification.",
            "Structural oxygen ratios are sensitivity checks, not automatic chemical truth.",
        ),
        "Cl2p": (
            "Verify the 2p3/2–2p1/2 separation, approximately 2:1 area ratio, shared FWHM, and shared line shape.",
        ),
    }
    if region in reminders:
        print(f"{args.sample} {region} scientific review reminders:")
        for reminder in reminders[region]:
            print(f"- {reminder}")
    for summary in summaries:
        stem = str(summary["model"]).casefold()
        figure_root = discover_project(root).plots / "diagnostic" / args.sample / region
        summary["diagnostic_figures"] = [
            str(path) for path in (figure_root / f"{stem}.png", figure_root / f"{stem}.pdf") if path.is_file()
        ]
    for index, summary in enumerate(summaries, 1):
        print(f"\n[{index}] {summary['model']}")
        print(json.dumps(summary, indent=2, default=str))
    reject_choice = len(candidates) + 1
    cancel_choice = len(candidates) + 2
    print(f"\n[{reject_choice}] Reject all candidates")
    print(f"[{cancel_choice}] Cancel without changes")
    if args.reject_all and args.candidate:
        raise ValueError("--reject-all cannot be combined with --candidate")
    reject_all = args.reject_all
    selected: Path | None = None
    if args.candidate:
        selected = next(
            (
                path
                for path, summary in zip(candidates, summaries)
                if path.name == args.candidate or summary["model"] == args.candidate
            ),
            None,
        )
        if selected is None:
            raise ValueError(f"candidate not found: {args.candidate}")
    elif not reject_all:
        choice = input("Choose a candidate number: ").strip()
        if not choice.isdigit() or int(choice) == cancel_choice:
            print("Review cancelled; no reviewed artifact was created.")
            return 0
        if int(choice) == reject_choice:
            reject_all = True
        elif int(choice) < 1 or int(choice) > len(candidates):
            raise ValueError("invalid candidate selection")
        else:
            selected = candidates[int(choice) - 1]
    if reject_all:
        # Rejection writes only a versioned decision record, never a promoted bundle.
        if not args.reject_all and not yes(f"Reject all {len(candidates)} persisted {region} candidates?"):
            print("Review cancelled; no files were changed.")
            return 0
        reviewer = args.reviewer or input("Reviewer name: ").strip()
        rejection = reject_all_candidates(
            tuple(candidates),
            discover_project(root).artifacts / "reviewed",
            reviewer=reviewer,
            notes=tuple(args.note or ()),
            repository_root=root,
        )
        json_output(
            {
                "decision": "rejected_all",
                "rejection_record": str(rejection.rejection_record),
                "rejection_version": rejection.version,
                "candidate_count": len(candidates),
            }
        )
        return 0
    if selected is None:
        raise RuntimeError("no review candidate was selected")
    # Promotion requires explicit scientific checks before updating the active link.
    if not args.approve and not yes(f"Approve {selected.name} as the reviewed scientific fit?"):
        print("Review cancelled; no reviewed artifact was created.")
        return 0
    reviewer = args.reviewer or input("Reviewer name: ").strip()
    checks = args.confirm_checks
    residual = checks or yes("Residuals inspected and acceptable?")
    background = checks or yes("Background inspected and acceptable?")
    assignments = checks or yes("Component assignments inspected and acceptable?")
    constraints = checks or yes("Constraints reviewed?")
    warnings = checks or yes("Warnings inspected and acknowledged?")
    promotion = review_candidate(
        selected,
        discover_project(root).artifacts / "reviewed",
        decision="accepted",
        reviewer=reviewer,
        notes=tuple(args.note or ()),
        residual_inspection_status="approved" if residual else "",
        background_approval_status="approved" if background else "",
        component_assignment_approval_status="approved" if assignments else "",
        constraints_reviewed=constraints,
        warnings_acknowledged=warnings,
        repository_root=root,
    )
    assert promotion is not None
    ensure_sample_manifest(root, args.sample)
    manifest = activate_reviewed_bundle(
        sample_manifest_path(root, args.sample),
        promotion.reviewed_bundle,
        repository_root=root,
        replace_active=args.replace_active,
    )
    json_output(
        {
            "reviewed_bundle": str(promotion.reviewed_bundle),
            "review_record": str(promotion.review_record),
            "active_review_version": manifest.active_review_versions[promotion.record.region],
        }
    )
    return 0


def run_review_spectrum(args: argparse.Namespace) -> int:
    """Review a raw Survey acquisition without introducing fitted components."""
    root = repository(args)
    region = args.region.strip().replace(" ", "")
    if region != "Survey":
        raise ValueError("review-spectrum is reserved for raw Survey scans; fitted regions use review-region")
    sources = discover_raw_regions(sample_raw_directory(root, args.sample))
    if region not in sources:
        raise FileNotFoundError(f"raw {region} VGD file is unavailable for {args.sample}")
    spectrum = read_vgd(sources[region])
    reviewed_spectrum = replace(
        spectrum,
        sample_name=args.sample.strip(),
        metadata={**spectrum.metadata, "source_sample_name": spectrum.sample_name},
    )
    print(
        f"{args.sample} {region}: {spectrum.binding_energy.size} points, "
        f"{spectrum.binding_energy.min():.6g} to {spectrum.binding_energy.max():.6g} eV"
    )
    if not args.approve and not yes("Approve this acquired Survey as a reviewed raw-spectrum artifact?"):
        print("Spectrum review cancelled; no artifact was created.")
        return 0
    reviewer = args.reviewer or input("Reviewer name: ").strip()
    promotion = review_spectrum(
        reviewed_spectrum,
        discover_project(root).artifacts / "reviewed",
        source_path=sources[region],
        reviewer=reviewer,
        notes=tuple(args.note or ()),
        repository_root=root,
    )
    ensure_sample_manifest(root, args.sample)
    manifest = activate_reviewed_bundle(
        sample_manifest_path(root, args.sample),
        promotion.reviewed_spectrum,
        repository_root=root,
        replace_active=args.replace_active,
    )
    json_output(
        {
            "reviewed_spectrum": str(promotion.reviewed_spectrum),
            "review_record": str(promotion.review_record),
            "active_review_version": manifest.active_review_versions[region],
        }
    )
    return 0


def run_calibrate(args: argparse.Namespace) -> int:
    """Print, confirm, and persist one sample-wide binding-energy shift."""
    root = repository(args)
    manifest = sample_manifest_path(root, args.sample)
    plan = prepare_sample_calibration(
        manifest,
        reference_region=args.reference_region,
        reference_component=args.reference_component,
        reference_component_label=args.reference_component_label,
        target_energy_eV=args.target_energy,
        allow_incomplete=args.allow_incomplete,
        repository_root=root,
    )
    print(plan.format_text())
    if not args.yes and not yes("Continue?"):
        print("Calibration cancelled; no files were written.")
        return 0
    reviewer = args.reviewer or input("Reviewer name: ").strip()
    rationale = args.rationale or input("Scientific rationale for this reference component: ").strip()
    outcome = calibrate_reviewed_sample(
        manifest,
        reference_region=args.reference_region,
        reference_component=args.reference_component,
        reference_component_label=args.reference_component_label,
        reviewer=reviewer,
        scientific_rationale=rationale,
        target_energy_eV=args.target_energy,
        allow_incomplete=args.allow_incomplete,
        confirmed=True,
        repository_root=root,
    )
    json_output(
        {
            "calibration_record": str(outcome.calibration_record),
            "energy_offset_eV": outcome.record.energy_offset_eV,
            "calibrated_bundles": {key: str(value) for key, value in outcome.calibrated_bundles.items()},
        }
    )
    return 0
