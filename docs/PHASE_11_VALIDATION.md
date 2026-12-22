# Phase 11: validation results

## Ephemerides against JPL Horizons

Reference: geometric ICRF vectors from the Horizons API (DE441, and JPL satellite solutions for the outer planets) at five epochs from 2023 to 2030, stored in `tests/physics/data/horizons_de441.json`.

| Body | Largest direction error | Largest distance error |
|---|---|---|
| Sun | 0.004° | 0.004 % |
| Moon | 0.20° | 687 km |
| Mercury, Venus | 0.004° | 0.005 % |
| Mars | 0.011° | 0.004 % |
| Jupiter | 0.072° | 0.040 % |
| Saturn | 0.074° | 0.127 % |
| Uranus, Neptune | 0.023° | 0.035 % |

## Eclipses

- Durations for circular orbits at 400 km (0° and 45° beta), GPS altitude and GEO agree with the analytic shadow arc within 0.3 %.
- The partial-disc formula agrees with a Monte Carlo area estimate within 0.004.
- The umbra is 1.384 million km long at 1 au, the standard value.
- Live check on 2026-12-22: ISS umbra passes of 35.6 minutes, as expected for its orbit. Eclipse times were **not** compared with an independent published schedule.

## Display motion against SGP4

Whole live catalogue (1,533 objects). The display uses the third-order formula in `simulation/display.ts`.

| Time since sample | Straight line, worst | Current method, median | 99 % | Worst |
|---|---|---|---|---|
| 1 s (normal) | 4.6 m | 0.04 m | 0.3 m | 1.4 m |
| 5 s | 115 m | 0.24 m | 1.6 m | 6.8 m |
| 30 s (limit) | 4,120 m | 4.3 m | 11 m | 41 m |

The remaining error is mostly Earth's oblateness, which the display formula leaves out. It is far below the kilometre-level accuracy of the elements.

## Not validated

The appearance of the Earth, atmosphere and planets was checked by eye only.
