"""Immutable diagnostic report artifacts and deterministic persistence."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .._version import __version__
from ..artifacts import bundle_scientific_sha256, fit_configuration_sha256
from ..export import load_fit_bundle
from ..integrity import sha256_json, validate_result_integrity
from ..naming import validate_output_stem
from ..result import FitResult
from .complexity import diagnose_model_complexity
from .correlations import diagnose_correlations
from .parameters import diagnose_parameters
from .residuals import diagnose_residuals
from .warnings import DiagnosticFinding, diagnose_scientific_safeguards, freeze_value, thaw_value

DIAGNOSTIC_REPORT_FORMAT = "xps-fitting-workbench-diagnostic-report"
DIAGNOSTIC_REPORT_SCHEMA_VERSION = 1
CHEMICAL_VALIDITY_DISCLAIMER = (
    "Diagnostics identify statistical, numerical, and modelling concerns only; "
    "they do not establish or reject chemical correctness."
)


def _utc_now() -> str:
    """Return the diagnostic generation time in ISO 8601 UTC form."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class DiagnosticReport:
    """Store immutable numerical findings tied to one exact fitted result.

    All hashes are lowercase SHA-256 values. Nested summary and metric containers
    are recursively frozen so the report cannot be altered after construction.
    """

    artifact_id: str
    created_at: str
    source_fit_result_sha256: str
    configuration_sha256: str
    software_version: str
    summary: Mapping[str, Any]
    warnings: tuple[DiagnosticFinding, ...]
    metrics: Mapping[str, Any]
    source_fit_bundle: str | None = None
    source_fit_bundle_sha256: str | None = None
    schema_version: int = DIAGNOSTIC_REPORT_SCHEMA_VERSION
    format: str = DIAGNOSTIC_REPORT_FORMAT

    def __post_init__(self) -> None:
        """Validate immutable identity fields and freeze nested containers."""
        if self.format != DIAGNOSTIC_REPORT_FORMAT or self.schema_version != DIAGNOSTIC_REPORT_SCHEMA_VERSION:
            raise ValueError("unsupported diagnostic report format or schema version")
        for name, value in (
            ("source_fit_result_sha256", self.source_fit_result_sha256),
            ("configuration_sha256", self.configuration_sha256),
        ):
            if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
                raise ValueError(f"{name} must be a lowercase SHA-256 value")
        if self.source_fit_bundle_sha256 is not None and len(self.source_fit_bundle_sha256) != 64:
            raise ValueError("source_fit_bundle_sha256 must be a SHA-256 value")
        try:
            datetime.fromisoformat(self.created_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("created_at must be an ISO 8601 timestamp") from exc
        if not self.artifact_id or not self.software_version:
            raise ValueError("diagnostic artifact identity and software version are required")
        object.__setattr__(self, "summary", freeze_value(self.summary))
        object.__setattr__(self, "warnings", tuple(self.warnings))
        object.__setattr__(self, "metrics", freeze_value(self.metrics))

    def to_dict(self) -> dict[str, Any]:
        """Return the versioned JSON artifact representation."""
        return {
            "format": self.format,
            "schema_version": self.schema_version,
            "artifact_id": self.artifact_id,
            "created_at": self.created_at,
            "software_version": self.software_version,
            "source": {
                "fit_result_sha256": self.source_fit_result_sha256,
                "configuration_sha256": self.configuration_sha256,
                "fit_bundle": self.source_fit_bundle,
                "fit_bundle_sha256": self.source_fit_bundle_sha256,
            },
            "summary": thaw_value(self.summary),
            "warnings": [warning.to_dict() for warning in self.warnings],
            "metrics": thaw_value(self.metrics),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DiagnosticReport":
        """Load and validate a report from its versioned JSON representation."""
        source = dict(data.get("source", {}))
        warnings = tuple(
            DiagnosticFinding(
                code=str(item["code"]),
                category=str(item["category"]),
                severity=str(item["severity"]),
                message=str(item["message"]),
                evidence=dict(item.get("evidence", {})),
            )
            for item in data.get("warnings", [])
        )
        return cls(
            artifact_id=str(data["artifact_id"]),
            created_at=str(data["created_at"]),
            source_fit_result_sha256=str(source["fit_result_sha256"]),
            configuration_sha256=str(source["configuration_sha256"]),
            software_version=str(data["software_version"]),
            summary=dict(data.get("summary", {})),
            warnings=warnings,
            metrics=dict(data.get("metrics", {})),
            source_fit_bundle=source.get("fit_bundle"),
            source_fit_bundle_sha256=source.get("fit_bundle_sha256"),
            schema_version=int(data.get("schema_version", 0)),
            format=str(data.get("format", "")),
        )

    def to_markdown(self) -> str:
        """Format a stable analyst-facing report with complete numerical metrics."""
        source_bundle = self.source_fit_bundle or "not recorded"
        bundle_hash = self.source_fit_bundle_sha256 or "not recorded"
        rows = [
            "# XPS diagnostic report",
            "",
            f"> {CHEMICAL_VALIDITY_DISCLAIMER}",
            "",
            "## Provenance",
            "",
            f"- Diagnostic artifact: `{self.artifact_id}`",
            f"- Generated: `{self.created_at}`",
            f"- Software version: `{self.software_version}`",
            f"- Source fit result SHA-256: `{self.source_fit_result_sha256}`",
            f"- Configuration SHA-256: `{self.configuration_sha256}`",
            f"- Source fit bundle: `{source_bundle}`",
            f"- Source bundle SHA-256: `{bundle_hash}`",
            "",
            "## Summary",
            "",
        ]
        rows.extend(f"- {key.replace('_', ' ').capitalize()}: {value}" for key, value in self.summary.items())
        rows.extend(["", "## Findings", ""])
        if self.warnings:
            rows.extend(
                [
                    "| Severity | Category | Code | Finding |",
                    "|---|---|---|---|",
                    *[
                        f"| {warning.severity} | {warning.category} | `{warning.code}` | {warning.message} |"
                        for warning in self.warnings
                    ],
                ]
            )
        else:
            rows.append("No diagnostic thresholds were crossed. This is not evidence of chemical correctness.")
        rows.extend(
            [
                "",
                "## Numerical metrics",
                "",
                "```json",
                json.dumps(thaw_value(self.metrics), indent=2, sort_keys=True, allow_nan=False),
                "```",
                "",
            ]
        )
        return "\n".join(rows)


def _fit_result_sha256(result: FitResult) -> str:
    """Hash the complete JSON-safe fitted-result contract."""
    return sha256_json(result.to_dict())


def build_diagnostic_report(
    result: FitResult,
    *,
    source_bundle: str | Path | None = None,
    created_at: str | None = None,
) -> DiagnosticReport:
    """Evaluate one result and construct an immutable provenance-linked report."""
    validate_result_integrity(result)
    fit_hash = _fit_result_sha256(result)
    configuration_hash = fit_configuration_sha256(result)
    bundle_path: str | None = None
    bundle_hash: str | None = None
    if source_bundle is not None:
        resolved = Path(source_bundle).resolve()
        stored_result = load_fit_bundle(resolved)
        if _fit_result_sha256(stored_result) != fit_hash:
            raise ValueError("source bundle does not contain the supplied fitted result")
        bundle_path = str(resolved)
        bundle_hash = bundle_scientific_sha256(resolved)

    residual_metrics, residual_findings = diagnose_residuals(result.residual)
    parameter_metrics, parameter_findings = diagnose_parameters(result)
    correlation_metrics, correlation_findings = diagnose_correlations(result)
    complexity_metrics, complexity_findings = diagnose_model_complexity(result)
    safeguard_metrics, safeguard_findings = diagnose_scientific_safeguards(result)
    source_warnings = tuple(
        DiagnosticFinding(
            code=f"source_fit_warning_{index:03d}",
            category="source_fit",
            severity="warning",
            message=message,
            evidence={"source": "FitResult.warnings"},
        )
        for index, message in enumerate(result.warnings, 1)
    )
    findings = (
        *residual_findings,
        *parameter_findings,
        *correlation_findings,
        *complexity_findings,
        *safeguard_findings,
        *source_warnings,
    )
    warning_count = sum(finding.severity == "warning" for finding in findings)
    info_count = sum(finding.severity == "info" for finding in findings)
    summary = {
        "status": "concerns_detected" if warning_count else "no_threshold_concerns",
        "warning_count": warning_count,
        "information_count": info_count,
        "structured_residual_detected": residual_metrics["structured_residual_detected"],
        "chemical_correctness_assessed": False,
        "interpretation": CHEMICAL_VALIDITY_DISCLAIMER,
    }
    metrics = {
        "residuals": residual_metrics,
        "parameters": parameter_metrics,
        "correlations": correlation_metrics,
        "model_complexity": complexity_metrics,
        "scientific_safeguards": safeguard_metrics,
    }
    identity = sha256_json(
        {"fit_result_sha256": fit_hash, "configuration_sha256": configuration_hash, "software_version": __version__}
    )[:20]
    return DiagnosticReport(
        artifact_id=f"xps-diagnostic-{identity}",
        created_at=created_at or _utc_now(),
        source_fit_result_sha256=fit_hash,
        configuration_sha256=configuration_hash,
        software_version=__version__,
        summary=summary,
        warnings=findings,
        metrics=metrics,
        source_fit_bundle=bundle_path,
        source_fit_bundle_sha256=bundle_hash,
    )


def diagnostic_output_paths(directory: str | Path, *, stem: str = "diagnostics") -> dict[str, Path]:
    """Return deterministic JSON and Markdown diagnostic artifact paths."""
    output_directory = Path(directory)
    safe_stem = validate_output_stem(stem)
    return {
        "json": output_directory / f"{safe_stem}.json",
        "markdown": output_directory / f"{safe_stem}.md",
    }


def save_diagnostic_report(
    report: DiagnosticReport,
    directory: str | Path,
    *,
    stem: str = "diagnostics",
    overwrite: bool = False,
    dry_run: bool = False,
) -> dict[str, Path]:
    """Persist JSON and Markdown without silently replacing prior evidence."""
    paths = diagnostic_output_paths(directory, stem=stem)
    collisions = [path for path in paths.values() if path.exists()]
    if collisions and not overwrite:
        raise FileExistsError("diagnostic output already exists: " + ", ".join(str(path) for path in collisions))
    if dry_run:
        return paths
    Path(directory).mkdir(parents=True, exist_ok=True)
    paths["json"].write_text(
        json.dumps(report.to_dict(), indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    paths["markdown"].write_text(report.to_markdown(), encoding="utf-8")
    return paths


def load_diagnostic_report(path: str | Path) -> DiagnosticReport:
    """Load and validate a persisted JSON diagnostic artifact."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("diagnostic report must be a JSON object")
    return DiagnosticReport.from_dict(data)
