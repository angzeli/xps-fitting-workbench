"""Statistical and numerical diagnostics for stored XPS fit results.

Diagnostics describe residual structure, parameter identifiability, and model
complexity. They do not assign peaks or determine chemical correctness.
"""

from .complexity import diagnose_model_complexity
from .correlations import diagnose_correlations
from .parameters import diagnose_parameters
from .residuals import diagnose_residuals, statistics
from .warnings import DiagnosticFinding

__all__ = [
    "DiagnosticFinding",
    "diagnose_correlations",
    "diagnose_model_complexity",
    "diagnose_parameters",
    "diagnose_residuals",
    "statistics",
]
