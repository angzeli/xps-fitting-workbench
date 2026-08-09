"""Compatibility façade for fit-artifact lifecycle APIs.

Implementations live in :mod:`xps_fitting.artifact_lifecycle`; imports from this
module remain supported for callers and stored workflow code.
"""

from .artifact_lifecycle import (
    ARTIFACT_SCHEMA_VERSION,
    ARTIFACT_STATES,
    CALIBRATION_STATES,
    ArtifactDescriptor,
    BundleValidationReport,
    bundle_scientific_sha256,
    canonical_region,
    classify_origin,
    display_region,
    fit_configuration_sha256,
    load_publication_bundle,
    portable_path,
    save_candidate_bundle,
    utc_now,
    validate_fit_bundle,
)

__all__ = [
    "ARTIFACT_SCHEMA_VERSION",
    "ARTIFACT_STATES",
    "CALIBRATION_STATES",
    "ArtifactDescriptor",
    "BundleValidationReport",
    "bundle_scientific_sha256",
    "canonical_region",
    "classify_origin",
    "display_region",
    "fit_configuration_sha256",
    "load_publication_bundle",
    "portable_path",
    "save_candidate_bundle",
    "utc_now",
    "validate_fit_bundle",
]
