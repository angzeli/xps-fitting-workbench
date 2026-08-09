"""Registered one-dimensional XPS background models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

import numpy as np

BackgroundEvaluator = Callable[[np.ndarray, np.ndarray, Mapping[str, float]], np.ndarray]
BackgroundValidator = Callable[[Mapping[str, float]], None]


@dataclass(frozen=True)
class BackgroundModel:
    """Define one versioned background implementation for the model registry."""

    type: str
    implementation_version: str
    evaluator: BackgroundEvaluator = field(repr=False, compare=False)
    validator: BackgroundValidator = field(repr=False, compare=False)
    iterative: bool = False


@dataclass(frozen=True)
class BackgroundConfig:
    """Store the resolved type, parameters, and implementation version."""

    type: str
    parameters: Mapping[str, float] = field(default_factory=dict)
    implementation_version: str | None = None

    def __post_init__(self) -> None:
        model = get_background_model(self.type)
        parameters = dict(self.parameters)
        model.validator(parameters)
        if self.implementation_version not in {None, model.implementation_version}:
            raise ValueError(
                f"background {self.type!r} requires implementation version "
                f"{model.implementation_version!r}, not {self.implementation_version!r}"
            )
        object.__setattr__(self, "parameters", parameters)
        object.__setattr__(self, "implementation_version", model.implementation_version)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible provenance record."""
        return {
            "type": self.type,
            "parameters": dict(self.parameters),
            "implementation_version": self.implementation_version,
        }


_BACKGROUND_MODELS: dict[str, BackgroundModel] = {}


def register_background_model(model: BackgroundModel) -> None:
    """Register a uniquely named and versioned background implementation."""
    if not model.type.strip() or not model.implementation_version.strip():
        raise ValueError("background type and implementation version are required")
    if model.type in _BACKGROUND_MODELS:
        raise ValueError(f"background model {model.type!r} is already registered")
    _BACKGROUND_MODELS[model.type] = model


def get_background_model(model_type: str) -> BackgroundModel:
    """Return a registered model or reject an unsupported background type."""
    try:
        return _BACKGROUND_MODELS[model_type]
    except KeyError as exc:
        supported = ", ".join(sorted(_BACKGROUND_MODELS))
        raise ValueError(f"unsupported background type {model_type!r}; choose from {supported}") from exc


def resolve_background_config(value: str | Mapping[str, Any] | BackgroundConfig) -> BackgroundConfig:
    """Normalize legacy names and structured mappings to a versioned config."""
    if isinstance(value, BackgroundConfig):
        return value
    if isinstance(value, str):
        return BackgroundConfig(type=value)
    if not isinstance(value, Mapping):
        raise ValueError("background must be a model name or a configuration mapping")
    unknown = set(value) - {"type", "parameters", "implementation_version"}
    if unknown:
        raise ValueError(f"unknown background configuration fields: {sorted(unknown)}")
    if "type" not in value:
        raise ValueError("background configuration requires a type")
    parameters = value.get("parameters", {})
    if not isinstance(parameters, Mapping):
        raise ValueError("background parameters must be a mapping")
    return BackgroundConfig(
        type=str(value["type"]),
        parameters=parameters,
        implementation_version=(
            None if value.get("implementation_version") is None else str(value["implementation_version"])
        ),
    )


def evaluate_background(
    config: BackgroundConfig,
    energy: np.ndarray,
    intensity: np.ndarray,
) -> np.ndarray:
    """Evaluate a resolved background model on aligned spectrum arrays."""
    x = np.asarray(energy, dtype=float)
    y = np.asarray(intensity, dtype=float)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or x.size < 2:
        raise ValueError("energy and intensity must be aligned 1D arrays")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("energy and intensity must be finite")
    return get_background_model(config.type).evaluator(x, y, config.parameters)


def linear(x: np.ndarray, y_start: float, y_end: float) -> np.ndarray:
    """Interpolate endpoint levels over a non-degenerate one-dimensional coordinate."""
    x = np.asarray(x, dtype=float)
    if x[-1] == x[0]:
        raise ValueError("energy range must be nonzero")
    return y_start + (y_end - y_start) * (x - x[0]) / (x[-1] - x[0])


def shirley(intensity: np.ndarray, *, max_iter: int = 200, tolerance: float = 1e-7) -> np.ndarray:
    """Iterate a discrete Shirley estimate over a finite 1D intensity array.

    Convergence is measured against ``tolerance`` times the larger of one and
    the intensity range. If the positive residual integral is numerically zero,
    the endpoint line is returned.
    """
    y = np.asarray(intensity, dtype=float)
    if y.ndim != 1 or y.size < 2 or not np.all(np.isfinite(y)):
        raise ValueError("intensity must be a finite 1D array")
    background = np.linspace(y[0], y[-1], y.size)
    for _ in range(max_iter):
        positive = np.maximum(y - background, 0)
        cumulative = np.cumsum(positive[::-1])[::-1]
        if cumulative[0] <= np.finfo(float).eps:
            return np.linspace(y[0], y[-1], y.size)
        updated = y[-1] + (y[0] - y[-1]) * cumulative / cumulative[0]
        if np.max(np.abs(updated - background)) <= tolerance * max(1.0, np.ptp(y)):
            return updated
        background = updated
    return background


