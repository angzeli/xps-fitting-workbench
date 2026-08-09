"""Serializable result contract for simultaneous fitting of related spectra."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .integrity import sha256_json, validate_result_integrity
from .result import FitResult
from .spectrum import Spectrum

GLOBAL_FIT_RESULT_FORMAT = "xps-fitting-workbench-global-fit-result"
GLOBAL_FIT_RESULT_SCHEMA_VERSION = 1


def _jsonable(value: Any) -> Any:
    """Convert nested NumPy values to finite JSON-compatible containers."""
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return _jsonable(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def spectrum_sha256(spectrum: Spectrum) -> str:
    """Hash the numerical spectrum and source metadata in canonical form."""
    return sha256_json(
        {
            "binding_energy_eV": spectrum.binding_energy.tolist(),
            "intensity": spectrum.intensity.tolist(),
            "region": spectrum.region,
            "sample_name": spectrum.sample_name,
            "source_file": spectrum.source_file,
            "metadata": spectrum.metadata,
            "acquisition_metadata": spectrum.acquisition_metadata,
        }
    )


@dataclass
class GlobalFitResult:
    """Store one joint solution and its spectrum-specific fitted projections.

    Parameter order names the rows and columns of ``covariance``. Shared names use
    ``shared:<peak>.<parameter>``; local names use
    ``local:<spectrum_id>:<peak>.<parameter>``. Each nested ``FitResult`` retains
    the aligned curves for its own binding-energy grid and local background.
    """

    spectrum_hashes: dict[str, str]
    shared_parameters: dict[str, float]
    local_parameters: dict[str, dict[str, float]]
    covariance: np.ndarray | None
    covariance_parameter_order: tuple[str, ...]
    optimisation_history: list[dict[str, float | int]]
    spectrum_results: dict[str, FitResult]
    fit_statistics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    configuration: dict[str, Any] = field(default_factory=dict)
    convergence: dict[str, Any] = field(default_factory=dict)
    software_versions: dict[str, str] = field(default_factory=dict)
    format: str = GLOBAL_FIT_RESULT_FORMAT
    schema_version: int = GLOBAL_FIT_RESULT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate spectrum identity, parameter finiteness, and covariance shape."""
        if self.format != GLOBAL_FIT_RESULT_FORMAT or self.schema_version != GLOBAL_FIT_RESULT_SCHEMA_VERSION:
            raise ValueError("unsupported global fit result format or schema version")
        spectrum_ids = set(self.spectrum_hashes)
        if not spectrum_ids or set(self.local_parameters) != spectrum_ids or set(self.spectrum_results) != spectrum_ids:
            raise ValueError("spectrum hashes, local parameters, and spectrum results must use identical IDs")
        for spectrum_id, digest in self.spectrum_hashes.items():
            if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
                raise ValueError(f"invalid spectrum SHA-256 for {spectrum_id!r}")
        parameter_values = [*self.shared_parameters.values()]
        parameter_values.extend(value for parameters in self.local_parameters.values() for value in parameters.values())
        if not all(math.isfinite(float(value)) for value in parameter_values):
            raise ValueError("global fitted parameters must be finite")
        if len(set(self.covariance_parameter_order)) != len(self.covariance_parameter_order):
            raise ValueError("covariance parameter names must be unique")
        if self.covariance is not None:
            covariance = np.asarray(self.covariance, dtype=float)
            expected = (len(self.covariance_parameter_order), len(self.covariance_parameter_order))
            if covariance.shape != expected or not np.all(np.isfinite(covariance)):
                raise ValueError("global covariance must be a finite square matrix matching parameter order")
            self.covariance = covariance
        for result in self.spectrum_results.values():
            validate_result_integrity(result)

    def to_dict(self) -> dict[str, Any]:
        """Return the complete versioned JSON representation."""
        data = asdict(self)
        data["spectrum_results"] = {
            spectrum_id: result.to_dict() for spectrum_id, result in self.spectrum_results.items()
        }
        return _jsonable(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GlobalFitResult":
        """Reconstruct and validate a global result from JSON-compatible data."""
        from .plotting.io import fit_result_from_dict

        covariance_data = data.get("covariance")
        return cls(
            spectrum_hashes={str(key): str(value) for key, value in data["spectrum_hashes"].items()},
            shared_parameters={str(key): float(value) for key, value in data["shared_parameters"].items()},
            local_parameters={
                str(spectrum_id): {str(key): float(value) for key, value in parameters.items()}
                for spectrum_id, parameters in data["local_parameters"].items()
            },
            covariance=None if covariance_data is None else np.asarray(covariance_data, dtype=float),
            covariance_parameter_order=tuple(data.get("covariance_parameter_order", ())),
            optimisation_history=[dict(item) for item in data.get("optimisation_history", [])],
            spectrum_results={
                str(spectrum_id): fit_result_from_dict(dict(result))
                for spectrum_id, result in data["spectrum_results"].items()
            },
            fit_statistics=dict(data.get("fit_statistics", {})),
            warnings=list(data.get("warnings", [])),
            configuration=dict(data.get("configuration", {})),
            convergence=dict(data.get("convergence", {})),
            software_versions={str(key): str(value) for key, value in data.get("software_versions", {}).items()},
            format=str(data.get("format", "")),
            schema_version=int(data.get("schema_version", 0)),
        )


def save_global_fit_result(
    result: GlobalFitResult,
    path: str | Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Persist one complete global result without silently replacing evidence."""
    destination = Path(path)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"global fit result already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(result.to_dict(), indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return destination


def load_global_fit_result(path: str | Path) -> GlobalFitResult:
    """Load and validate one persisted global fit result."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("global fit result must be a JSON object")
    return GlobalFitResult.from_dict(data)
