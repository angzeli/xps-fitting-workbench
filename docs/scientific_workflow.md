# Scientific workflow

The durable workflow is:

```text
Raw Spectrum
  -> persisted Candidate FitResult
  -> optional DiagnosticReport (JSON + Markdown)
  -> explicitly Reviewed FitResult
  -> calibrated reviewed copy
  -> publication PNG/PDF + optional diagnostics
```

The workflow runs inside a standalone project identified by `project.yaml`.
Project discovery starts in the current directory and walks upward, so the package
installation and the analysis directory are independent. Configured raw-data,
configuration, artifact, report, and plot directories are resolved from that
project boundary; no Git checkout or editable installation is required.

A raw spectrum contains measured energy and intensity. A `FitResult` additionally
contains the exact background, component curves, total fit, residual, fitted
parameters, uncertainties, configuration, convergence evidence, and provenance.
It is not reviewed merely because optimisation converged.

A simultaneous campaign produces a separate `GlobalFitResult`. It preserves one
nested `FitResult` per input spectrum while recording the exact cross-spectrum shared
values, spectrum-local values, input hashes, joint covariance, and optimizer history.
The global result is numerical evidence for a declared relationship; it is not an
automatic review or publication artifact.

Review is a human scientific decision. Information criteria and residual metrics
help compare models, but they do not prove an assignment. **A statistically optimal
fit is not necessarily chemically valid.** A diagnostic report therefore describes
only statistical, numerical, and modelling concerns; it never changes candidate,
review, calibration, or publication state. Approval creates a new, immutable,
versioned artifact plus a review record. Calibration then creates new copies; it
never overwrites the reviewed uncalibrated artifacts.

Advanced backgrounds and asymmetric peaks are candidate modelling choices, not
chemical conclusions. Record an explicit `asymmetry_justification`, compare the
residual structure with a simpler candidate, inspect parameter stability and
correlations, and retain every warning for review. **Advanced models improve
flexibility but do not prove chemical correctness.**

Shared global parameters are likewise scientific hypotheses. A lower variance or
more stable shared estimate does not demonstrate that all samples contain identical
chemical states. Analysts must justify each equality constraint and compare the
global model with independent fits before acceptance.

Final plotting accepts only experimental, reviewed, calibrated artifacts with
valid hashes and complete stored curves. Diagnostic plotting may use candidates,
but must label them as unreviewed. Synthetic fixtures are diagnostic/test data and
are never publication eligible. Publication generation can write diagnostic JSON
and Markdown beside each fitted-region figure. Warnings are recorded in provenance
but never block publication automatically; a raw Survey has no fitted-model report.

Saving only PNG or PDF is insufficient. A figure does not preserve full-precision
centres, uncertainties, background values, component arrays, residuals,
configuration, or source hashes. Deleting a figure is safe; losing a reviewed
bundle is loss of scientific evidence.
