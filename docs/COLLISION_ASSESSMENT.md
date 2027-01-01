# Collision assessment and message reading

## Reading a Conjunction Data Message

`backend/app/conjunction/cdm.py` reads CCSDS 508.0-B-1 messages, KVN and XML. The original text is kept with its SHA-256. Each value names its source field, unknown fields are kept, and nothing missing is filled in. A message is refused for a wrong unit, a repeated or missing required field, mixed frames or unreadable times. The standard has no field for object size, so the operator must enter one and say where it comes from.

GCRF states are turned into J2000 axes before use. VYOMA cannot tell who wrote a message, so the interface says "source not verified".

Not supported: the rotating ITRF frame, and the optional drag, solar-pressure and thrust rows (kept, not used).

## Covariance

Checked for size, symmetry, sign, positive semidefiniteness (with an allowance for 4-digit rounding) and conditioning. If only the full 6x6 matrix is invalid, its position part is used with a warning. Passing says the matrix is *usable*, not *realistic*: realism needs past prediction errors, which VYOMA does not have. The region in `app/live/uncertainty.py` is an estimate, never a covariance.

## Probability

| Case | Method |
|---|---|
| The objects are close for under 0.05 rad of orbit (about 47 s) | 2-D short encounter (Foster-Estes integral) |
| Slower | Monte Carlo from TCA with both 6x6 covariances; UNRESOLVED below 10 hits |
| Covariance, size or frame missing | UNAVAILABLE, with the reason |

A provider's probability is shown separately and never mixed with VYOMA's.

## Checks against outside references

| Reference | Result |
|---|---|
| NASA CARA test case (Omitron, 20 m), published 2.70601573e-5 | 2.70602353e-5, a 3e-6 relative difference; NASA's test allows 1e-3 |
| Adaptive 2-D integration of the same case | Equal to 13 digits |
| Exact non-central chi-square formula, 5 cases | Within 1e-5 |
| VYOMA's older method, 25 random geometries | Within 2e-3 |
| 200,000 Monte Carlo samples | Within 3.5 standard errors |
| The standard's sample message | The states give its 715 m miss distance to 1 m |

Two oddities in the standard's own sample: object 1's covariance is not valid (a correlation of -1.4), and the printed relative position is turned by 1.9 deg against the standard's own axis definition. VYOMA follows the definition.

These two methods are not equal to the full set that NASA CARA uses; a three-dimensional method is a next step.

NASA's Alfano cases were not run: their input files were not fetched.
