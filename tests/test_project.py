"""Verify standalone project creation, discovery, and health reporting."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xps_fitting.cli import main
from xps_fitting.project import discover_project, initialise_project, load_project
from xps_fitting.project_workflow import discover_fit_configs, sample_manifest_path, sample_raw_directory


def test_init_creates_a_standalone_project_without_checkout_markers(tmp_path, capsys) -> None:
    destination = tmp_path / "independent-study"

    assert main(["init", str(destination)]) == 0

    output = json.loads(capsys.readouterr().out)
    assert Path(output["project"]) == destination
    assert Path(output["configuration"]) == destination / "project.yaml"
    assert (destination / "project.yaml").is_file()
    assert all(
        (destination / relative).is_dir()
        for relative in ("data/raw", "configs", "artifacts", "reports", "plots")
    )
    assert not (destination / ".git").exists()
    assert not (destination / "pyproject.toml").exists()


def test_discovery_walks_up_from_nested_project_directories(tmp_path) -> None:
    root = initialise_project(tmp_path / "study#1")
    nested = root / "data" / "raw" / "sample"
    nested.mkdir()

    project = discover_project(nested)

    assert project.root == root
    assert project.name == "study#1"
    assert project.plots == root / "plots"


def test_configured_directories_drive_workflow_paths(tmp_path) -> None:
    root = tmp_path / "custom"
    root.mkdir()
    (root / "project.yaml").write_text(
        "\n".join(
            (
                "format: xps-fitting-workbench-project",
                "schema_version: 1",
                "name: custom-layout",
                "data_raw: inputs",
                "configs: models",
                "artifacts: evidence",
                "reports: analysis-reports",
                "plots: rendered-plots",
                "",
            )
        ),
        encoding="utf-8",
    )
    for relative in ("inputs", "models/fits", "evidence", "analysis-reports", "rendered-plots"):
        (root / relative).mkdir(parents=True)
    fit_config = root / "models" / "fits" / "sample_a_c1s_candidate.json"
    fit_config.write_text("{}", encoding="utf-8")

    assert sample_raw_directory(root, "Sample-A") == root / "inputs" / "Sample-A"
    assert sample_manifest_path(root, "Sample-A") == root / "evidence/reviewed/Sample-A/sample_manifest.json"
    assert discover_fit_configs(root, "Sample-A", "C1s") == (fit_config,)


def test_project_configuration_rejects_paths_outside_the_project(tmp_path) -> None:
    root = initialise_project(tmp_path / "unsafe")
    configuration = root / "project.yaml"
    configuration.write_text(
        configuration.read_text(encoding="utf-8").replace("data_raw: data/raw", "data_raw: ../raw"),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="escapes the project"):
        load_project(root)


def test_doctor_discovers_nested_project_and_reports_missing_folders(tmp_path, monkeypatch, capsys) -> None:
    root = initialise_project(tmp_path / "doctor-study")
    monkeypatch.chdir(root / "data" / "raw")

    assert main(["doctor"]) == 0
    healthy = json.loads(capsys.readouterr().out)
    assert healthy["healthy"] is True
    assert healthy["project_path"] == str(root)
    assert healthy["missing_folders"] == []

    (root / "reports").rmdir()
    assert main(["doctor"]) == 1
    unhealthy = json.loads(capsys.readouterr().out)
    assert unhealthy["project_valid"] is True
    assert unhealthy["healthy"] is False
    assert unhealthy["missing_folders"] == [str(root / "reports")]
