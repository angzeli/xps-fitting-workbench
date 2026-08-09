"""Shared resolution helpers for paths recorded in artifact provenance."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


def resolve_recorded_file(
    value: str | Path,
    *,
    relative_roots: Iterable[str | Path],
) -> Path | None:
    """Return the first existing file using the caller-defined root order.

    Absolute provenance paths are considered directly. Relative paths are
    resolved under each supplied root in order, so lifecycle-specific search
    policy remains with the caller.
    """
    recorded = Path(value)
    candidates = (
        (recorded,)
        if recorded.is_absolute()
        else tuple(Path(root) / recorded for root in relative_roots)
    )
    return next((candidate.resolve() for candidate in candidates if candidate.is_file()), None)
