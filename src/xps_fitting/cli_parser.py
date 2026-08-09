"""Argument parser construction for the ``xps-fit`` entry point."""

from __future__ import annotations

import argparse

from ._version import __version__


def build_parser() -> argparse.ArgumentParser:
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
