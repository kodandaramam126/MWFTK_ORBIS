# Environment service: scientific model

Units are km, au, degrees and W/m². Axes are J2000 equatorial (ICRF-aligned). Time comes from the ORBIS session as UTC. TT = UTC + 69.184 s, and TDB is taken as TT (difference under 2 ms).

| Quantity | Model | Validity |
|---|---|---|
| Planets, Sun | JPL approximate Keplerian elements, Table 1 | 1800 to 2050; outside that the service answers "unavailable" |
| Moon | Astronomical Almanac low-precision series, precessed to J2000 (IAU-76) | Same range |
| Eclipse | Overlap of the apparent discs of the Sun and Earth (Montenbruck & Gill, *Satellite Orbits*, 3.4.2) | Any position above the surface |
| Irradiance | 1360.8 W/m² × (1 au / r)² × visible fraction (Kopp & Lean 2011) | Reference value, not a measurement |

**Visible fraction.** With a and b the angular radii of the Sun and Earth, and c the angle between their centres:

- c ≥ a + b: full sunlight
- c ≤ b − a: umbra
- otherwise: penumbra, with 1 − A / (π a²) of the Sun visible, where A is the overlap area of the two discs

**Eclipse times.** The orbit is sampled every 30 s and each crossing is refined to 0.05 s. Live objects use SGP4; practice objects use the two-body model.

## Assumptions and limits

- The Earth is a sphere of equatorial radius, with no refraction or absorption. This shifts low-orbit eclipse times by a few seconds.
- Live eclipse times inherit the SGP4 along-track error, typically 1 to 3 km (under 1 s) per day of element age in low orbit.
- "Earth" in the planet model is the Earth–Moon barycentre, up to 4,700 km from the Earth's centre.
- **Lunar eclipses are not predicted.** The Moon model's 0.2° error is a large part of the umbra's 0.7° radius at the Moon. The panel only says when an eclipse is possible.
- Atmospheric density and space weather are reported as unavailable. The atmosphere shader is a picture and must not be used for density or drag.
