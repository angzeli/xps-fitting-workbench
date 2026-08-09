# Simultaneous global fitting

Global fitting solves related spectra in one constrained numerical problem. It is
appropriate when an analyst has an explicit reason to treat selected peak parameters
as identical across spectra while allowing signal scale and background to vary.
Sharing a parameter is a model assumption, not a discovered chemical fact.

## Joint model

For spectra $s=1,\ldots,S$, the optimizer minimizes one concatenated residual:

$$
r(\theta) = [r_1(\theta_{shared},\theta_1),\ldots,
r_S(\theta_{shared},\theta_S)].
$$

Each shared value appears once in the optimization vector. Local values are namespaced
by spectrum ID. Every spectrum keeps its own energy grid, peak areas, background
configuration, and stored fitted curves. Existing width groups, centre offsets, and
area-ratio constraints are resolved independently inside each local model.

Linear and Tougaard backgrounds are evaluated from their own spectrum. Iterative
background models are evaluated from that spectrum's current component-subtracted
signal during each joint residual calculation. All local configurations must use the
same robust-loss setting because one SciPy least-squares problem owns the residual.

## Configuration

Paths are resolved relative to `global_model.json`:

```json
{
  "name": "pdi-c1s-global",
  "spectra": [
    {
      "id": "PDI-Me",
      "spectrum": "spectra/pdi_me_c1s.csv",
      "configuration": "fits/pdi_me_c1s.json"
    },
    {
      "id": "PDI-H",
      "spectrum": "spectra/pdi_h_c1s.csv",
      "configuration": "fits/pdi_h_c1s.json"
    },
    {
      "id": "PDI-OMe",
      "spectrum": "spectra/pdi_ome_c1s.csv",
      "configuration": "fits/pdi_ome_c1s.json"
    }
  ],
  "shared_parameters": ["*.centre", "*.fwhm"],
  "local_parameters": ["*.area", "background"],
  "metadata": {
    "hypothesis": "The selected peak positions and widths are common across this series."
  }
}
```

Spectrum files may be CSV, XLSX, or VGD. Each spectrum has its own ordinary
`FitConfig`, which defines peaks, bounds, links, background type, and background
parameters. CSV and XLSX entries may add `energy_column` and `intensity_column`; VGD
entries may add `spectrum_index` and `intensity_column`.

Parameter selectors use the normal `<peak>.<parameter>` names and shell-style `*`
wildcards. Shared selectors must match independently fitted parameters present in
every local model. Local selectors must cover every remaining free parameter exactly;
a parameter cannot be both shared and local. `background` is a reserved declaration
that documents the always spectrum-specific background.

## CLI

Validate paths, local configurations, and parameter coverage without optimizing:

```bash
xps-fit global-fit global_model.json --output reports/pdi.global-fit.json --dry-run
```

Run and persist the complete result:

```bash
xps-fit global-fit global_model.json --output reports/pdi.global-fit.json
```

Without `--output`, the result is written under the project's configured `reports/`
directory. Existing output is never replaced unless `--overwrite` is supplied. The saved JSON
contains all nested curves and can be reloaded with `load_global_fit_result()`.

## Result and covariance

`GlobalFitResult` is separate from `FitResult`. It stores input spectrum hashes,
shared parameters, local parameter mappings, joint covariance, explicit covariance
parameter order, residual-evaluation history, convergence evidence, configuration,
software versions, and one local `FitResult` for every spectrum.

The covariance is a local linearized estimate from the joint Jacobian. A pseudoinverse
is used when necessary, with a rank-deficiency warning. It does not include model-form
uncertainty and does not validate the shared-chemistry assumption. Optimization
history records objective values for residual evaluations, including evaluations used
for numerical derivatives; it is not a list of accepted optimizer iterations.

## Comparison and scientific safeguards

Retain independent fits as a comparison. A global fit can improve precision when the
shared assumptions are appropriate, but it can also hide real sample-to-sample shifts.
Review at least:

1. the independent versus shared centres and widths;
2. residual structure for every spectrum, not only the combined RMSE;
3. covariance rank, uncertainty, and parameter correlations;
4. local areas and background behavior;
5. the chemical evidence supporting every exact equality.

A statistically more precise global solution is not necessarily chemically valid.
