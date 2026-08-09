# Standalone projects

An XPS analysis project is independent of the package source checkout. It does not
need a Git repository, `pyproject.toml`, an editable installation, or paths back to
the source tree. It needs an installed `xps-fit` command and a valid `project.yaml`.

## Create a project

From the directory that should contain the new project, run:

```bash
xps-fit init my-xps-study
cd my-xps-study
xps-fit doctor
```

Initialization refuses to replace an existing directory. It creates:

```text
my-xps-study/
  project.yaml
  data/raw/
  configs/
  artifacts/
  reports/
  plots/
```

No Git files, package source files, or environment-specific absolute paths are
added. The generated configuration is deliberately small:

```yaml
format: xps-fitting-workbench-project
schema_version: 1
name: "my-xps-study"
data_raw: data/raw
configs: configs
artifacts: artifacts
reports: reports
plots: plots
```

The five directory values must be distinct relative paths contained within the
project. They may be changed to another internal layout; absolute paths and `..`
escapes are rejected.

## How commands find the project

Every project-bound command searches the current directory and then its parents for
the nearest `project.yaml`. This works from the project root or a nested directory:

```bash
cd my-xps-study/data/raw
xps-fit doctor
xps-fit inspect-sample --sample SAMPLE
```

Use `--project` before the subcommand when the current directory is outside the
project or when several projects are available:

```bash
xps-fit --project /path/to/my-xps-study validate-sample --sample SAMPLE
```

Relative command-line paths are resolved from the discovered project root. For
example, `--recipe configs/plots/c1s_publication.json` has the same meaning from
every nested directory.

## Directory roles

- `data/raw/` holds immutable acquisitions, normally one subdirectory per sample.
- `configs/` holds fit models, global models, and plotting recipes.
- `artifacts/` holds candidate, reviewed, and calibrated scientific bundles.
- `reports/` receives diagnostic reports and global-fit results by default.
- `plots/` receives generic, diagnostic, and final publication renderings.

Only `plots/diagnostic/` is in the generated-cleanup allowlist. Raw data and
reviewed artifacts are never cleanup targets.

## Health checks

`xps-fit doctor` reports a machine-readable JSON summary and returns a non-zero
status when the project is unhealthy. It checks:

- `project.yaml` format, schema, name, and safe directory paths;
- the supported Python version and installed package distribution;
- required numerical, plotting, table, and VGD-reading dependencies;
- missing configured folders; and
- read/write permissions for the project and configured folders.

Doctor does not require the package import path to match the project and does not
require an editable install. Missing folders are reported explicitly; recreate only
the named project directories after confirming that no data was moved accidentally.

## Minimal workflow

Copy original acquisitions into `data/raw/SAMPLE/`, place candidate models under
`configs/fits/`, and then use the same scientific lifecycle as a checkout-based
analysis:

```bash
xps-fit inspect-sample --sample SAMPLE
xps-fit fit-region --sample SAMPLE --region C1s
xps-fit review-region --sample SAMPLE --region C1s
xps-fit validate-sample --sample SAMPLE
```

After all required regions are reviewed, calibrate the sample and generate final
plots with the configured recipes. Project discovery changes only path handling;
it does not weaken provenance, review, calibration, or publication gates. A
statistically optimal fit is not necessarily chemically valid.

Back up `project.yaml`, `data/raw/`, `configs/`, and `artifacts/reviewed/` together.
Keep any `reports/` that form part of the analysis record. Plots can be regenerated
from intact artifacts and recipes.
