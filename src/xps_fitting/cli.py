"""Command-line dispatch for the ``xps-fit`` entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from .cli_fit import (
    run_diagnose,
    run_fit_region,
    run_fit_sample,
    run_global_fit,
    run_validate_bundle,
    run_validate_sample,
)
from .cli_parser import build_parser as _build_parser
from .cli_plot import run_plot_region, run_plot_sample, run_stored_plot
from .cli_project import run_cleanup, run_doctor, run_init, run_inspect
from .cli_review import run_calibrate, run_review, run_review_spectrum
from .cli_wizard import run_wizard

CommandHandler = Callable[[argparse.Namespace], int]
_COMMAND_HANDLERS: dict[str, CommandHandler] = {
    "init": run_init,
    "plot": run_stored_plot,
    "inspect-sample": run_inspect,
    "doctor": run_doctor,
    "fit-region": run_fit_region,
    "fit-sample": run_fit_sample,
    "global-fit": run_global_fit,
    "review-region": run_review,
    "review-spectrum": run_review_spectrum,
    "calibrate-sample": run_calibrate,
    "plot-region": run_plot_region,
    "plot-sample": run_plot_sample,
    "validate-bundle": run_validate_bundle,
    "diagnose": run_diagnose,
    "validate-sample": run_validate_sample,
    "validate-calibration": run_validate_sample,
    "clean-generated": run_cleanup,
    "wizard": run_wizard,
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
