"""Validated JSON configuration for simultaneous multi-spectrum fitting."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Mapping

from .configuration import FitConfig, load_config
from .global_fit import _free_parameter_names, fit_spectra_jointly
from .global_result import GlobalFitResult
from .io import read_csv, read_xlsx
from .io_vgd import read_vgd
from .spectrum import Spectrum


@dataclass(frozen=True)
class GlobalSpectrumConfig:
    """Identify one spectrum and its local model configuration files."""

    id: str
    spectrum: Path
    configuration: Path
    spectrum_index: int = 0
    energy_column: str | None = None
    intensity_column: str | None = None

    def __post_init__(self) -> None:
        """Validate identifiers, file presence, and source-specific options."""
        if not self.id.strip():
            raise ValueError("global spectrum ID is required")
        if not self.spectrum.is_file():
            raise FileNotFoundError(f"global spectrum file is missing: {self.spectrum}")
        if not self.configuration.is_file():
            raise FileNotFoundError(f"local fit configuration is missing: {self.configuration}")
        if (
            isinstance(self.spectrum_index, bool)
            or not isinstance(self.spectrum_index, int)
            or self.spectrum_index < 0
        ):
            raise ValueError("spectrum_index must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-compatible input record."""
        return {
            "id": self.id,
            "spectrum": str(self.spectrum),
            "configuration": str(self.configuration),
            "spectrum_index": self.spectrum_index,
            "energy_column": self.energy_column,
            "intensity_column": self.intensity_column,
        }


