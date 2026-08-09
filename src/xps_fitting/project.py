"""Standalone XPS project layout creation and discovery."""

from __future__ import annotations

import json
from dataclasses import dataclass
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
_PATH_KEYS = ("data_raw", "configs", "artifacts", "reports", "plots")


@dataclass(frozen=True)
class ProjectConfig:
    """Validated paths and identity loaded from one ``project.yaml`` file."""

    root: Path
    name: str
    data_raw: Path
    configs: Path
    artifacts: Path
    reports: Path
    plots: Path
    configuration_file: Path


def _parse_project_yaml(path: Path) -> dict[str, str]:
    """Parse the intentionally flat project schema without a YAML dependency."""
    values: dict[str, str] = {}
    for line_number, source_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = source_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"invalid {PROJECT_FILENAME} line {line_number}: expected key: value")
        key, raw_value = (part.strip() for part in line.split(":", 1))
        if not key or not raw_value:
            raise ValueError(f"invalid {PROJECT_FILENAME} line {line_number}: empty key or value")
        if key in values:
            raise ValueError(f"duplicate {PROJECT_FILENAME} key: {key}")
        if raw_value.startswith('"'):
            try:
                parsed = json.loads(raw_value)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid quoted value for {key}") from exc
            if not isinstance(parsed, str):
                raise ValueError(f"{PROJECT_FILENAME} value for {key} must be text")
            values[key] = parsed
        else:
            values[key] = raw_value
    return values


def _resolve_project_directory(root: Path, key: str, value: str) -> Path:
    """Resolve one configured directory while preventing project-root escape."""
    relative = Path(value)
    if relative.is_absolute():
        raise ValueError(f"{PROJECT_FILENAME} {key} must be relative to the project")
    resolved = (root / relative).resolve()
    if resolved == root:
        raise ValueError(f"{PROJECT_FILENAME} {key} must name a project subdirectory")
    if root not in resolved.parents:
        raise ValueError(f"{PROJECT_FILENAME} {key} escapes the project directory")
    return resolved


def load_project(path: str | Path) -> ProjectConfig:
    """Load and validate a project configuration file or its parent directory."""
    supplied = Path(path).resolve()
    configuration_file = supplied / PROJECT_FILENAME if supplied.is_dir() else supplied
    if not configuration_file.is_file():
        raise FileNotFoundError(f"project configuration is missing: {configuration_file}")
    values = _parse_project_yaml(configuration_file)
    required = {"format", "schema_version", "name", *_PATH_KEYS}
    missing = sorted(required - values.keys())
    unknown = sorted(values.keys() - required)
    if missing:
        raise ValueError(f"{PROJECT_FILENAME} is missing keys: {', '.join(missing)}")
    if unknown:
        raise ValueError(f"{PROJECT_FILENAME} has unknown keys: {', '.join(unknown)}")
    if values["format"] != PROJECT_FORMAT:
        raise ValueError(f"unsupported project format: {values['format']}")
    if values["schema_version"] != str(PROJECT_SCHEMA_VERSION):
        raise ValueError(f"unsupported project schema version: {values['schema_version']}")
    if not values["name"].strip():
        raise ValueError("project name must not be empty")

    root = configuration_file.parent
    directories = {key: _resolve_project_directory(root, key, values[key]) for key in _PATH_KEYS}
    if len(set(directories.values())) != len(directories):
        raise ValueError(f"{PROJECT_FILENAME} directory paths must be distinct")
    return ProjectConfig(
        root=root,
        name=values["name"],
        data_raw=directories["data_raw"],
        configs=directories["configs"],
        artifacts=directories["artifacts"],
        reports=directories["reports"],
        plots=directories["plots"],
        configuration_file=configuration_file,
    )


def discover_project(start: str | Path = ".") -> ProjectConfig:
    """Find and load the nearest project above ``start``."""
    supplied = Path(start).resolve()
    if supplied.is_file() and supplied.name == PROJECT_FILENAME:
        return load_project(supplied)
    anchor = supplied if supplied.is_dir() else supplied.parent
    for candidate in (anchor, *anchor.parents):
        configuration_file = candidate / PROJECT_FILENAME
        if configuration_file.is_file():
            return load_project(configuration_file)
    raise FileNotFoundError(f"no {PROJECT_FILENAME} found above {anchor}")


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
