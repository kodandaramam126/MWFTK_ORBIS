# Where a debris object could be: the uncertainty region

Every fragment follows its own orbit, as a satellite does. It does not drift at random or head for a satellite. What it lacks is any control: only gravity, thin air and sunlight change its path. Its position is therefore predictable, but less so as time passes, and mostly **along** the path (early or late), not sideways.

Selecting an object shows an amber region around its predicted position, now or 1, 3 or 5 days ahead (`backend/app/live/uncertainty.py`, `GET /api/live/uncertainty/{norad}?hours=`).

## How it is estimated

Public orbits carry no uncertainty, so it was measured. The orbits published around 20 December 2026 were propagated to the time of the newer orbits published by 22 December, and compared (1,425 objects; `scripts/calibrate-uncertainty.py`).

With t = age of the orbit data in days and D = the distance the published drag term moves the object (km), the 95 % half-widths in low orbit are:

| Direction | Half-width (km) | Contained, on objects not used for fitting |
|---|---|---|
| Along the path | √(0.453² + (0.523 t)² + (0.446 D)²) | 95.3 % of 405 |
| Height | √(0.020² + (0.118 t)²) | 95.1 % |
| Sideways | √(0.037² + (0.161 t)²) | 96.3 % |

Three days ahead, the median debris fragment is uncertain by ± 3.5 km along its path and ± 0.6 km sideways. The low ones reach hundreds of kilometres.

GPS and geostationary objects use separate, much wider figures (along 12.7 and 10.7 per day, height 0.5 and 0.9, sideways 0.1 and 7.6), mostly because active satellites manoeuvre.

## Limits

- It is the difference between two published orbits. Errors common to both are not included.
- It comes from a single two-day period of solar activity. A solar storm would make drag less predictable. Re-run the script to update it.
- No estimate is given once the orbit data would be more than 9 days old.
- It is not a covariance, and **no collision probability is derived from it**. The screening and avoidance code do not use it.
- The region is drawn thicker than real so that it can be seen. Its real length is kept once that is visible. The panel states the enlargement.
