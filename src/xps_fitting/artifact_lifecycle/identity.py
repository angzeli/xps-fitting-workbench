"""Shared artifact identity, region, provenance-path, and hash operations."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..integrity import sha256_json
from ..result import FitResult


def utc_now() -> str:
    """Return the current UTC timestamp in ISO 8601 form."""
    return datetime.now(timezone.utc).isoformat()


def canonical_region(value: str) -> str:
    """Return the compact canonical spelling used in artifact paths and records."""
    compact = "".join(character for character in value if character.isalnum()).casefold()
    aliases = {"c1s": "C1s", "n1s": "N1s", "o1s": "O1s", "cl2p": "Cl2p", "survey": "Survey"}
    return aliases.get(compact, value.strip().replace(" ", ""))


def display_region(value: str) -> str:
    """Return a publication-style core-level label when an alias is recognised."""
    canonical = canonical_region(value)
    return {"C1s": "C 1s", "N1s": "N 1s", "O1s": "O 1s", "Cl2p": "Cl 2p"}.get(canonical, canonical)


def portable_path(path: str | Path, repository_root: str | Path | None = None) -> str:
    """Represent a path relative to the project when it lies within that root."""
    resolved = Path(path).resolve()
    root = Path(repository_root).resolve() if repository_root is not None else None
    if root is not None and resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix()
    return str(resolved)


def classify_origin(value: object) -> str:
    """Classify a recorded data origin as experimental, synthetic, or unclassified."""
    origin = str(value or "").strip().casefold()
    if any(marker in origin for marker in ("synthetic", "fixture", "generated")):
        return "synthetic"
    if origin == "experimental":
        return "experimental"
    return "unclassified"


def fit_configuration_sha256(result: FitResult) -> str:
    """Hash the JSON-safe configuration representation stored in a bundle."""
    return sha256_json(result.to_dict()["configuration"])


def bundle_scientific_sha256(directory: str | Path) -> str:
    """Hash a bundle's immutable identity and member-file integrity records."""
    manifest = json.loads((Path(directory) / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") not in {
        "xps-fitting-workbench-fit-bundle",
        "xps-fitting-workbench-spectrum-bundle",
    }:
        raise ValueError(f"unsupported scientific artifact bundle: {directory}")
    artifact = manifest.get("artifact") or {}
    return sha256_json(
        {
            "artifact_id": artifact.get("artifact_id"),
            "integrity": manifest.get("integrity", {}),
        }
    )
