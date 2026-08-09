"""Standalone XPS project layout creation and discovery."""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_FORMAT = "xps-fitting-workbench-project"
PROJECT_SCHEMA_VERSION = 1
PROJECT_FILENAME = "project.yaml"
PROJECT_DIRECTORIES = (
    Path("data") / "raw",
    Path("configs"),
    Path("artifacts"),
    Path("reports"),
    Path("plots"),
)


def project_configuration_text(name: str) -> str:
    """Return the small, dependency-free YAML project configuration."""
    return "\n".join(
        (
            f"format: {PROJECT_FORMAT}",
            f"schema_version: {PROJECT_SCHEMA_VERSION}",
            f"name: {json.dumps(name)}",
            "data_raw: data/raw",
            "configs: configs",
            "artifacts: artifacts",
            "reports: reports",
            "plots: plots",
            "",
        )
    )


def initialise_project(project_name: str | Path, *, parent: str | Path = ".") -> Path:
    """Create a standalone project directory and return its resolved path."""
    supplied = Path(project_name)
    target = supplied if supplied.is_absolute() else Path(parent) / supplied
    target = target.resolve()
    if target.exists():
        raise FileExistsError(f"project destination already exists: {target}")
    if not target.name.strip():
        raise ValueError("project name must not be empty")

    target.mkdir(parents=True)
    for relative in PROJECT_DIRECTORIES:
        (target / relative).mkdir(parents=True)
    (target / PROJECT_FILENAME).write_text(
        project_configuration_text(target.name),
        encoding="utf-8",
    )
    return target
