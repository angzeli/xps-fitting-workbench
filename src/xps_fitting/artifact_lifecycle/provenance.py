"""Shared resolution helpers for paths recorded in artifact provenance."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


def discover_project_root(anchor: str | Path, explicit: str | Path | None = None) -> Path | None:
    """Prefer an explicit project root, then search ``anchor`` and its parents."""
    if explicit is not None:
        return Path(explicit).resolve()
    resolved = Path(anchor).resolve()
    for parent in (resolved, *resolved.parents):
        if (parent / "project.yaml").is_file():
            return parent
    return None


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
    return resolve_recorded_path(value, relative_roots=relative_roots, require_file=True)


def resolve_recorded_path(
    value: str | Path,
    *,
    relative_roots: Iterable[str | Path],
    require_file: bool = False,
) -> Path | None:
    """Return the first existing path using the caller-defined root order."""
    recorded = Path(value)
    candidates = (
        (recorded,)
        if recorded.is_absolute()
        else tuple(Path(root) / recorded for root in relative_roots)
    )
    predicate = Path.is_file if require_file else Path.exists
    return next((candidate.resolve() for candidate in candidates if predicate(candidate)), None)
