# `sample_001` benchmark provenance

`spectrum.csv` is an anonymized, reduced C 1s spectrum derived from a measured
experimental acquisition already tracked by this project. The immutable native source
had 231 points and SHA-256
`080a8d87490cbf883c4c9becabc3982eeff35b1d7533a49e9a0bc30cf8a2f9f5`.

The fixture was prepared as follows:

1. read the source-defined corrected intensity and binding energy in eV;
2. order the energy axis from low to high;
3. retain every second point, including both endpoints, to give 116 points;
4. round both numeric columns to six decimal places.

No crop, interpolation, smoothing, baseline correction, intensity normalization, or
synthetic noise was applied. The CSV contains only binding energy and the measured
source-scale intensity. Sample, operator, acquisition, timestamp, instrument-native,
and laboratory identifiers are excluded. The neutral identifier `sample_001` must not
be mapped back to a chemical sample by benchmark consumers.

The four configured C 1s component labels are representative fitting hypotheses used
to exercise the software. They are not a reviewed chemical assignment, and benchmark
success makes no claim about chemical validity or model adequacy.
