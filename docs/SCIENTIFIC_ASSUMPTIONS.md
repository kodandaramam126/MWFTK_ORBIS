# Assumptions, models and their sources

## Forces and frames

- Response studies use Earth's gravity with J2. Not modelled: drag, solar pressure, Sun and Moon gravity, higher gravity terms.
- All states are in J2000 axes. SGP4's TEME output is rotated by IAU-76 precession; nutation (up to 20 arcsec) is neglected. EME2000 and GCRF differ by 0.02 arcsec and are treated alike, because only differences between two objects matter.
- Time is UTC. TT - UTC = 69.184 s.

## Spacecraft and propulsion

Thrust follows the local radial / in-track / cross-track direction: a = F/m, dm/dt = -F/(Isp g0). Thrust ramp-up, power, heat and duty cycle are **not** modelled. The four spacecraft are made up and say so. With no spacecraft data the burn is an instant push, and the answer stays "indeterminate".

## Uncertainty

- Burn errors (1 sigma): 1 % size, 1 deg pointing, 2 s timing. These are demonstration values.
- The two objects' position errors are taken as independent, and the covariance at TCA as unchanged by the burn.
- Mass and force-model errors are not sampled.

## Limits

Two limits come from NASA CARA: act above 1e-4, and aim for 3e-6. All others are demonstration values chosen by VYOMA. The interface and every report list each limit with its source.

## Numerical accuracy

| What | Error |
|---|---|
| Batch integrator, 72 h, 350 to 1200 km | Under 0.3 m against an adaptive integrator |
| Finite burn of 900 s | Under 5 mm against a separate formulation |
| Short-list burns against the second calculation | 1.4 mm at most in the experiments |

These are numerical errors. Real errors are far larger: public orbits are about 1 km off at best.
