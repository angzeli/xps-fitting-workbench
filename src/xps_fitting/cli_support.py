"""Shared project and output helpers for CLI command modules."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .project import ProjectConfig, discover_project


def metadata_sources(values: list[str] | None, count: int) -> list[str | None]:
    """Align optional metadata sources one-to-one with ordered plot inputs."""
    if not values:
        return [None] * count
    if len(values) != count:
        raise ValueError("repeat --metadata once for each input source")
    return list(values)


def print_paths(paths: dict[str, Path], *, dry_run: bool) -> None:
    """Print created or planned output paths in mapping order."""
    prefix = "Would create" if dry_run else "Created"
    for path in paths.values():
        print(f"{prefix}: {path}")


def json_output(value: Any) -> None:
    """Print a stable, indented JSON representation of CLI output."""
    print(json.dumps(value, indent=2, default=str))


def project(args: argparse.Namespace) -> ProjectConfig:
    """Resolve the project option through ``project.yaml`` discovery."""
    return discover_project(project_start(args))


def project_start(args: argparse.Namespace) -> str | Path:
    """Return the explicit project anchor or the current directory."""
    return getattr(args, "project", None) or getattr(args, "repository", None) or "."


def repository(args: argparse.Namespace) -> Path:
    """Return the active project root for legacy workflow interfaces."""
    return project(args).root


def project_path(active_project: ProjectConfig, value: str | Path) -> Path:
    """Resolve a CLI path relative to the active project when needed."""
    supplied = Path(value)
    return supplied.resolve() if supplied.is_absolute() else (active_project.root / supplied).resolve()
