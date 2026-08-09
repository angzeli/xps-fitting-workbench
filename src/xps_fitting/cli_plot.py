"""Stored-result and publication plotting CLI commands."""

from __future__ import annotations

import argparse
from dataclasses import replace

from .cli_support import json_output, metadata_sources, print_paths, project, project_path
from .naming import make_output_name, result_output_name, validate_output_stem
from .plotting.configuration import load_plot_config
from .plotting.io import load_curve_result
from .plotting.recipes import plot_from_config, plot_series_from_config
from .project_workflow import sample_manifest_path
from .publication import plot_publication_region, plot_publication_sample


def run_stored_plot(args: argparse.Namespace) -> int:
    """Render one stored result or an ordered multipanel comparison."""
    active_project = project(args)
    config = load_plot_config(project_path(active_project, args.recipe))
    metadata = metadata_sources(args.metadata, len(args.sources))
    sources = [project_path(active_project, source) for source in args.sources]
    metadata_paths = [None if value is None else project_path(active_project, value) for value in metadata]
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
    output_directory = project_path(active_project, args.output_dir) if args.output_dir else active_project.plots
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
    print_paths(paths, dry_run=args.dry_run)
    return 0


def run_plot_region(args: argparse.Namespace) -> int:
    """Render one calibrated, reviewed region with provenance disclosure."""
    active_project = project(args)
    root = active_project.root
    figure, _, paths, provenance = plot_publication_region(
        sample_manifest_path(root, args.sample),
        args.region,
        project_path(active_project, args.recipe),
        project_path(active_project, args.output_dir)
        if args.output_dir
        else active_project.plots / "final" / args.sample,
        repository_root=root,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        include_diagnostics=getattr(args, "include_diagnostics", False),
    )
    import matplotlib.pyplot as plt

    plt.close(figure)
    print_paths(paths, dry_run=args.dry_run)
    print(f"Calibration offset: {provenance['energy_offset_eV']:+.8g} eV")
    print(f"Reviewed source: {provenance['reviewed_calibrated_bundle']}")
    return 0


def run_plot_sample(args: argparse.Namespace) -> int:
    """Render every calibrated region and the configured sample panel."""
    active_project = project(args)
    root = active_project.root
    outputs, provenance = plot_publication_sample(
        sample_manifest_path(root, args.sample),
        project_path(active_project, args.recipe),
        project_path(active_project, args.output_dir)
        if args.output_dir
        else active_project.plots / "final" / args.sample,
        repository_root=root,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        include_diagnostics=getattr(args, "include_diagnostics", False),
    )
    json_output(
        {
            "sample": args.sample,
            "calibration_offset_eV": provenance["energy_offset_eV"],
            "input_artifacts": provenance["source_reviewed_bundles"],
            "outputs": outputs,
            "dry_run": args.dry_run,
        }
    )
    return 0
