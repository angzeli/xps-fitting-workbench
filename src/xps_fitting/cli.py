"""Command-line parsing and workflow dispatch for the ``xps-fit`` entry point."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ._version import __version__
from .artifacts import validate_fit_bundle
from .calibration_workflow import calibrate_reviewed_sample, prepare_sample_calibration
from .cleanup import clean_generated
from .diagnostics import build_diagnostic_report, save_diagnostic_report
from .export import load_fit_bundle
from .global_configuration import (
    fit_global_configuration,
    load_global_config,
    load_global_fit_inputs,
    resolve_global_parameter_names,
)
from .global_result import save_global_fit_result
from .io_vgd import read_vgd
from .naming import make_output_name, result_output_name, validate_output_stem
from .plotting.configuration import load_plot_config
from .plotting.io import load_curve_result
from .plotting.recipes import plot_from_config, plot_series_from_config
from .project import ProjectConfig, discover_project, initialise_project
from .project_workflow import (
    discover_fit_configs,
    ensure_sample_manifest,
    fit_region_candidates,
    inspect_sample,
    sample_manifest_path,
    sample_raw_directory,
    validate_sample,
)
from .publication import plot_publication_region, plot_publication_sample
from .review import candidate_review_summary, reject_all_candidates, review_candidate
from .sample_manifest import activate_reviewed_bundle, discover_raw_regions, load_sample_manifest
from .spectrum_artifacts import review_spectrum, validate_spectrum_bundle


def _metadata_sources(values: list[str] | None, count: int) -> list[str | None]:
    """Align optional metadata sources one-to-one with ordered plot inputs."""
    if not values:
        return [None] * count
    if len(values) != count:
        raise ValueError("repeat --metadata once for each input source")
    return list(values)


def _print_paths(paths: dict[str, Path], *, dry_run: bool) -> None:
    """Print created or planned output paths in mapping order."""
    prefix = "Would create" if dry_run else "Created"
    for path in paths.values():
        print(f"{prefix}: {path}")


def _json_output(value: Any) -> None:
    """Print a stable, indented JSON representation of CLI output."""
    print(json.dumps(value, indent=2, default=str))


def _project(args: argparse.Namespace) -> ProjectConfig:
    """Resolve the project option through ``project.yaml`` discovery."""
    return discover_project(_project_start(args))


def _project_start(args: argparse.Namespace) -> str | Path:
    """Return the explicit project anchor or the current directory."""
    return getattr(args, "project", None) or getattr(args, "repository", None) or "."


def _repository(args: argparse.Namespace) -> Path:
    """Return the active project root for legacy workflow interfaces."""
    return _project(args).root


def _project_path(project: ProjectConfig, value: str | Path) -> Path:
    """Resolve a CLI path relative to the active project when needed."""
    supplied = Path(value)
    return supplied.resolve() if supplied.is_absolute() else (project.root / supplied).resolve()


def _run_init(args: argparse.Namespace) -> int:
    """Create a standalone project without requiring an existing checkout."""
    root = initialise_project(args.project_name)
    _json_output({"project": root, "configuration": root / "project.yaml"})
    return 0


def _run_stored_plot(args: argparse.Namespace) -> int:
    """Render one stored result or an ordered multipanel comparison."""
    project = _project(args)
    config = load_plot_config(_project_path(project, args.recipe))
    metadata = _metadata_sources(args.metadata, len(args.sources))
    sources = [_project_path(project, source) for source in args.sources]
    metadata_paths = [None if value is None else _project_path(project, value) for value in metadata]
    results = [load_curve_result(source, details) for source, details in zip(sources, metadata_paths)]
    if args.sample_label and len(args.sample_label) != len(results):
        raise ValueError("repeat --sample-label once for each input source")
    if args.output_name:
        config = replace(config, output_filename=validate_output_stem(args.output_name))
    elif config.output_filename == "xps_fit":
        if len(results) == 1:
            config = replace(config, output_filename=result_output_name(results[0], plot_type="plot"))
        else:
            generated = make_output_name(
                sample=f"{len(results)}-samples",
                region=config.core_level,
                model="comparison",
                plot_type="multipanel",
            )
            config = replace(config, output_filename=generated)
    output_directory = _project_path(project, args.output_dir) if args.output_dir else project.plots
    if len(results) == 1:
        figure, _, paths = plot_from_config(
            results[0], config, output_directory, overwrite=args.overwrite, dry_run=args.dry_run
        )
    else:
        figure, _, paths = plot_series_from_config(
            results,
            config,
            output_directory,
            sample_labels=args.sample_label,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
        )
    # Defer pyplot import so non-plotting commands remain headless and lightweight.
    import matplotlib.pyplot as plt

    plt.close(figure)
    _print_paths(paths, dry_run=args.dry_run)
    return 0


def _run_inspect(args: argparse.Namespace) -> int:
    """Print the project-aware state of one sample."""
    _json_output(inspect_sample(_repository(args), args.sample))
    return 0


def _run_doctor(args: argparse.Namespace) -> int:
    """Check standalone project structure, dependencies, and permissions."""
    dependencies = {
        name: importlib.util.find_spec(name) is not None
        for name in ("lmfit", "matplotlib", "numpy", "openpyxl", "pandas", "scipy", "vgd_reader")
    }
    python_supported = sys.version_info >= (3, 10)
    try:
        installed_version: str | None = importlib.metadata.version("xps-fitting-workbench")
    except importlib.metadata.PackageNotFoundError:
        installed_version = None

    try:
        project = discover_project(_project_start(args))
    except (FileNotFoundError, OSError, ValueError) as exc:
        report = {
            "healthy": False,
            "project_valid": False,
            "project_error": str(exc),
            "python_path": sys.executable,
            "python_supported": python_supported,
            "package_import_path": str(Path(__file__).resolve().parent),
            "package_version": __version__,
            "installed_distribution_version": installed_version,
            "dependencies": dependencies,
            "missing_folders": [],
            "permissions": {},
        }
        _json_output(report)
        return 1

    configured_directories = {
        "data_raw": project.data_raw,
        "configs": project.configs,
        "artifacts": project.artifacts,
        "reports": project.reports,
        "plots": project.plots,
    }
    directory_checks = {
        name: {
            "path": str(path),
            "exists": path.exists(),
            "is_directory": path.is_dir(),
            "readable": path.is_dir() and os.access(path, os.R_OK | os.X_OK),
            "writable": path.is_dir() and os.access(path, os.W_OK | os.X_OK),
        }
        for name, path in configured_directories.items()
    }
    missing_folders = [
        str(path) for name, path in configured_directories.items() if not directory_checks[name]["is_directory"]
    ]
    permissions = {
        "project_configuration_readable": os.access(project.configuration_file, os.R_OK),
        "project_root_readable": os.access(project.root, os.R_OK | os.X_OK),
        "project_root_writable": os.access(project.root, os.W_OK | os.X_OK),
        "directories": directory_checks,
    }
    directory_permissions_healthy = all(
        path.is_dir()
        and os.access(path, os.R_OK | os.X_OK)
        and os.access(path, os.W_OK | os.X_OK)
        for path in configured_directories.values()
    )
    permissions_healthy = (
        directory_permissions_healthy
        and os.access(project.configuration_file, os.R_OK)
        and os.access(project.root, os.R_OK | os.W_OK | os.X_OK)
    )
    healthy = (
        python_supported
        and installed_version is not None
        and all(dependencies.values())
        and not missing_folders
        and permissions_healthy
    )
    package_path = Path(__file__).resolve().parent
    report = {
        "healthy": healthy,
        "project_valid": True,
        "project_name": project.name,
        "project_path": str(project.root),
        "project_configuration": str(project.configuration_file),
        "python_path": sys.executable,
        "python_supported": python_supported,
        "package_import_path": str(package_path),
        "package_version": __version__,
        "installed_distribution_version": installed_version,
        "dependencies": dependencies,
        "missing_folders": missing_folders,
        "permissions": permissions,
    }
    _json_output(report)
    return 0 if report["healthy"] else 1


def _run_fit_region(args: argparse.Namespace) -> int:
    """Fit and persist configured candidate models for one sample region."""
    result = fit_region_candidates(
        _repository(args),
        args.sample,
        args.region,
        configuration_paths=tuple(args.config or ()),
        overwrite_candidates=args.overwrite_candidates,
        overwrite_figures=args.overwrite_figures,
        dry_run=args.dry_run,
    )
    _json_output(result)
    return 0


def _run_fit_sample(args: argparse.Namespace) -> int:
    """Fit each region that has discoverable candidate configurations."""
    root = _repository(args)
    fitted: dict[str, object] = {}
    for region in ("C1s", "N1s", "O1s", "Cl2p"):
        configs = discover_fit_configs(root, args.sample, region)
        if configs:
            fitted[region] = fit_region_candidates(
                root,
                args.sample,
                region,
                configuration_paths=configs,
                overwrite_candidates=args.overwrite_candidates,
                overwrite_figures=args.overwrite_figures,
            )
    if not fitted:
        raise FileNotFoundError(f"no candidate fit configurations found for {args.sample}")
    _json_output({"sample": args.sample, "regions": fitted, "review_required": True})
    return 0


def _candidate_paths(root: Path, sample: str, region: str) -> list[Path]:
    """Return persisted candidate bundles in deterministic filename order."""
    from .artifacts import canonical_region

    project = discover_project(root)
    return sorted((project.artifacts / "candidates" / sample / canonical_region(region)).glob("*.bundle"))


def _yes(prompt: str) -> bool:
    """Accept only explicit yes responses to a destructive or scientific gate."""
    return input(f"{prompt} [y/N] ").strip().casefold() in {"y", "yes"}


def _run_review(args: argparse.Namespace) -> int:
    """Guide an explicit accept-one or reject-all candidate decision."""
    # Present stored evidence before collecting a selection or approval.
    root = _repository(args)
    from .artifacts import canonical_region

    region = canonical_region(args.region)
    candidates = _candidate_paths(root, args.sample, args.region)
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
        if not args.reject_all and not _yes(f"Reject all {len(candidates)} persisted {region} candidates?"):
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
        _json_output(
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
    if not args.approve and not _yes(f"Approve {selected.name} as the reviewed scientific fit?"):
        print("Review cancelled; no reviewed artifact was created.")
        return 0
    reviewer = args.reviewer or input("Reviewer name: ").strip()
    checks = args.confirm_checks
    residual = checks or _yes("Residuals inspected and acceptable?")
    background = checks or _yes("Background inspected and acceptable?")
    assignments = checks or _yes("Component assignments inspected and acceptable?")
    constraints = checks or _yes("Constraints reviewed?")
    warnings = checks or _yes("Warnings inspected and acknowledged?")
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
    _json_output(
        {
            "reviewed_bundle": str(promotion.reviewed_bundle),
            "review_record": str(promotion.review_record),
            "active_review_version": manifest.active_review_versions[promotion.record.region],
        }
    )
    return 0


def _run_review_spectrum(args: argparse.Namespace) -> int:
    """Review a raw Survey acquisition without introducing fitted components."""
    root = _repository(args)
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
    if not args.approve and not _yes("Approve this acquired Survey as a reviewed raw-spectrum artifact?"):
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
    _json_output(
        {
            "reviewed_spectrum": str(promotion.reviewed_spectrum),
            "review_record": str(promotion.review_record),
            "active_review_version": manifest.active_review_versions[region],
        }
    )
    return 0


def _run_calibrate(args: argparse.Namespace) -> int:
    """Print, confirm, and persist one sample-wide binding-energy shift."""
    root = _repository(args)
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
    if not args.yes and not _yes("Continue?"):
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
    _json_output(
        {
            "calibration_record": str(outcome.calibration_record),
            "energy_offset_eV": outcome.record.energy_offset_eV,
            "calibrated_bundles": {key: str(value) for key, value in outcome.calibrated_bundles.items()},
        }
    )
    return 0


def _run_plot_region(args: argparse.Namespace) -> int:
    """Render one calibrated, reviewed region with provenance disclosure."""
    project = _project(args)
    root = project.root
    figure, _, paths, provenance = plot_publication_region(
        sample_manifest_path(root, args.sample),
        args.region,
        _project_path(project, args.recipe),
        _project_path(project, args.output_dir) if args.output_dir else project.plots / "final" / args.sample,
        repository_root=root,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        include_diagnostics=getattr(args, "include_diagnostics", False),
    )
    import matplotlib.pyplot as plt

    plt.close(figure)
    _print_paths(paths, dry_run=args.dry_run)
    print(f"Calibration offset: {provenance['energy_offset_eV']:+.8g} eV")
    print(f"Reviewed source: {provenance['reviewed_calibrated_bundle']}")
    return 0


def _run_plot_sample(args: argparse.Namespace) -> int:
    """Render every calibrated region and the configured sample panel."""
    project = _project(args)
    root = project.root
    outputs, provenance = plot_publication_sample(
        sample_manifest_path(root, args.sample),
        _project_path(project, args.recipe),
        _project_path(project, args.output_dir) if args.output_dir else project.plots / "final" / args.sample,
        repository_root=root,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        include_diagnostics=getattr(args, "include_diagnostics", False),
    )
    _json_output(
        {
            "sample": args.sample,
            "calibration_offset_eV": provenance["energy_offset_eV"],
            "input_artifacts": provenance["source_reviewed_bundles"],
            "outputs": outputs,
            "dry_run": args.dry_run,
        }
    )
    return 0


def _run_validate_bundle(args: argparse.Namespace) -> int:
    """Validate one fit or spectrum bundle and print its report."""
    project = _project(args)
    path = _project_path(project, args.path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    report: Any
    if manifest.get("format") == "xps-fitting-workbench-fit-bundle":
        report = validate_fit_bundle(
            path,
            require_calibrated=args.require_calibrated,
            repository_root=project.root,
        )
        print(report.format_text())
    else:
        report = validate_spectrum_bundle(
            path,
            require_calibrated=args.require_calibrated,
            repository_root=project.root,
        )
        _json_output(report.__dict__)
    return 0 if report.publication_eligible else 1


def _run_diagnose(args: argparse.Namespace) -> int:
    """Generate JSON and Markdown diagnostics for one intact fit bundle."""
    project = _project(args)
    bundle = _project_path(project, args.fit_bundle)
    validation = validate_fit_bundle(bundle, repository_root=project.root)
    if validation.errors:
        raise ValueError("fit bundle failed integrity or provenance validation:\n" + "\n".join(validation.errors))
    result = load_fit_bundle(bundle)
    report = build_diagnostic_report(result, source_bundle=bundle)
    output_directory = (
        _project_path(project, args.output_dir) if args.output_dir else project.reports / "diagnostics"
    )
    stem = (
        validate_output_stem(args.output_name)
        if args.output_name
        else make_output_name(
            model=bundle.stem,
            plot_type="diagnostics",
        )
    )
    paths = save_diagnostic_report(
        report,
        output_directory,
        stem=stem,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
    )
    _json_output(
        {
            "source_bundle": bundle,
            "summary": report.to_dict()["summary"],
            "outputs": paths,
            "dry_run": args.dry_run,
        }
    )
    return 0


def _run_global_fit(args: argparse.Namespace) -> int:
    """Validate, execute, and persist one simultaneous multi-spectrum fit."""
    project = _project(args)
    model_path = _project_path(project, args.global_model)
    config = load_global_config(model_path)
    output = (
        _project_path(project, args.output)
        if args.output
        else project.reports / f"{validate_output_stem(model_path.stem)}.global-fit.json"
    )
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"global fit output already exists: {output}; pass --overwrite to replace it")
    if args.dry_run:
        spectra, configurations = load_global_fit_inputs(config)
        shared, local = resolve_global_parameter_names(config, configurations)
        _json_output(
            {
                "model": config.name,
                "spectra": list(spectra),
                "shared_parameters": list(shared),
                "local_parameters": {key: list(value) for key, value in local.items()},
                "output": output,
                "optimizer_ran": False,
                "files_written": False,
            }
        )
        return 0

    result = fit_global_configuration(config)
    save_global_fit_result(result, output, overwrite=args.overwrite)
    _json_output(
        {
            "model": config.name,
            "global_fit_result": output,
            "spectra": list(result.spectrum_hashes),
            "shared_parameters": result.shared_parameters,
            "local_parameters": result.local_parameters,
            "success": result.convergence.get("success", False),
            "fit_statistics": result.fit_statistics,
            "warnings": result.warnings,
        }
    )
    return 0


def _run_validate_sample(args: argparse.Namespace) -> int:
    """Validate the active artifacts linked from one sample manifest."""
    result = validate_sample(
        _repository(args),
        args.sample,
        require_calibrated=args.require_calibrated,
    )
    _json_output(result)
    return 0 if result["valid"] else 1


def _run_cleanup(args: argparse.Namespace) -> int:
    """List or remove only allowlisted generated files."""
    files = clean_generated(_repository(args), dry_run=args.dry_run)
    prefix = "Would remove" if args.dry_run else "Removed"
    for path in files:
        print(f"{prefix}: {path}")
    print(f"{prefix} {len(files)} generated file(s).")
    return 0


def _run_wizard(args: argparse.Namespace) -> int:
    """Guide fitting, review, calibration, plotting, and final validation."""
    # Sample selection precedes every workflow that can write repository state.
    project = _project(args)
    root = project.root
    samples = sorted(path.name for path in project.data_raw.iterdir() if path.is_dir())
    print("Available samples:")
    for index, sample in enumerate(samples, 1):
        print(f"[{index}] {sample}")
    print(f"[{len(samples) + 1}] Cancel")
    choice = input("Choose a sample number: ").strip()
    if not choice.isdigit() or int(choice) not in range(1, len(samples) + 1):
        print("Wizard cancelled; no files were changed.")
        return 0
    sample = samples[int(choice) - 1]
    _json_output(inspect_sample(root, sample))
    ensure_sample_manifest(root, sample)
    # Candidate generation and region reviews retain their standalone prompt order.
    if not _candidate_paths(root, sample, "C1s") and _yes("Fit the configured candidate models now?"):
        _run_fit_sample(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                overwrite_candidates=False,
                overwrite_figures=False,
            )
        )
    for region in ("C1s", "N1s", "O1s", "Cl2p"):
        manifest = load_sample_manifest(sample_manifest_path(root, sample))
        if _candidate_paths(root, sample, region) and region not in manifest.reviewed_uncalibrated:
            if _yes(f"Review persisted {region} candidates now?"):
                _run_review(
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
    if "Survey" not in manifest.reviewed_uncalibrated and _yes("Review the raw Survey acquisition now?"):
        _run_review_spectrum(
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
    if manifest.calibration_status != "calibrated" and _yes("Prepare sample-wide calibration now?"):
        component = input("C 1s reference component key: ").strip()
        label = input("Reference component display label: ").strip()
        _run_calibrate(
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
    if manifest.calibration_status == "calibrated" and _yes("Generate the final C 1s PNG and PDF now?"):
        _run_plot_region(
            argparse.Namespace(
                project=str(root),
                sample=sample,
                region="C1s",
                recipe=str(project.configs / "plots" / "c1s_publication.json"),
                output_dir=None,
                overwrite=False,
                dry_run=False,
            )
        )
    validation = validate_sample(root, sample, require_calibrated=manifest.calibration_status == "calibrated")
    _json_output(validation)
    print("Back up data/raw, artifacts/reviewed, and configs. Plots can be regenerated.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Construct the complete ``xps-fit`` parser without parsing or dispatching."""
    parser = argparse.ArgumentParser(
        prog="xps-fit", description="Persist, review, calibrate, validate, and plot XPS results."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--project",
        "--repository",
        dest="project",
        help="project root or a directory inside it (default: discover from current directory)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="create a standalone XPS analysis project")
    init_parser.add_argument("project_name", help="new project directory")

    plot_parser = subparsers.add_parser("plot", help="render one result or an ordered multipanel comparison")
    plot_parser.add_argument(
        "sources", nargs="+", help="fit bundle directory, full-result JSON, or CSV/XLSX curve table"
    )
    plot_parser.add_argument(
        "--metadata", action="append", help="metadata JSON paired with a CSV/XLSX source; repeat in source order"
    )
    plot_parser.add_argument("--recipe", required=True, help="validated plotting recipe JSON")
    plot_parser.add_argument("--output-dir", help="output directory (default: configured plots directory)")
    plot_parser.add_argument("--output-name", help="filesystem-safe output stem overriding the recipe")
    plot_parser.add_argument("--sample-label", action="append", help="panel label; repeat in source order")
    plot_parser.add_argument("--overwrite", action="store_true", help="replace an existing output with the same name")
    plot_parser.add_argument(
        "--dry-run", action="store_true", help="validate inputs and print planned paths without writing figures"
    )
    plot_parser.add_argument("--verbose", action="store_true", help="show a traceback for unexpected failures")

    inspect_parser = subparsers.add_parser("inspect-sample", help="inspect raw files and artifact states")
    inspect_parser.add_argument("--sample", required=True)

    subparsers.add_parser("doctor", help="check project, dependencies, folders, and permissions")

    fit_region_parser = subparsers.add_parser("fit-region", help="persist configured candidates before diagnostics")
    fit_region_parser.add_argument("--sample", required=True)
    fit_region_parser.add_argument("--region", required=True)
    fit_region_parser.add_argument("--config", action="append", help="candidate configuration; repeat as needed")
    fit_region_parser.add_argument("--overwrite-candidates", action="store_true")
    fit_region_parser.add_argument("--overwrite-figures", action="store_true")
    fit_region_parser.add_argument(
        "--dry-run", action="store_true", help="show raw input and validated candidate configurations without fitting"
    )

    fit_sample_parser = subparsers.add_parser("fit-sample", help="fit every region with discovered configurations")
    fit_sample_parser.add_argument("--sample", required=True)
    fit_sample_parser.add_argument("--overwrite-candidates", action="store_true")
    fit_sample_parser.add_argument("--overwrite-figures", action="store_true")

    global_fit_parser = subparsers.add_parser(
        "global-fit", help="simultaneously fit related spectra with shared parameters"
    )
    global_fit_parser.add_argument("global_model", help="global model JSON configuration")
    global_fit_parser.add_argument("--output", help="global result JSON path")
    global_fit_parser.add_argument("--overwrite", action="store_true")
    global_fit_parser.add_argument(
        "--dry-run", action="store_true", help="validate spectra, models, and parameter selectors without fitting"
    )

    review_parser = subparsers.add_parser("review-region", help="approve one persisted candidate explicitly")
    review_parser.add_argument("--sample", required=True)
    review_parser.add_argument("--region", required=True)
    review_parser.add_argument("--candidate", help="candidate model name or bundle directory name")
    review_parser.add_argument("--reject-all", action="store_true", help="explicitly reject every persisted candidate")
    review_parser.add_argument("--reviewer")
    review_parser.add_argument("--note", action="append")
    review_parser.add_argument("--approve", action="store_true", help="explicitly approve the selected candidate")
    review_parser.add_argument(
        "--confirm-checks",
        action="store_true",
        help="confirm residual, background, assignment, constraint, and warning inspection",
    )
    review_parser.add_argument("--replace-active", action="store_true")

    review_spectrum_parser = subparsers.add_parser(
        "review-spectrum", help="review a raw Survey without inventing fit components"
    )
    review_spectrum_parser.add_argument("--sample", required=True)
    review_spectrum_parser.add_argument("--region", default="Survey")
    review_spectrum_parser.add_argument("--reviewer")
    review_spectrum_parser.add_argument("--note", action="append")
    review_spectrum_parser.add_argument("--approve", action="store_true")
    review_spectrum_parser.add_argument("--replace-active", action="store_true")

    calibrate_parser = subparsers.add_parser("calibrate-sample", help="apply one reviewed C 1s shift sample-wide")
    calibrate_parser.add_argument("--sample", required=True)
    calibrate_parser.add_argument("--reference-region", default="C1s")
    calibrate_parser.add_argument("--reference-component", required=True)
    calibrate_parser.add_argument("--reference-component-label", default="Aromatic C=C/C-C")
    calibrate_parser.add_argument("--target-energy", type=float, default=284.8)
    calibrate_parser.add_argument("--reviewer")
    calibrate_parser.add_argument("--rationale")
    calibrate_parser.add_argument("--allow-incomplete", action="store_true")
    calibrate_parser.add_argument("--yes", action="store_true", help="confirm the printed calibration plan")

    plot_region_parser = subparsers.add_parser("plot-region", help="plot one calibrated reviewed region")
    plot_region_parser.add_argument("--sample", required=True)
    plot_region_parser.add_argument("--region", required=True)
    plot_region_parser.add_argument("--recipe", required=True)
    plot_region_parser.add_argument("--output-dir")
    plot_region_parser.add_argument("--overwrite", action="store_true")
    plot_region_parser.add_argument("--dry-run", action="store_true")
    plot_region_parser.add_argument(
        "--include-diagnostics",
        action="store_true",
        help="write non-blocking JSON and Markdown fit diagnostics beside the figure",
    )

    plot_sample_parser = subparsers.add_parser("plot-sample", help="plot every calibrated region and sample panel")
    plot_sample_parser.add_argument("--sample", required=True)
    plot_sample_parser.add_argument("--recipe", required=True)
    plot_sample_parser.add_argument("--output-dir")
    plot_sample_parser.add_argument("--overwrite", action="store_true")
    plot_sample_parser.add_argument("--dry-run", action="store_true")
    plot_sample_parser.add_argument(
        "--include-diagnostics",
        action="store_true",
        help="write non-blocking diagnostics for each fitted region",
    )

    validate_bundle_parser = subparsers.add_parser("validate-bundle", help="audit one scientific artifact bundle")
    validate_bundle_parser.add_argument("path")
    validate_bundle_parser.add_argument("--require-calibrated", action="store_true")

    diagnose_parser = subparsers.add_parser(
        "diagnose",
        help="write statistical and numerical diagnostics for one fit bundle",
    )
    diagnose_parser.add_argument("fit_bundle")
    diagnose_parser.add_argument("--output-dir")
    diagnose_parser.add_argument("--output-name", help="filesystem-safe output stem")
    diagnose_parser.add_argument("--overwrite", action="store_true")
    diagnose_parser.add_argument("--dry-run", action="store_true")

    validate_sample_parser = subparsers.add_parser("validate-sample", help="audit linked sample artifacts")
    validate_sample_parser.add_argument("--sample", required=True)
    validate_sample_parser.add_argument("--require-calibrated", action="store_true")

    validate_calibration_parser = subparsers.add_parser(
        "validate-calibration", help="audit calibrated sample artifacts and their common record"
    )
    validate_calibration_parser.add_argument("--sample", required=True)
    validate_calibration_parser.set_defaults(require_calibrated=True)

    cleanup_parser = subparsers.add_parser("clean-generated", help="remove only allowlisted disposable outputs")
    cleanup_parser.add_argument("--dry-run", action="store_true")

    subparsers.add_parser("wizard", help="start the guided beginner workflow")
    return parser


CommandHandler = Callable[[argparse.Namespace], int]
_COMMAND_HANDLERS: dict[str, CommandHandler] = {
    "init": _run_init,
    "plot": _run_stored_plot,
    "inspect-sample": _run_inspect,
    "doctor": _run_doctor,
    "fit-region": _run_fit_region,
    "fit-sample": _run_fit_sample,
    "global-fit": _run_global_fit,
    "review-region": _run_review,
    "review-spectrum": _run_review_spectrum,
    "calibrate-sample": _run_calibrate,
    "plot-region": _run_plot_region,
    "plot-sample": _run_plot_sample,
    "validate-bundle": _run_validate_bundle,
    "diagnose": _run_diagnose,
    "validate-sample": _run_validate_sample,
    "validate-calibration": _run_validate_sample,
    "clean-generated": _run_cleanup,
    "wizard": _run_wizard,
}


def main(argv: list[str] | None = None) -> int:
    """Parse ``xps-fit`` arguments, dispatch a workflow, and return its exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return _COMMAND_HANDLERS[args.command](args)
    except Exception as exc:
        if getattr(args, "verbose", False):
            raise
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
