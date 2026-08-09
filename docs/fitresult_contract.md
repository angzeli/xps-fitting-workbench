# FitResult contract

`xps_fitting.result.FitResult` is the Phase 2 numerical interface. Its curve arrays
share one ascending energy grid. `components` contains background-free labelled peak
arrays; `total_fit` equals background plus their sum and `residual` equals raw minus
total. Parameters use `<label>.<area|centre|fwhm|fraction|asymmetry>` keys; the
`asymmetry` key is present only for asymmetric fitted models. The remaining fields
carry uncertainty/correlation estimates, statistics, warnings, the exact configuration,
source metadata, convergence evidence, and software versions. `to_dict()` converts
arrays and NumPy scalars to JSON-compatible values. See `fitresult.schema.json`.

For new fits, `configuration.background` is a mapping with `type`, `parameters`,
and `implementation_version`. Configuration loading still accepts the legacy
`"linear"` and `"shirley"` strings, but serialization always records the resolved,
versioned model so the numerical background convention is provenance-traceable.

New fits record both `convergence.multistart_rss` and
`convergence.multistart_parameters`. The latter is one fitted-parameter mapping per
multistart solution and lets diagnostics distinguish a stable objective value from
unstable parameter estimates. Legacy bundles without this optional history remain
loadable; their report marks multistart parameter history as unavailable.

Phase 2 should consume this interface and must not recompute the scientific model.

## GlobalFitResult relationship

`xps_fitting.global_result.GlobalFitResult` is a separate versioned contract for one
simultaneous optimization. It does not extend or replace `FitResult`. It stores:

- canonical hashes for every input `Spectrum`;
- exact shared and spectrum-local fitted parameter mappings;
- the joint covariance matrix and its explicit row/column parameter order;
- residual-evaluation history, global statistics, warnings, and convergence details;
- the resolved global configuration and numerical software versions;
- one complete nested `FitResult` projection per input spectrum.

The JSON representation uses `shared:<peak>.<parameter>` and
`local:<spectrum_id>:<peak>.<parameter>` names for covariance ordering. It is loaded
and saved with `load_global_fit_result()` and `save_global_fit_result()`.

## DiagnosticReport relationship

`xps_fitting.diagnostics.DiagnosticReport` is a separate, immutable analysis artifact.
It hashes the complete `FitResult` and its configuration, then stores residual,
parameter, correlation, and model-complexity metrics with threshold-based findings.
It does not modify or become part of the source `FitResult`, and it never records a
chemical-validity decision. See [diagnostics.md](diagnostics.md).

## Binding-energy calibration

`calibrate_sample_binding_energy()` derives one offset from a stored fitted reference
centre and returns calibrated copies of all supplied `FitResult` and raw `Spectrum`
objects for that sample. In each result it shifts the energy array, all fitted
parameters ending in `.centre`, and the absolute centres/bounds retained in the fit
configuration. It deliberately leaves all y arrays, widths, areas, uncertainties,
statistics, correlations, relative centre offsets, and residual identities unchanged.

The same offset is applied to unfitted core levels and recorded deterministically in
every object's `binding_energy_calibration` metadata. The API rejects mixed sample
identities, a missing or non-finite reference, and an existing calibration record to
prevent accidental double shifts. Export and reload preserve the calibrated grid,
centres, and provenance.
