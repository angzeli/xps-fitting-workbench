# Advanced backgrounds and peak models

Advanced models are explicit analyst-selected hypotheses. They can reduce systematic
residuals, but the additional flexibility can also absorb noise, an unsuitable crop,
or an incorrect component set. **Advanced models improve flexibility but do not prove
chemical correctness.**

## Versioned background registry

`FitConfig` accepts a legacy background name or a structured background mapping.
New `FitResult` artifacts always store the resolved model type, parameter values,
and implementation version:

```json
{
  "background": {
    "type": "tougaard",
    "parameters": {
      "b": 2866.0,
      "c": 1643.0,
      "offset": 12.0
    }
  }
}
```

The built-in registry contains:

- `linear`, with no configurable parameters;
- `shirley`, with optional positive `max_iter` and `tolerance` parameters;
- `tougaard`, with `b` and `c` in eV squared and an optional intensity `offset`.

The Tougaard implementation uses the two-parameter universal loss kernel

$$
K(T) = \frac{bT}{(c + T^2)^2}.
$$

Because fitting arrays use ascending binding energy, the discrete integral
accumulates losses toward higher binding energy. The implementation requires
$b \ge 0$, $c > 0$, and $b \le 2c$; its defaults are $b=2866\ \mathrm{eV}^2$
and $c=1643\ \mathrm{eV}^2$. The convention follows the
[QUASES-Tougaard manual](https://www.quases.com/data/documents/QUASES-Tougaard%3D20Ver5%3D20Manual.pdf).

Third-party code can register another `BackgroundModel` with a unique type and
implementation version through `register_background_model`. Reusing a registered
name or loading a configuration that requests a different implementation version
fails explicitly.

## Asymmetric Gaussian

Select `"line_shape": "asymmetric_gaussian"`. The dimensionless `asymmetry`
parameter splits the Gaussian reference standard deviation into
$\sigma_- = \sigma(1-a)$ and $\sigma_+ = \sigma(1+a)$. Positive values broaden the
higher-binding-energy half; zero reproduces the symmetric Gaussian exactly.
Bounds must remain strictly inside $(-1, 1)$.

```json
{
  "line_shape": "asymmetric_gaussian",
  "asymmetry": 0.15,
  "asymmetry_bounds": [0.0, 0.5],
  "asymmetry_justification": "A reproducible high-binding-energy tail remains with symmetric candidates."
}
```

## Doniach-Sunjic

Select `"line_shape": "doniach_sunjic"`. Positive asymmetry produces a tail toward
higher binding energy. The asymmetry and its bounds must lie in $[0, 1)$. The model
uses the Doniach-Sunjic phase convention documented by
[lmfit](https://lmfit.github.io/lmfit-py/builtin_models.html#lmfit.models.DoniachModel),
with the coordinate direction reversed for ascending binding energy. The physical
origin of the line shape is described in the
[original Doniach and Sunjic paper](https://doi.org/10.1088/0022-3719/3/2/010).

The ideal profile has a long tail, so the workbench normalises it over the supplied
fit grid. Consequently, `area` is the component integral within that exact window;
`centre` is the threshold location, and `fwhm` is a Lorentzian reference width that
is exact when asymmetry is zero.

## Safeguards and comparison

The optimizer and `DiagnosticReport` warn when an asymmetric model lacks a non-empty
`asymmetry_justification`. They also warn when an advanced model has fewer than ten
data points per free parameter. Neither warning blocks persistence, review, or
publication.

For every advanced candidate:

1. retain a simpler symmetric/background candidate;
2. compare RMSE and sequential residual structure, not convergence alone;
3. inspect bounds, uncertainty, correlation, and multistart stability;
4. record the physical or measurement-based reason for asymmetry;
5. make chemical acceptance separately from numerical model selection.
