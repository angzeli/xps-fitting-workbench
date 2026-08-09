# Contributing to xps-fitting-workbench

Contributions should keep the workbench reproducible, scientifically conservative,
and usable outside a repository checkout. Please keep changes focused and avoid
including private spectra, proprietary exports, reviewed artifacts, or generated
figures.

## Development setup

Clone the repository and install the package plus its development tools in an
isolated environment:

```bash
git clone https://github.com/angzeli/xps-fitting-workbench.git
cd xps-fitting-workbench
uv sync --extra dev
uv run xps-fit --help
```

The project supports Python 3.10–3.13. A conventional virtual environment can use
`python -m pip install -e '.[dev]'` instead of `uv`.

## Validation

Run the gates relevant to the change before opening a pull request. The complete
local validation set is:

```bash
MPLBACKEND=Agg MPLCONFIGDIR=/tmp/xps-mpl uv run pytest
MPLBACKEND=Agg MPLCONFIGDIR=/tmp/xps-mpl \
  uv run pytest -m real_benchmark tests/benchmarks/xps_real
uv run ruff check .
uv run ruff format --check .
uv run mypy
MPLBACKEND=Agg MPLCONFIGDIR=/tmp/xps-mpl \
  uv run python scripts/run_all_examples.py --output-dir /tmp/xps-examples
uv run python -m build
uv run twine check dist/*
```

Start the distribution checks with an empty `dist/` directory so stale archives
cannot mask or confuse the result.

## Scientific changes

Changes to peak models, backgrounds, constraints, fitting, calibration,
diagnostics, artifact schemas, or publication gates require scientifically
meaningful regression tests. Tests should cover known parameters or invariants,
units and bounds where applicable, failure behaviour, persistence, and numerical
reproducibility.

Numerical improvement or statistical superiority does not by itself establish
chemical correctness. New diagnostics may identify statistical, numerical, or
modelling concerns, but must not approve or reject a chemical assignment.

## Reproducibility and provenance

- Keep deterministic behaviour where feasible.
- Seed stochastic or multistart tests and preserve reproducible ordering.
- Use tolerance ranges justified by numerical or scientific behaviour instead of
  fragile exact floating-point equality.
- Preserve immutable artifact lineage, source and configuration hashes, review
  records, and calibration provenance.
- Document any intentional schema or compatibility change and add round-trip tests.
- Keep new measured benchmarks small, anonymized, non-proprietary, and accompanied
  by clear provenance.

## Pull requests

Keep each pull request narrow and describe what changed, how it was validated, and
whether scientific interpretation or stored artifacts are affected. Include tests
and documentation with behaviour changes. Avoid unrelated refactoring, formatting,
dependency churn, or generated outputs.
