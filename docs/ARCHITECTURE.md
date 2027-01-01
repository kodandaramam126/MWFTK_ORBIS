# Architecture

One FastAPI server holds the truth; every browser shows it.

```
Home ─┬─ Ground Station (laptop 2): Overview · Watch · Protect · Explore · Engineering details
      └─ Simulator (laptop 1): 3-D view
             │  REST /api/*  and  WebSocket /ws/mission
      FastAPI server (backend/app)
        live/                  catalogue, SGP4, close passes, Space-Track, what-if
        conjunction/           CDM reader, covariance checks, collision probability
        response_feasibility/  the ORFE engine (below)
        orbital_physics/       two-body, J2, numerical and batch integration, Sun and Moon
        digital_twin/, decision_engine/, sessions/, link/, agent/
      intelligence/            historical ESA Kelvins models: research only, advisory
```

## Response feasibility

| File | Does |
|---|---|
| `contracts.py` | Spacecraft, delays, burn errors, limits with their sources |
| `scenarios.py` | Made-up encounters with known answers |
| `engine.py` | Grid, constraints, last moment, short list, second calculation, sampling |
| `secondary.py` | New encounters for every listed response |
| `service.py` | Three sources, frozen results with SHA-256, reviews, report |

| Request | Does |
|---|---|
| `GET /api/response-feasibility/options` | Spacecraft, delays, limits |
| `POST /api/response-feasibility/assess` | One study; at most two at once |
| `GET /api/response-feasibility/{id}`, `/envelope`, `/candidate/{rid}`, `/report` | Parts of a stored study |
| `POST /api/response-feasibility/{id}/review` | Records a decision; needs `X-Operator-Token` |

No request schedules a burn or contacts a spacecraft.
