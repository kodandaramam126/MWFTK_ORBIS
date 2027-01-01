# Where data comes from

| Kind | Label in the interface | Source | May be used for |
|---|---|---|---|
| Published orbits | Published elements | CelesTrak, Space-Track `gp` | Propagation |
| Calculated positions | Estimate from public orbits | SGP4 | Distances, preliminary screening |
| Conjunction messages | Published values (Space-Track); "CDM provided, source not verified" (pasted) | Space-Track `cdm_public`, or a CDM given by the operator | Display; assessment when states and covariance are included |
| VYOMA's own probability | Calculated here | [COLLISION_ASSESSMENT.md](COLLISION_ASSESSMENT.md) | Response studies |
| Historical messages | Historical CDM | ESA Kelvins, 2015 to 2019 | Machine-learning research only |
| Made-up encounters | Made-up example | VYOMA | Explore, tests, experiments |

## Space-Track rules in the code (`backend/app/live/spacetrack.py`)

| Product | Asked at most |
|---|---|
| All conjunctions | Every 8 hours |
| One conjunction; current orbits | Every hour (the single-conjunction query is not used yet) |
| Orbit history | Once per object, 730 days at once, then kept in one record that serves every window |
| All requests together | 25 a minute, 250 an hour (the limits are 30 and 300) |

After a refusal VYOMA waits at least 15 minutes, or as long as `Retry-After` says. The wait is stored on disk, so a restart does not reset it. Old data is then shown as old.

**Not tested against the real service:** this laptop has no Space-Track login, so these rules were tested with a simulated server.
