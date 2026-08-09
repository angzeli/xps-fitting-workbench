# Automated diagnostic reports

The diagnostic system turns evidence already stored in a `FitResult` into an
analyst-facing report. It identifies statistical, numerical, and modelling concerns.
It does not infer composition, name a missing species, approve an assignment, or make
a review or publication decision.

> **A statistically optimal fit is not necessarily chemically valid.**

No warning is a chemical conclusion, and no warning-free report is proof that a model
is chemically correct. The analyst must interpret the report alongside acquisition
conditions, reference spectra, physical constraints, and other chemical evidence.

## Generate a report

Run the command on an intact candidate or reviewed fit bundle:

```bash
xps-fit diagnose PATH/TO/result.bundle \
  --output-dir reports/diagnostics \
  --output-name c1s-diagnostics
```

Without `--output-dir`, the project writes under its configured `reports/diagnostics/`
directory. This writes `c1s-diagnostics.json`, the machine-readable artifact, and
`c1s-diagnostics.md`, the matching human-readable report. Existing files are not
replaced unless `--overwrite` is given. `--dry-run` reports the planned paths without
writing them. Bundle integrity and provenance errors prevent report generation;
diagnostic warnings do not change the command's successful exit status.

Python callers can use `build_diagnostic_report()`, `save_diagnostic_report()`, and
`load_diagnostic_report()` from `xps_fitting.diagnostics`.

## What is evaluated

### Residuals

The report records RMSE, MAE, maximum absolute residual, mean and standard deviation,
lag 0-10 autocorrelation, Durbin-Watson, sign runs, local window means, edge-versus-
centre residual levels, skewness, excess kurtosis, and the Jarque-Bera indicator.
Normality indicators are descriptive because fitted XPS residuals need not satisfy a
complete independent, identically distributed error model.

Structured-residual warnings use these named thresholds:

- absolute lag-1 autocorrelation at least 0.35;
- Durbin-Watson below 1.2 or above 2.8;
- absolute sign-runs z score at least 2.0;
- absolute mean residual at least 0.25 times RMSE;
- an 11-point-or-smaller local mean at least 1.25 times RMSE;
- edge-to-centre mean mismatch at least 0.5 times RMSE.

Localized positive intensity is described as unmodelled intensity, without assigning
it to a chemical species. Sequential structure can indicate inadequate peak coverage,
line shape, crop, or background. Edge-versus-centre structure can indicate crop or
background mismatch. These are possible modelling explanations, not automatic causes.
The normality indicator is raised at Jarque-Bera p below 0.01, absolute skewness above
1, or absolute excess kurtosis above 3.

### Parameters and correlations

Free parameters within a scale-aware relative tolerance of `1e-5` of a finite
configured bound are reported as boundary-limited. The report stores uncertainty
divided by fitted-parameter magnitude and warns at a ratio of 0.5 or greater. Missing
or non-finite uncertainty is recorded as unavailable, rather than treated as zero.

Absolute off-diagonal correlation of 0.95 or greater is considered extreme. If a new
fit stores multiple multistart parameter solutions, a parameter is flagged when its
span covers at least 10% of its finite allowed range. Legacy bundles without solution
history remain diagnosable and explicitly report that this check was unavailable.

### Model complexity

The report flags a model with more than eight configured peaks or fewer than ten data
points per free parameter. A component contributing less than 1% of total fitted area
is marked as potentially redundant. Stored non-negative component curves with cosine
overlap of 0.97 or greater are marked as highly overlapping. Missing, open-ended, or
non-finite free-parameter bounds, and centre bounds outside the fitted energy window,
are reported as weak constraints.

These thresholds are conservative screening rules. They are not universal XPS laws
and do not replace sensitivity analysis or expert review.

## Artifact and provenance contract

`DiagnosticReport` is a frozen dataclass. Its nested mappings and sequences are also
made immutable. The JSON artifact contains:

- format and schema version;
- stable artifact identifier;
- UTC generation timestamp and software version;
- SHA-256 of the complete source `FitResult` representation;
- SHA-256 of the fitted configuration;
- source bundle path and scientific-content SHA-256 when a bundle is supplied;
- summary status, warning and information counts, findings, and numerical metrics;
- an explicit `chemical_correctness_assessed: false` marker.

The artifact identifier depends on the source fit hash, configuration hash, and
software version. Rebuilding with the same source, software, and explicitly supplied
timestamp produces byte-identical JSON and Markdown. Ordinary generation records the
actual current timestamp, so two reports made at different times retain distinct
generation evidence while referring to the same stable artifact identifier.

## Publication integration

Diagnostics are optional and never form an automatic publication gate:

```bash
xps-fit plot-region \
  --sample PDI-H-COOH \
  --region C1s \
  --recipe configs/plots/c1s_publication.json \
  --include-diagnostics
```

`plot-sample` accepts the same `--include-diagnostics` flag. Each fitted region gains
`<figure-stem>-diagnostics.json` and `<figure-stem>-diagnostics.md`; its provenance
sidecar records the diagnostic identifier and summary. Raw Survey spectra are recorded
as skipped because they have no fitted model. Figures are still generated when the
report contains warnings, and sample-panel provenance records
`publication_blocked: false`.

## Developer guide

The package is split by concern:

- `residuals.py`: residual metrics and structure indicators;
- `parameters.py`: bounds, uncertainty ratios, and multistart stability;
- `correlations.py`: unique extreme-correlation pairs;
- `complexity.py`: model size, overlap, redundancy, and constraint coverage;
- `warnings.py`: immutable findings and recursive JSON-safe freezing;
- `report.py`: provenance, aggregation, JSON/Markdown rendering, and persistence.

Keep threshold values as named module constants and finding codes stable so downstream
tools can compare reports. New evidence must be finite and JSON-safe. Messages should
state the observed numerical or modelling concern, include supporting values, and avoid
chemical assignments. A new check needs a focused threshold-crossing test and a clean
counterexample. Changes to aggregation or persistence also need immutability and
round-trip coverage.
