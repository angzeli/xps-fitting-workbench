"""Project creation, inspection, health, and cleanup CLI commands."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import os
import sys
from pathlib import Path

from ._version import __version__
from .cleanup import clean_generated
from .cli_support import json_output, project_start, repository
from .project import discover_project, initialise_project
from .project_workflow import inspect_sample


def run_init(args: argparse.Namespace) -> int:
    """Create a standalone project without requiring an existing checkout."""
    root = initialise_project(args.project_name)
    json_output({"project": root, "configuration": root / "project.yaml"})
    return 0


def run_inspect(args: argparse.Namespace) -> int:
    """Print the project-aware state of one sample."""
    json_output(inspect_sample(repository(args), args.sample))
    return 0


def run_doctor(args: argparse.Namespace) -> int:
    """Check standalone project structure, dependencies, and permissions."""
    dependencies = {
        name: importlib.util.find_spec(name) is not None
        for name in ("lmfit", "matplotlib", "numpy", "openpyxl", "pandas", "scipy", "vgd_reader")
    }
    python_supported = sys.version_info >= (3, 10)
    try:
        installed_version: str | None = importlib.metadata.version("xps-fitting-workbench")
    except importlib.metadata.PackageNotFoundError:
        installed_version = None

    try:
        active_project = discover_project(project_start(args))
    except (FileNotFoundError, OSError, ValueError) as exc:
        report = {
            "healthy": False,
            "project_valid": False,
            "project_error": str(exc),
            "python_path": sys.executable,
            "python_supported": python_supported,
            "package_import_path": str(Path(__file__).resolve().parent),
            "package_version": __version__,
            "installed_distribution_version": installed_version,
            "dependencies": dependencies,
            "missing_folders": [],
            "permissions": {},
        }
        json_output(report)
        return 1

    configured_directories = {
        "data_raw": active_project.data_raw,
        "configs": active_project.configs,
        "artifacts": active_project.artifacts,
        "reports": active_project.reports,
        "plots": active_project.plots,
    }
    directory_checks = {
        name: {
            "path": str(path),
            "exists": path.exists(),
            "is_directory": path.is_dir(),
            "readable": path.is_dir() and os.access(path, os.R_OK | os.X_OK),
            "writable": path.is_dir() and os.access(path, os.W_OK | os.X_OK),
        }
        for name, path in configured_directories.items()
    }
    missing_folders = [
        str(path) for name, path in configured_directories.items() if not directory_checks[name]["is_directory"]
    ]
    permissions = {
        "project_configuration_readable": os.access(active_project.configuration_file, os.R_OK),
        "project_root_readable": os.access(active_project.root, os.R_OK | os.X_OK),
        "project_root_writable": os.access(active_project.root, os.W_OK | os.X_OK),
        "directories": directory_checks,
    }
    directory_permissions_healthy = all(
        path.is_dir() and os.access(path, os.R_OK | os.X_OK) and os.access(path, os.W_OK | os.X_OK)
        for path in configured_directories.values()
    )
    permissions_healthy = (
        directory_permissions_healthy
        and os.access(active_project.configuration_file, os.R_OK)
        and os.access(active_project.root, os.R_OK | os.W_OK | os.X_OK)
    )
    healthy = (
        python_supported
        and installed_version is not None
        and all(dependencies.values())
        and not missing_folders
        and permissions_healthy
    )
    package_path = Path(__file__).resolve().parent
    report = {
        "healthy": healthy,
        "project_valid": True,
        "project_name": active_project.name,
        "project_path": str(active_project.root),
        "project_configuration": str(active_project.configuration_file),
        "python_path": sys.executable,
        "python_supported": python_supported,
        "package_import_path": str(package_path),
        "package_version": __version__,
        "installed_distribution_version": installed_version,
        "dependencies": dependencies,
        "missing_folders": missing_folders,
        "permissions": permissions,
    }
    json_output(report)
    return 0 if report["healthy"] else 1


def run_cleanup(args: argparse.Namespace) -> int:
    """List or remove only allowlisted generated files."""
    files = clean_generated(repository(args), dry_run=args.dry_run)
    prefix = "Would remove" if args.dry_run else "Removed"
    for path in files:
        print(f"{prefix}: {path}")
    print(f"{prefix} {len(files)} generated file(s).")
    return 0
