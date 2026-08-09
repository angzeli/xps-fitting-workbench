"""Fitting, diagnostics, and validation CLI commands."""

from __future__ import annotations

import argparse
import json
from typing import Any

from .artifacts import validate_fit_bundle
from .cli_support import json_output, project, project_path, repository
from .diagnostics import build_diagnostic_report, save_diagnostic_report
from .export import load_fit_bundle
from .global_configuration import (
    fit_global_configuration,
    load_global_config,
    load_global_fit_inputs,
    resolve_global_parameter_names,
)
from .global_result import save_global_fit_result
from .naming import make_output_name, validate_output_stem
from .project_workflow import discover_fit_configs, fit_region_candidates, validate_sample
from .spectrum_artifacts import validate_spectrum_bundle


def run_fit_region(args: argparse.Namespace) -> int:
    """Fit and persist configured candidate models for one sample region."""
    result = fit_region_candidates(
        repository(args),
        args.sample,
        args.region,
        configuration_paths=tuple(args.config or ()),
        overwrite_candidates=args.overwrite_candidates,
        overwrite_figures=args.overwrite_figures,
        dry_run=args.dry_run,
    )
    json_output(result)
    return 0


def run_fit_sample(args: argparse.Namespace) -> int:
    """Fit each region that has discoverable candidate configurations."""
    root = repository(args)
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
    json_output({"sample": args.sample, "regions": fitted, "review_required": True})
    return 0


def run_validate_bundle(args: argparse.Namespace) -> int:
    """Validate one fit or spectrum bundle and print its report."""
    active_project = project(args)
    path = project_path(active_project, args.path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    report: Any
    if manifest.get("format") == "xps-fitting-workbench-fit-bundle":
        report = validate_fit_bundle(
            path,
            require_calibrated=args.require_calibrated,
            repository_root=active_project.root,
        )
        print(report.format_text())
    else:
        report = validate_spectrum_bundle(
            path,
            require_calibrated=args.require_calibrated,
            repository_root=active_project.root,
        )
        json_output(report.__dict__)
    return 0 if report.publication_eligible else 1


def run_diagnose(args: argparse.Namespace) -> int:
    """Generate JSON and Markdown diagnostics for one intact fit bundle."""
    active_project = project(args)
    bundle = project_path(active_project, args.fit_bundle)
    validation = validate_fit_bundle(bundle, repository_root=active_project.root)
    if validation.errors:
        raise ValueError("fit bundle failed integrity or provenance validation:\n" + "\n".join(validation.errors))
    result = load_fit_bundle(bundle)
    report = build_diagnostic_report(result, source_bundle=bundle)
    output_directory = (
        project_path(active_project, args.output_dir) if args.output_dir else active_project.reports / "diagnostics"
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
    json_output(
        {
            "source_bundle": bundle,
            "summary": report.to_dict()["summary"],
            "outputs": paths,
            "dry_run": args.dry_run,
        }
    )
    return 0


def run_global_fit(args: argparse.Namespace) -> int:
    """Validate, execute, and persist one simultaneous multi-spectrum fit."""
    active_project = project(args)
    model_path = project_path(active_project, args.global_model)
    config = load_global_config(model_path)
    output = (
        project_path(active_project, args.output)
        if args.output
        else active_project.reports / f"{validate_output_stem(model_path.stem)}.global-fit.json"
    )
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"global fit output already exists: {output}; pass --overwrite to replace it")
    if args.dry_run:
        spectra, configurations = load_global_fit_inputs(config)
        shared, local = resolve_global_parameter_names(config, configurations)
        json_output(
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
    json_output(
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


def run_validate_sample(args: argparse.Namespace) -> int:
    """Validate the active artifacts linked from one sample manifest."""
    result = validate_sample(
        repository(args),
        args.sample,
        require_calibrated=args.require_calibrated,
    )
    json_output(result)
    return 0 if result["valid"] else 1
