"""Area-normalised peak profiles on coordinate arrays expressed in like units."""

from __future__ import annotations

import numpy as np
from scipy.special import voigt_profile


def gaussian(x: np.ndarray, area: float, centre: float, fwhm: float) -> np.ndarray:
    """Evaluate a Gaussian on ``x`` with integral ``area`` and the supplied FWHM."""
    sigma = fwhm / (2 * np.sqrt(2 * np.log(2)))
    return area * np.exp(-0.5 * ((x - centre) / sigma) ** 2) / (sigma * np.sqrt(2 * np.pi))


def lorentzian(x: np.ndarray, area: float, centre: float, fwhm: float) -> np.ndarray:
    """Evaluate a Lorentzian on ``x`` with integral ``area`` and supplied FWHM."""
    gamma = fwhm / 2
    return area * gamma / (np.pi * ((x - centre) ** 2 + gamma**2))


def pseudo_voigt(x: np.ndarray, area: float, centre: float, fwhm: float, fraction: float = 0.5) -> np.ndarray:
    """Mix equal-FWHM profiles using a Lorentzian fraction in ``[0, 1]``."""
    if not 0 <= fraction <= 1:
        raise ValueError("fraction must lie in [0, 1]")
    return fraction * lorentzian(x, area, centre, fwhm) + (1 - fraction) * gaussian(x, area, centre, fwhm)


def voigt(x: np.ndarray, area: float, centre: float, fwhm_g: float, fwhm_l: float) -> np.ndarray:
    """Evaluate an area-normalised Voigt from Gaussian and Lorentzian FWHM values."""
    sigma = fwhm_g / (2 * np.sqrt(2 * np.log(2)))
    gamma = fwhm_l / 2
    return area * voigt_profile(x - centre, sigma, gamma)


def asymmetric_gaussian(
    x: np.ndarray,
    area: float,
    centre: float,
    fwhm: float,
    asymmetry: float,
) -> np.ndarray:
    """Evaluate an area-normalised split Gaussian.

    Positive asymmetry broadens the higher-coordinate half and narrows the
    lower-coordinate half. At zero asymmetry the result is exactly Gaussian.
    ``fwhm`` is the symmetric reference width before the two half-widths split.
    """
    if fwhm <= 0 or not np.isfinite(fwhm):
        raise ValueError("fwhm must be finite and positive")
    if not np.isfinite(asymmetry) or not -1 < asymmetry < 1:
        raise ValueError("asymmetry must be finite and lie strictly within (-1, 1)")
    coordinate = np.asarray(x, dtype=float)
    sigma = fwhm / (2 * np.sqrt(2 * np.log(2)))
    sigma_left = sigma * (1 - asymmetry)
    sigma_right = sigma * (1 + asymmetry)
    width = np.where(coordinate < centre, sigma_left, sigma_right)
    normalisation = np.sqrt(np.pi / 2) * (sigma_left + sigma_right)
    return area * np.exp(-0.5 * np.square((coordinate - centre) / width)) / normalisation


def doniach_sunjic(
    x: np.ndarray,
    area: float,
    centre: float,
    fwhm: float,
    asymmetry: float,
) -> np.ndarray:
    """Evaluate a finite-window area-normalised Doniach-Sunjic profile.

    Positive asymmetry produces the characteristic tail toward higher binding
    energy. ``centre`` is the threshold location and ``fwhm`` is the Lorentzian
    FWHM recovered at zero asymmetry. Because the ideal asymmetric profile has
    a long non-integrable tail, ``area`` denotes the integral on the supplied
    fitting grid.
    """
    coordinate = np.asarray(x, dtype=float)
    if coordinate.ndim != 1 or coordinate.size < 2 or not np.all(np.isfinite(coordinate)):
        raise ValueError("x must contain at least two finite coordinates")
    if np.any(np.diff(np.sort(coordinate)) <= 0):
        raise ValueError("x coordinates must be unique")
    if fwhm <= 0 or not np.isfinite(fwhm):
        raise ValueError("fwhm must be finite and positive")
    if not np.isfinite(asymmetry) or not 0 <= asymmetry < 1:
        raise ValueError("Doniach-Sunjic asymmetry must lie in [0, 1)")

    scale = fwhm / 2
    reduced = (centre - coordinate) / scale
    phase = np.pi * asymmetry / 2 + (1 - asymmetry) * np.arctan(reduced)
    profile = np.cos(phase) / np.power(1 + np.square(reduced), (1 - asymmetry) / 2)
    profile = np.maximum(profile, 0)
    order = np.argsort(coordinate)
    sorted_x = coordinate[order]
    sorted_profile = profile[order]
    integral = float(
        np.sum(0.5 * (sorted_profile[:-1] + sorted_profile[1:]) * np.diff(sorted_x))
    )
    if integral <= np.finfo(float).eps:
        raise ValueError("Doniach-Sunjic profile has zero area on the supplied grid")
    return area * profile / integral


LINE_SHAPES = {
    "asymmetric_gaussian": asymmetric_gaussian,
    "doniach_sunjic": doniach_sunjic,
    "gaussian": gaussian,
    "lorentzian": lorentzian,
    "pseudo_voigt": pseudo_voigt,
    "voigt": voigt,
}