def tougaard(
    energy: np.ndarray,
    intensity: np.ndarray,
    *,
    b: float = 2866.0,
    c: float = 1643.0,
    offset: float | None = None,
) -> np.ndarray:
    """Evaluate the two-parameter universal Tougaard loss background.

    The package stores binding energy in ascending order, so losses accumulate
    from lower toward higher binding energy. ``b`` and ``c`` are in eV squared;
    ``offset`` is an intensity baseline and defaults to the first data point.
    The discrete integral supports non-uniform energy spacing.
    """
    x = np.asarray(energy, dtype=float)
    y = np.asarray(intensity, dtype=float)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or x.size < 2:
        raise ValueError("energy and intensity must be aligned 1D arrays")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)) or np.any(np.diff(x) <= 0):
        raise ValueError("Tougaard inputs must be finite with strictly ascending energy")
    if not np.isfinite(b) or b < 0 or not np.isfinite(c) or c <= 0:
        raise ValueError("Tougaard b must be non-negative and c must be positive")
    if b > 2 * c:
        raise ValueError("Tougaard b must not exceed 2*c for the universal loss kernel")
    baseline = float(y[0]) if offset is None else float(offset)
    if not np.isfinite(baseline):
        raise ValueError("Tougaard offset must be finite")

    background = np.full_like(y, baseline)
    for index in range(1, x.size):
        loss = x[index] - x[: index + 1]
        kernel = b * loss / np.square(c + np.square(loss))
        integrand = kernel * y[: index + 1]
        steps = np.diff(x[: index + 1])
        background[index] += float(np.sum(0.5 * (integrand[:-1] + integrand[1:]) * steps))
    return background


def _validate_linear(parameters: Mapping[str, float]) -> None:
    if parameters:
        raise ValueError("linear background does not accept parameters")


def _validate_shirley(parameters: Mapping[str, float]) -> None:
    unknown = set(parameters) - {"max_iter", "tolerance"}
    if unknown:
        raise ValueError(f"unknown Shirley background parameters: {sorted(unknown)}")
    max_iter = parameters.get("max_iter", 200)
    tolerance = parameters.get("tolerance", 1e-7)
    if isinstance(max_iter, bool) or int(max_iter) != max_iter or max_iter < 1:
        raise ValueError("Shirley max_iter must be a positive integer")
    if not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Shirley tolerance must be finite and positive")


def _validate_tougaard(parameters: Mapping[str, float]) -> None:
    unknown = set(parameters) - {"b", "c", "offset"}
    if unknown:
        raise ValueError(f"unknown Tougaard background parameters: {sorted(unknown)}")
    b = parameters.get("b", 2866.0)
    c = parameters.get("c", 1643.0)
    offset = parameters.get("offset")
    if isinstance(b, bool) or not np.isfinite(b) or b < 0:
        raise ValueError("Tougaard b must be finite and non-negative")
    if isinstance(c, bool) or not np.isfinite(c) or c <= 0:
        raise ValueError("Tougaard c must be finite and positive")
    if b > 2 * c:
        raise ValueError("Tougaard b must not exceed 2*c for the universal loss kernel")
    if offset is not None and (isinstance(offset, bool) or not np.isfinite(offset)):
        raise ValueError("Tougaard offset must be finite")


def _evaluate_linear(
    energy: np.ndarray,
    intensity: np.ndarray,
    parameters: Mapping[str, float],
) -> np.ndarray:
    del parameters
    return linear(energy, float(intensity[0]), float(intensity[-1]))


def _evaluate_shirley(
    energy: np.ndarray,
    intensity: np.ndarray,
    parameters: Mapping[str, float],
) -> np.ndarray:
    del energy
    return shirley(
        intensity,
        max_iter=int(parameters.get("max_iter", 200)),
        tolerance=float(parameters.get("tolerance", 1e-7)),
    )


def _evaluate_tougaard(
    energy: np.ndarray,
    intensity: np.ndarray,
    parameters: Mapping[str, float],
) -> np.ndarray:
    return tougaard(
        energy,
        intensity,
        b=float(parameters.get("b", 2866.0)),
        c=float(parameters.get("c", 1643.0)),
        offset=None if "offset" not in parameters else float(parameters["offset"]),
    )


register_background_model(
    BackgroundModel("linear", "1", _evaluate_linear, _validate_linear)
)
register_background_model(
    BackgroundModel("shirley", "1", _evaluate_shirley, _validate_shirley, iterative=True)
)
register_background_model(
    BackgroundModel("tougaard", "1", _evaluate_tougaard, _validate_tougaard)
)
