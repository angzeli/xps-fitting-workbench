# Real-spectrum regression benchmarking

The test strategy uses synthetic spectra and reduced measured spectra for different
purposes. Neither replaces the other.

## What each test class establishes

**Synthetic tests establish mathematical correctness.** Their peak shapes, centres,
areas, widths, backgrounds, and noise are known because the test creates them. They
can therefore verify recovery accuracy, constraints, deterministic multistart
behaviour, and exact curve identities against a controlled model.

**Real-spectrum benchmarks establish workflow robustness.** Measured spectra include
baseline shape, count-scale variation, correlated residuals, overlapping signals, and
other features that a generating model does not perfectly describe. The benchmark
checks that the complete software path remains operational:

```text
measured CSV
  -> validated configuration
  -> deterministic fit
  -> candidate fit bundle
  -> diagnostics and provenance validation
  -> fixture review record
  -> persisted calibration
  -> publication PNG/PDF, diagnostics, and provenance
```

A passing real-spectrum benchmark does not establish model adequacy or chemical
correctness. Its automated accepted review record is explicitly a software fixture:
it exercises the same immutable review, calibration, publication-validation, and
plotting code used by an analyst, but it does not replace human scientific review.
The generated PNG/PDF files therefore test rendering from validated stored arrays;
they are not publishable scientific results.

## Included dataset

The first dataset is under
`tests/benchmarks/xps_real/sample_001/`:

- `spectrum.csv`: 116 measured C 1s points, with binding energy in eV and intensity
  on the unnormalized source-defined scale;
- `configuration.json`: one bounded four-component regression hypothesis;
- `expected_metrics.json`: versioned acceptable numerical ranges and artifact schema;
- `PROVENANCE.md`: source hash, reduction procedure, exclusions, and scientific scope.

The fixture is deliberately small and anonymized. It excludes sample, operator,
acquisition, timestamp, laboratory, and instrument-native identifiers. No network,
instrument parser, proprietary file format, or external data service is needed during
the benchmark. The CSV is a reduced test fixture rather than a replacement for the
immutable raw acquisition.

The configuration labels describe representative C 1s component hypotheses only.
They are not a reviewed assignment.

## Numerical regression policy

`expected_metrics.json` stores inclusive minimum and maximum values for all
floating-point checks. The benchmark validates:

- the configured and fitted peak count;
- optimizer backend and convergence status;
- RMSE on the source intensity scale;
- fitted area on the line-shape area scale;
- centre and FWHM in eV for every component;
- fit-bundle format and artifact schema versions;
- source point count and source-file SHA-256 provenance;
- candidate diagnostics that make no chemical decision;
- immutable review and calibration lineage;
- publication rendering without refitting, with PNG/PDF, diagnostics, and provenance outputs.

Exact equality is reserved for discrete contracts such as point count, peak count,
backend name, convergence Boolean, and schema version. Fitted floating-point values
must never be pinned to a single platform result. Ranges should be wide enough for
supported dependency and platform variation but narrow enough to detect a changed
fit, missing component, failed constraint, or altered data path.

When a range fails, first determine whether the dataset, configuration, optimizer,
or dependency behaviour changed. Do not widen a range solely to make CI pass. Record
an intentional scientific or numerical change in the changelog and update the range
only after inspecting the fitted parameters, residual, artifact validation, and plot.

## Determinism and runtime

The benchmark uses the checked-in CSV and configuration, a fixed random seed, one
start, the declared SciPy backend, and fixed artifact timestamps. It performs no
network access and writes artifacts and figures only to pytest's temporary directory.
CI runs the two tests once on Python 3.11 in a dedicated job; they must remain well
below a few minutes.

The ordinary Python 3.10–3.13 matrix runs tests marked `not real_benchmark`. The
dedicated job runs:

```bash
MPLBACKEND=Agg MPLCONFIGDIR=/tmp/xps-mpl \
  pytest -m real_benchmark tests/benchmarks/xps_real
```

Run the same command locally from the repository root. A writable `MPLCONFIGDIR`
avoids host-specific Matplotlib cache failures and repeated font-cache creation.

## Adding or replacing a dataset

A new measured fixture must be small, non-proprietary, anonymized, and scientifically
representative of the workflow being exercised. Add a neutral sample directory and
the same four-file contract. The provenance record must state:

- the immutable source hash or public source reference;
- original and retained point counts;
- selected energy range and column meanings;
- downsampling, rounding, cropping, normalization, or other transformations;
- metadata removed for anonymization;
- the distinction between model hypotheses and reviewed chemical assignments.

Preserve measured values whenever possible. Do not smooth a difficult residual into
an idealized one; synthetic tests already cover ideal signals. Keep generated bundles
and figures out of Git, validate the benchmark independently, then run the complete
suite before committing changed data or ranges.
