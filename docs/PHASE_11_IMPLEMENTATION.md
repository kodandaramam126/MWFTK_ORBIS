# Phase 11 (AEGIS): implementation status

Branch `feature/phase11-aegis-environment`, from `main` at `19fdb83`, 2026-12-22.

Status words: **TESTED** = implemented and tested. **NOT VALIDATED** = implemented, checked by eye only. **PARTIAL**, **PROPOSED** (not built), **DEFERRED** (excluded for now by the specification), **EXISTING** = already in VYOMA and unchanged.

## Status by section

| Section | Feature | Status |
|---|---|---|
| 11A | Jerk-based display motion | EXISTING. Measured against SGP4 (see validation); no change needed |
| 11A | Reference frames | TESTED for the new service. One discrepancy found in existing code (see below) |
| 11B | Earth surface, sun glint, city lights by darkness, cloud layer and cloud shadows | NOT VALIDATED (visual) |
| 11B | Rayleigh, Mie and ozone single-scattering atmosphere | NOT VALIDATED (visual approximation) |
| 11B | Terrain normal maps, earthshine on spacecraft | PROPOSED |
| 11C | All ten bodies, orbit paths, ecliptic grid, axial tilt, phases, rings, tidal lock | TESTED (positions), NOT VALIDATED (appearance) |
| 11C | True and educational scale | TESTED |
| 11C | Views: near-Earth, network, Earth–Moon, inner, full; oblique, top-down, side; focus on any body | TESTED in the browser |
| 11C | Planet rotation, cinematic multi-scale tour | PROPOSED |
| 11C | JPL DE440/DE441, SPICE kernels | PROPOSED. DE441 is used only as a test reference |
| 11D | Catalogue, batching, typed arrays, picking | EXISTING |
| 11D | Workers, 1,000 to 50,000 object stress test, more catalogue groups, configurable synthetic debris | PROPOSED |
| 11E | Umbra, penumbra, eclipse intervals, irradiance | TESTED |
| 11E | Atmospheric density, space weather | Reported as unavailable. PROPOSED |
| 11E | Drag, solar pressure, lunar and solar gravity | PROPOSED |
| 11F | Spacecraft material changes, eclipse-dependent darkness on models | PROPOSED |
| 11F | ISS articulation from public telemetry | EXISTING |
| 11F | Synthetic spacecraft profile, power and battery | PROPOSED |
| 11G | Propulsion interface, finite thrust, mass accounting | PROPOSED |
| 11G | Plasma propulsion | DEFERRED |
| 11H | Optical sensor, detectability, onboard camera, detection, event camera | PROPOSED |
| 11H | LiDAR | DEFERRED |
| 11I | Environment selector, layer switches, context panel | TESTED |
| 11I | Spacecraft engineering panel, optical sensor panel | PROPOSED (they need 11F and 11H) |

The specification says to put the visual environment, solar-system navigation and illumination first, and not to build sensors or propulsion prematurely. Stages 5, 6 and 7 are therefore not started, and `SPACECRAFT_RESOURCE_MODEL.md` and `OPTICAL_OBSERVATION_RESEARCH.md` have not been written.

## Finding: the existing Sun and Moon vectors use a different equinox

`sun_unit_eci` and `moon_eci_km` in `backend/app/orbital_physics/earth.py` return positions for the equinox **of date**. The module documents them as J2000, and satellites are in J2000. Against JPL Horizons the Sun is 0.32° to 0.41° off and the Moon 0.39° to 0.58°. With the precession matrix VYOMA already uses for satellites, the Sun is within 0.007° and the Moon within 0.21°.

- **Effect today:** the day/night line is up to about 45 km off, and the "sunlit" flag on passes can change a few seconds early or late.
- **What was done:** the existing code is unchanged. The new service uses corrected vectors.
- **Decision needed:** whether to correct the existing functions too.

## Separate correction: screening froze the server

