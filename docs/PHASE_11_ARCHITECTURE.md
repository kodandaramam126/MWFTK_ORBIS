# Phase 11 (AEGIS): architecture

Phase 11 adds an environment around the existing simulator. It adds no second orbital engine and no second clock.

```
CelesTrak / session state ──> existing VYOMA backend (authoritative time and states)
                                   │ read only
                                   ├─ /api/environment/config         which views may be offered
                                   ├─ /api/environment/state          Sun, Moon, planets, irradiance   (polled every 30 s)
                                   ├─ /api/environment/orbits         orbit paths                      (hourly)
                                   └─ /api/environment/illumination   sunlight and eclipses of one object (every 20 s)
Simulator: Original (default) │ Near-Earth │ Earth orbital network │ Earth–Moon │ Inner │ Full solar system
```

## Isolation

- **Default.** The simulator always opens in **Original**, which renders the same components with the same inputs as before. The one visible difference is the cosmic background; switching it off restores the earlier sky.
- **Near-Earth and network.** The existing scene, with `EnhancedEarth` in place of `Earth` and layer switches.
- **Solar views.** A separate canvas. The operational scene stays mounted but paused behind it, so its camera, tracking and selection are kept. While a solar view is open, two graphics contexts exist and only one draws.
- **Backend.** The service reads the session and never writes to it (tested).
- **Failures.** If the server lacks the endpoints, only Original is offered. If a solar view fails or loses its graphics context, it closes with a message and the operational scene continues. A missing planet model leaves out only that planet.

## Feature flags (server `.env`)

| Variable | Default | Effect when `false` |
|---|---|---|
| `ORBIS_FEATURE_REALISTIC_ENVIRONMENT` | true | Near-Earth and network are not offered |
| `ORBIS_FEATURE_EXTENDED_SOLAR_SYSTEM` | true | The solar views are not offered; `/state` and `/orbits` return 404 |
| `ORBIS_FEATURE_ECLIPSE_VISUALIZATION` | true | No sunlight readout; `/illumination` returns 404 |

There are no experimental physics flags, because no experimental physics was built.

## Rollback

Set the three flags to `false`, or return to `main` (baseline commit `19fdb83`). Phase 11 changes no database, protocol or stored data.
