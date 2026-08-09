# Internal architecture

The package keeps numerical fitting, scientific review, artifact lifecycle, and
user interaction as separate concerns. Refactors must preserve fitted arrays,
parameter values, warnings, artifact schemas, public imports, and CLI behavior.
Moving code is not a reason to change a scientific convention.

## Compatibility façades

Stable import locations remain deliberately small:

- `xps_fitting.artifacts` exposes fit-artifact lifecycle APIs;
- `xps_fitting.calibration_workflow` exposes sample-calibration APIs;
- `xps_fitting.cli` exposes the parser compatibility hook and `main()`;
- `xps_fitting.plotting.annotations` exposes annotation labels, validation,
  statistics text, and peak annotation.

New implementation should be added to the focused modules behind these façades.
Do not move public names again merely to mirror the internal layout.

## Domain boundaries

### Artifact lifecycle

`artifact_lifecycle/identity.py` owns canonical names and hashes.
`models.py` owns immutable descriptors and validation reports. `persistence.py`
writes candidate bundles. `validation.py` audits stored fit bundles and determines
publication eligibility. `provenance.py` provides the shared, caller-ordered path
resolution used by fit, spectrum, calibration, and publication workflows.

Persistence and validation use the same identity helpers. Callers remain
responsible for their search order and for domain-specific error messages.

### Calibration lifecycle

`calibration_lifecycle/planning.py` is read-only. `sources.py` resolves and validates
the reviewed inputs. `validation.py` enforces the numerical invariant that a rigid
binding-energy shift changes energy coordinates and fitted centres in eV, but not
intensity-domain arrays, widths, areas, residuals, or uncertainties. `persistence.py`
stages, verifies, and promotes all calibrated artifacts transactionally.

Keep planning free of writes. Keep numerical invariants independent of filesystem
operations. A new persisted field belongs in the immutable record model and its
schema tests.

### CLI orchestration

`cli_parser.py` owns command syntax only. `cli.py` maps parsed commands to handlers
and converts uncaught exceptions to the existing exit behavior. Handlers are grouped
by workflow:

- `cli_project.py`: project creation, inspection, health checks, and cleanup;
- `cli_fit.py`: local/global fitting, diagnostics, and validation;
- `cli_review.py`: candidate review, raw-spectrum review, and calibration;
- `cli_plot.py`: stored-result and publication plotting;
- `cli_wizard.py`: composition of existing handlers for the guided workflow;
- `cli_support.py`: project discovery, project-relative paths, and output formatting.

Domain modules must not import CLI modules. The wizard should compose existing
handlers instead of reimplementing their scientific or persistence decisions.

### Annotation handling

`plotting/annotation_options.py` owns semantic display labels and configuration
validation. `annotation_layout.py` owns display-point and pixel-space collision
handling. `annotations.py` joins validated options, stored fitted centres in eV,
sampled component apices, and layout passes.

Layout code may move text artists but must never modify a `FitResult`, component
array, fitted centre, or scientific label mapping.

## Change checklist

Before moving code, add a regression test for the import, signature, schema, CLI
syntax, or numerical invariant at risk. After moving it:

1. keep the established public import available through its façade;
2. preserve dataclass fields, serialized keys, CLI options, exit codes, and error
   semantics;
3. run focused tests for the affected boundary;
4. run Ruff, mypy, and the full headless test suite before completing the change;
5. inspect the final diff for unrelated formatting or scientific changes.

When two workflows need the same provenance or validation rule, extend the shared
lifecycle helper rather than copying it into another orchestration module.
