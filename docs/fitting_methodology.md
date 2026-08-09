# Fitting methodology

The measured signal is modelled as a background plus user-proposed, area-normalised
components. Optimisation is staged through areas, centres, widths, and optionally
mixing fractions. Bounds and exact relationships encode physical and chemical prior
knowledge. Seeded multistart runs probe sensitivity to initial values. Candidate
models are compared with information criteria, residual structure, warnings, and
parameter stability; none of these establishes an assignment without chemical review.

Related spectra can instead be fitted simultaneously with one concatenated residual
vector. Shared parameters occupy one position in the joint vector; each spectrum's
declared local parameters occupy separate positions. Peak links and groups are
resolved within each local model before its residual is added. The optimizer derives
a covariance estimate from the joint Jacobian and records every residual evaluation.
This is distinct from `fit_shared_shapes`, which remains a two-pass consensus helper.

Backgrounds are selected through a versioned registry. Linear, iterative Shirley,
and a two-parameter universal Tougaard model are implemented. New fit artifacts
record the resolved background type, parameters, and implementation version.

The fitting line shapes are Gaussian, Lorentzian, pseudo-Voigt, split asymmetric
Gaussian, and Doniach-Sunjic. The asymmetric Gaussian uses separate half-widths
around one centre while retaining an area parameter. The ideal Doniach-Sunjic tail
is normalised on the finite fitted energy grid, so its `area` is explicitly a
fit-window area and its configured `fwhm` is the Lorentzian reference width recovered
at zero asymmetry. A true Voigt remains available as a primitive.

Asymmetry is released in a final optimisation stage and is bounded by the peak
configuration. The fit records warnings when an asymmetric model has no analyst
justification or when there are fewer than ten points per free parameter. These are
review prompts, not rejection criteria. **Advanced models improve flexibility but
do not prove chemical correctness.**

Noise weights are not inferred, so reduced chi-square is only a
residual-per-degree-of-freedom quantity unless intensities have been supplied with
appropriate weighting. Kherve LA/GL compatibility, blind peak discovery, and final
publication styling are not part of the numerical fitting layer.