`upcoming()` propagated the whole catalogue in one call that blocks every other request until it returns. It now runs in batches with bit-identical results (tested). Longest freeze for 1,533 objects: 2.1 s before, 0.06 s after. Total time is unchanged at about 6 s.

## Separate correction: live orbits had stopped updating

On this laptop every CelesTrak download failed certificate checks, because the network's certificate is trusted by Windows but not by Python's bundled list. The catalogue silently stayed at 20 December. Downloads are now checked against the operating system's certificate store (`truststore`, new in `requirements.txt`). Verification stays on: expired, wrong-host and self-signed certificates were confirmed to be rejected. Space-Track, Supabase and the LLUVIA providers still use the bundled list and may fail in the same way on such a network.

## Added later

- **Live solar system**: `GET /api/environment/ephemeris` returns positions over a span; the client interpolates them every frame, so bodies move continuously at real speed, planets, Sun and Earth spin at their real rates, and distance, speed and light time are shown live. 1 hour/s, 1 day/s and 10 days/s are visual only and change nothing on the server.
- **Clocks**: IST and GMT on the simulator and the Ground Station, with mission-control cities, sidereal time and Julian date on request. All follow the server's clock.
- **Cosmic background** (on by default, with a switch): measured data only, 41,057 Hipparcos stars and NASA's Milky Way layer in its own colours. See `frontend/public/assets/cosmos/CREDITS.md`.
- **Uncertainty region** for the selected object: see `DEBRIS_UNCERTAINTY.md`.

## God's Eye View comparison

Upstream `5db1fe2` compared with the previously adapted `c4c9ecc`. **No upstream source was copied in Phase 11.**

| Upstream module | Class | Note |
|---|---|---|
| `motion.js` | ALREADY IMPLEMENTED | Only an import changed upstream |
| `catalog.js`, `ingestion.js`, `source.js`, `classify.js`, `celestrak.js` | ALREADY IMPLEMENTED | Upstream now restores all disk caches before any fetch; worth adapting later |
| `rendering.js`, `orbits.js` | ALREADY IMPLEMENTED | Cesium-specific parts not required |
| `orbitShell.js` (new) | ADAPT, later | Skips pairs whose altitude ranges can never meet; would shorten VYOMA's 6 s screening |
| `positionsWorker.js`, `positionsClient.js`, `sgp4Geodetic.js` (new) | NOT REQUIRED | They propagate in the browser; VYOMA keeps one engine on the server |
| `issArticulation.js`, `issTelemetry.js` | ALREADY IMPLEMENTED | |
| `lowPrecisionSun.js` | REFERENCE ONLY | Same formula family; also equinox of date |
| `globeFlight.js`, `globeJump.js`, `camera.js`, `cameraFraming.js`, `trackedCamera.js` | REFERENCE ONLY | VYOMA has its own eased flights |
| `cockpitOrbital*.js`, `sensors.js`, `imagingSensors.js` | REFERENCE ONLY | Earth-observation swaths, not debris detection |
| `atmosphereCompat.js` | NOT REQUIRED | Works around a Cesium shader fault |

## Files

- **Added, backend:** `app/environment/{__init__,ephemeris,illumination,service}.py`, `app/api/environment.py`
- **Added, frontend:** `rendering/environment/{EnhancedEarth.tsx,SolarSystemView.tsx,environment.css}`, `simulation/environment/{scales,useEnvironment}.ts`, `pages/SpaceSimulator/EnvironmentPanel.tsx`, `public/assets/earth/clouds_sss_4k.jpg`
- **Added, tests:** `tests/physics/test_environment.py`, `tests/physics/data/horizons_de441.json`, `tests/backend/test_environment_api.py`, `frontend/src/__tests__/environment.test.tsx`
- **Modified:** `app/core/config.py` (flags), `app/main.py` (router), `app/live/proximity.py` (batching), `OrbitalScene.tsx` (optional environment, pause, fly-to-range), `Earth.tsx` and `SolarSystem.tsx` (exports only), `SpaceSimulator.tsx`, `context.css`, `test_live_integration.py`
