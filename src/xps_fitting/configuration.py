"""Validated peak, constraint, and staged-optimisation configuration contracts."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .backgrounds import BackgroundConfig, resolve_background_config


@dataclass
class PeakConfig:
    """Configure the initial values, bounds, and links for one fitted peak.

    Centres and FWHM values are in eV, and area scales an area-normalised
    line shape. For pseudo-Voigt peaks, ``fraction`` is the Lorentzian
    contribution in ``[0, 1]``. Group names share FWHM or fraction values; link
    pairs express an energy offset in eV or an area ratio relative to another
    peak label. Peak order is significant when grouped values are resolved.
    """

    label: str
    centre: float
    centre_bounds: tuple[float, float]
    area: float
    area_bounds: tuple[float, float] = (0.0, float("inf"))
    fwhm: float = 1.4
    fwhm_bounds: tuple[float, float] = (0.2, 3.0)
    line_shape: str = "pseudo_voigt"
    fraction: float = 0.5
    fraction_bounds: tuple[float, float] = (0.0, 1.0)
    fixed: tuple[str, ...] = ()
    width_group: str | None = None
    fraction_group: str | None = None
    centre_offset_from: tuple[str, float] | None = None
    area_ratio_to: tuple[str, float] | None = None
    asymmetry: float = 0.0
    asymmetry_bounds: tuple[float, float] = (0.0, 0.4)
    asymmetry_justification: str | None = None

    def __post_init__(self) -> None:
        """Validate scalar domains and inclusive parameter bounds in declaration order."""
        for name, value, bounds in (
            ("centre", self.centre, self.centre_bounds),
            ("area", self.area, self.area_bounds),
            ("fwhm", self.fwhm, self.fwhm_bounds),
            ("fraction", self.fraction, self.fraction_bounds),
            ("asymmetry", self.asymmetry, self.asymmetry_bounds),
        ):
            if len(bounds) != 2 or bounds[0] > bounds[1]:
                raise ValueError(f"{self.label} {name} bounds are invalid")
            if not math.isfinite(value):
                raise ValueError(f"{self.label} {name} must be finite")
            if bounds[0] > value or value > bounds[1]:
                raise ValueError(f"{self.label} {name} is outside its bounds")
        if self.area < 0 or self.fwhm <= 0:
            raise ValueError("area must be non-negative and FWHM positive")
        if self.area_bounds[0] < 0 or self.fwhm_bounds[0] <= 0:
            raise ValueError("area bounds must be non-negative and FWHM bounds positive")
        if self.fraction_bounds[0] < 0 or self.fraction_bounds[1] > 1:
            raise ValueError("fraction bounds must lie within [0, 1]")
        if self.line_shape not in {
            "asymmetric_gaussian",
            "doniach_sunjic",
            "gaussian",
            "lorentzian",
            "pseudo_voigt",
        }:
            raise ValueError(f"unsupported fitting line shape: {self.line_shape}")
        if self.line_shape == "asymmetric_gaussian" and (
            self.asymmetry_bounds[0] <= -1 or self.asymmetry_bounds[1] >= 1
        ):
            raise ValueError("asymmetric Gaussian bounds must lie strictly within (-1, 1)")
        if self.line_shape == "doniach_sunjic" and (
            self.asymmetry_bounds[0] < 0 or self.asymmetry_bounds[1] >= 1
        ):
            raise ValueError("Doniach-Sunjic asymmetry bounds must lie in [0, 1)")
        if self.asymmetry_justification is not None and not isinstance(self.asymmetry_justification, str):
            raise ValueError("asymmetry_justification must be text when supplied")
        unknown_fixed = set(self.fixed) - {"area", "centre", "fwhm", "fraction", "asymmetry"}
        if unknown_fixed:
            raise ValueError(f"unsupported fixed parameters: {sorted(unknown_fixed)}")


@dataclass
class FitConfig:
    """Configure one candidate model and its staged constrained optimisation.

    Peak order is preserved. ``multistart`` and ``random_seed`` control seeded
    initial-value perturbations, while ``release_fraction`` adds the fraction
    stage. ``max_background_iterations`` limits Shirley updates per stage, and
    ``width_penalty`` penalises FWHM differences between adjacent peaks.
    """

    name: str
    region: str
    peaks: list[PeakConfig]
    background: str | Mapping[str, Any] | BackgroundConfig = "linear"
    robust_loss: str = "linear"
    multistart: int = 1
    random_seed: int = 0
    release_fraction: bool = False
    max_background_iterations: int = 3
    width_penalty: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    _background_model: BackgroundConfig | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Validate optimizer options, unique labels, and shared-value groups."""
        if not self.name.strip() or not self.region.strip() or not self.peaks:
            raise ValueError("fit name, region, and at least one peak are required")
        resolved_background = resolve_background_config(self.background)
        if (
            self._background_model is not None
            and isinstance(self.background, str)
            and self.background == self._background_model.type
        ):
            resolved_background = self._background_model
        self._background_model = resolved_background
        # Keep the long-standing string interface while retaining the complete
        # versioned specification for evaluation and artifact serialization.
        self.background = self._background_model.type
        if self.robust_loss not in {"linear", "soft_l1", "huber", "cauchy", "arctan"}:
            raise ValueError("unsupported least-squares robust loss")
        if isinstance(self.multistart, bool) or not isinstance(self.multistart, int) or self.multistart < 1:
            raise ValueError("multistart must be a positive integer")
        if (
            isinstance(self.max_background_iterations, bool)
            or not isinstance(self.max_background_iterations, int)
            or self.max_background_iterations < 1
        ):
            raise ValueError("max_background_iterations must be a positive integer")
        if not math.isfinite(self.width_penalty) or self.width_penalty < 0:
            raise ValueError("width_penalty must be finite and non-negative")
        labels = [peak.label for peak in self.peaks]
        if len(labels) != len(set(labels)):
            raise ValueError("peak labels must be unique")
        # One parameter value represents each group, so all members need the
        # same initial value and bounds.
        for attribute in ("width_group", "fraction_group"):
            groups: dict[str, list[PeakConfig]] = {}
            for peak in self.peaks:
                group = getattr(peak, attribute)
                if group:
                    groups.setdefault(group, []).append(peak)
            parameter = "fwhm" if attribute == "width_group" else "fraction"
            for group, peaks in groups.items():
                values = {getattr(peak, parameter) for peak in peaks}
                bounds = {tuple(getattr(peak, f"{parameter}_bounds")) for peak in peaks}
                if len(values) != 1 or len(bounds) != 1:
                    raise ValueError(f"shared {parameter} group {group!r} requires identical initials and bounds")

    def to_dict(self) -> dict[str, Any]:
        """Return the complete nested configuration as a dictionary."""
        data = asdict(self)
        data.pop("_background_model")
        data["background"] = self.background_model.to_dict()
        return data

    @property
    def background_model(self) -> BackgroundConfig:
        """Return the validated, versioned background specification."""
        if self._background_model is None:  # pragma: no cover - guarded by dataclass construction
            raise RuntimeError("background configuration was not initialized")
        return self._background_model


def load_config(path: str | Path) -> FitConfig:
    """Load JSON and validate both per-peak fields and cross-peak references."""
    with Path(path).open(encoding="utf-8") as stream:
        data = json.load(stream)
    data["peaks"] = [PeakConfig(**peak) for peak in data["peaks"]]
    config = FitConfig(**data)
    # Defer the import to keep the configuration/constraint dependency acyclic.
    from .constraints import validate_links

    validate_links(config.peaks)
    return config
