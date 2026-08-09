"""Statistical and numerical diagnostics for stored XPS fit results.

Diagnostics describe residual structure, parameter identifiability, and model
complexity. They do not assign peaks or determine chemical correctness.
"""

from .complexity import diagnose_model_complexity
from .correlations import diagnose_correlations
from .parameters import diagnose_parameters
from .report import (
    DiagnosticReport,
    build_diagnostic_report,
    diagnostic_output_paths,
    load_diagnostic_report,
    save_diagnostic_report,
)
from .residuals import diagnose_residuals, statistics
from .warnings import DiagnosticFinding, diagnose_scientific_safeguards

__all__ = [
    "DiagnosticFinding",
    "DiagnosticReport",
    "build_diagnostic_report",
    "diagnose_correlations",
    "diagnose_model_complexity",
    "diagnose_parameters",
    "diagnose_residuals",
    "diagnose_scientific_safeguards",
    "diagnostic_output_paths",
    "load_diagnostic_report",
    "save_diagnostic_report",
    "statistics",
]