@dataclass(frozen=True)
class GlobalFitConfig:
    """Declare related spectra plus shared and spectrum-local parameter selectors."""

    name: str
    spectra: tuple[GlobalSpectrumConfig, ...]
    shared_parameters: tuple[str, ...]
    local_parameters: tuple[str, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Require unique spectra and non-overlapping selector declarations."""
        if not self.name.strip():
            raise ValueError("global model name is required")
        if len(self.spectra) < 2:
            raise ValueError("global fitting requires at least two spectrum entries")
        ids = [item.id for item in self.spectra]
        if len(ids) != len(set(ids)):
            raise ValueError("global spectrum IDs must be unique")
        for name, selectors in (
            ("shared_parameters", self.shared_parameters),
            ("local_parameters", self.local_parameters),
        ):
            if not selectors or len(selectors) != len(set(selectors)):
                raise ValueError(f"{name} must contain unique selectors")
            if any(not selector.strip() for selector in selectors):
                raise ValueError(f"{name} selectors must not be blank")

    def to_dict(self) -> dict[str, Any]:
        """Return the resolved, provenance-ready global configuration."""
        return {
            "name": self.name,
            "spectra": [item.to_dict() for item in self.spectra],
            "shared_parameters": list(self.shared_parameters),
            "local_parameters": list(self.local_parameters),
            "metadata": dict(self.metadata),
        }


def _resolved_path(value: Any, base_directory: Path, field_name: str) -> Path:
    """Resolve a required path relative to the global configuration file."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"global spectrum {field_name} must be a path string")
    path = Path(value)
    return (base_directory / path).resolve() if not path.is_absolute() else path.resolve()


def load_global_config(path: str | Path) -> GlobalFitConfig:
    """Load a global model JSON file and resolve all declared input paths."""
    source = Path(path).resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("global model configuration must be a JSON object")
    unknown = set(data) - {"name", "spectra", "shared_parameters", "local_parameters", "metadata"}
    if unknown:
        raise ValueError(f"unknown global configuration fields: {sorted(unknown)}")
    raw_spectra = data.get("spectra")
    if not isinstance(raw_spectra, list):
        raise ValueError("global configuration spectra must be a list")
    spectra: list[GlobalSpectrumConfig] = []
    for item in raw_spectra:
        if not isinstance(item, dict):
            raise ValueError("each global spectrum entry must be an object")
        entry_unknown = set(item) - {
            "id",
            "spectrum",
            "configuration",
            "spectrum_index",
            "energy_column",
            "intensity_column",
        }
        if entry_unknown:
            raise ValueError(f"unknown global spectrum fields: {sorted(entry_unknown)}")
        spectra.append(
            GlobalSpectrumConfig(
                id=str(item.get("id", "")),
                spectrum=_resolved_path(item.get("spectrum"), source.parent, "spectrum"),
                configuration=_resolved_path(item.get("configuration"), source.parent, "configuration"),
                spectrum_index=item.get("spectrum_index", 0),
                energy_column=None if item.get("energy_column") is None else str(item["energy_column"]),
                intensity_column=(
                    None if item.get("intensity_column") is None else str(item["intensity_column"])
                ),
            )
        )
    shared = data.get("shared_parameters")
    local = data.get("local_parameters")
    if not isinstance(shared, list) or not all(isinstance(value, str) for value in shared):
        raise ValueError("shared_parameters must be a list of selectors")
    if not isinstance(local, list) or not all(isinstance(value, str) for value in local):
        raise ValueError("local_parameters must be a list of selectors")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("global configuration metadata must be an object")
    return GlobalFitConfig(
        name=str(data.get("name", "")),
        spectra=tuple(spectra),
        shared_parameters=tuple(shared),
        local_parameters=tuple(local),
        metadata=metadata,
    )


def _load_spectrum(entry: GlobalSpectrumConfig) -> Spectrum:
    """Load one configured CSV, XLSX, or VGD spectrum without changing its scale."""
    suffix = entry.spectrum.suffix.casefold()
    if suffix == ".csv":
        spectrum = read_csv(
            entry.spectrum,
            energy_column=entry.energy_column or "binding_energy_eV",
            intensity_column=entry.intensity_column or "intensity",
        )
    elif suffix in {".xlsx", ".xls"}:
        spectrum = read_xlsx(
            entry.spectrum,
            energy_column=entry.energy_column or "binding_energy_eV",
            intensity_column=entry.intensity_column or "intensity",
        )
    elif suffix == ".vgd":
        spectrum = read_vgd(
            entry.spectrum,
            spectrum_index=entry.spectrum_index,
            intensity_column=entry.intensity_column or "corrected_intensity",
        )
    else:
        raise ValueError(f"unsupported global spectrum format: {entry.spectrum}")
    return replace(spectrum, sample_name=entry.id, source_file=str(entry.spectrum))


def load_global_fit_inputs(
    config: GlobalFitConfig,
) -> tuple[dict[str, Spectrum], dict[str, FitConfig]]:
    """Load every declared spectrum and local model in configuration order."""
    spectra = {entry.id: _load_spectrum(entry) for entry in config.spectra}
    configurations = {entry.id: load_config(entry.configuration) for entry in config.spectra}
    return spectra, configurations


def _selector_matches(selector: str, candidates: list[str]) -> list[str]:
    """Return candidate parameter names matching one exact or wildcard selector."""
    return [name for name in candidates if fnmatchcase(name, selector)]


def resolve_global_parameter_names(
    config: GlobalFitConfig,
    configurations: Mapping[str, FitConfig],
) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]]]:
    """Expand selectors and require complete, non-overlapping parameter coverage."""
    spectrum_ids = [entry.id for entry in config.spectra]
    if set(configurations) != set(spectrum_ids):
        raise ValueError("global configuration and local models must use identical spectrum IDs")
    free = {spectrum_id: _free_parameter_names(configurations[spectrum_id]) for spectrum_id in spectrum_ids}
    common = [name for name in free[spectrum_ids[0]] if all(name in free[item] for item in spectrum_ids[1:])]

    shared: list[str] = []
    for selector in config.shared_parameters:
        matches = _selector_matches(selector, common)
        if not matches:
            raise ValueError(f"shared parameter selector {selector!r} matches no common free parameter")
        shared.extend(name for name in matches if name not in shared)

    local_selectors = [selector for selector in config.local_parameters if selector != "background"]
    local: dict[str, tuple[str, ...]] = {}
    selector_match_count = {selector: 0 for selector in local_selectors}
    for spectrum_id in spectrum_ids:
        names: list[str] = []
        for selector in local_selectors:
            matches = _selector_matches(selector, free[spectrum_id])
            selector_match_count[selector] += len(matches)
            names.extend(name for name in matches if name not in names)
        overlap = set(names) & set(shared)
        if overlap:
            raise ValueError(f"parameters cannot be both shared and local: {sorted(overlap)}")
        expected = set(free[spectrum_id]) - set(shared)
        if set(names) != expected:
            missing = sorted(expected - set(names))
            unexpected = sorted(set(names) - expected)
            raise ValueError(
                f"local selectors do not cover {spectrum_id!r}; missing={missing}, unexpected={unexpected}"
            )
        local[spectrum_id] = tuple(names)
    unmatched = [selector for selector, count in selector_match_count.items() if count == 0]
    if unmatched:
        raise ValueError(f"local parameter selectors match no free parameters: {unmatched}")
    return tuple(shared), local


def fit_global_configuration(config: GlobalFitConfig) -> GlobalFitResult:
    """Load, resolve, and execute one validated simultaneous fit."""
    spectra, configurations = load_global_fit_inputs(config)
    shared, local = resolve_global_parameter_names(config, configurations)
    configuration_record = config.to_dict()
    configuration_record["resolved_fit_configurations"] = {
        spectrum_id: configurations[spectrum_id].to_dict() for spectrum_id in configurations
    }
    configuration_record["resolved_shared_parameters"] = list(shared)
    configuration_record["resolved_local_parameters"] = {
        spectrum_id: list(names) for spectrum_id, names in local.items()
    }
    return fit_spectra_jointly(
        spectra,
        configurations,
        shared_parameters=shared,
        local_parameters=local,
        global_configuration=configuration_record,
    )
