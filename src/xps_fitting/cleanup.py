"""Allowlist-only cleanup for disposable generated outputs."""

from __future__ import annotations

import shutil
from pathlib import Path

from .project import discover_project


def generated_cleanup_plan(repository_root: str | Path) -> tuple[Path, ...]:
    """List files beneath explicit generated roots after path-safety checks.

    Symlinked targets, paths outside the project, and protected raw/reviewed
    trees are rejected before any file list is returned.
    """
    project = discover_project(repository_root)
    root = project.root
    protected = (project.data_raw.resolve(), (project.artifacts / "reviewed").resolve())
    files: list[Path] = []
    targets = (project.plots / "diagnostic",)
    for target in targets:
        if target.is_symlink():
            raise ValueError(f"refusing to clean a symlinked generated directory: {target}")
        resolved = target.resolve()
        if root not in resolved.parents or any(resolved == item or item in resolved.parents for item in protected):
            raise ValueError(f"generated cleanup target is outside its allowlist: {target}")
        if resolved.is_dir():
            files.extend(path for path in sorted(resolved.rglob("*")) if path.is_file())
    return tuple(files)


def clean_generated(repository_root: str | Path, *, dry_run: bool = True) -> tuple[Path, ...]:
    """Delete only allowlisted roots, or return the identical plan in dry-run mode."""
    project = discover_project(repository_root)
    files = generated_cleanup_plan(project.root)
    if dry_run:
        return files
    for target in (project.plots / "diagnostic",):
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
    return files
