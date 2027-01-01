# Engineering audit, 2027-01-01

What was checked before building the response-feasibility feature, and what was found. Each claim of the implementation brief was tested against the code or its source first.

## Claims about the code

| Claim | Verdict | Evidence | Result |
|---|---|---|---|
| One shared one-hour interval for all Space-Track data | **True** | `cdm_public` hourly (guidance: every 8 h); `gp_history` daily (guidance: once per lifetime) | Fixed: a policy for each product |
| `MIN_RNG` unit is guessed | **True** | The code said "inferred"; the page printed "m". The public documentation does not state the unit | Fixed: shown without a unit, never calculated with |
| An unreadable TCA counts as upcoming | **True** | Reproduced with TCA = "garbage" | Fixed: UPCOMING / PAST / UNKNOWN |
| Time offsets are cut off | **True** | `12:00+05:30` was read as 12:00 UTC | Fixed: converted |
| Event identity uses names | **Partly** | Events used catalogue numbers, but matching a live pair to an official warning used the partner's name. The same encounter split in two when its TCA moved by 0.2 s | Fixed: numbers, and a 60 s window |
| The what-if mixes two epochs | **True** | The TCA offset counted from one "now", the states were read at a later one | Fixed: one reference epoch, regression test |
| Solver success is treated as acceptance | **Partly** | The checks were listed, but the result was shown whenever the solver converged, and no other object was checked | Fixed: every check must pass |
| Collision probability uses diagonal covariance only | **True** | `collision_probability.py` takes three sigmas | Added: full covariance and method selection |
| The device role comes from the URL | **Mostly false** | With Mission Link on (the default) the server checks a role-bound device token. Only with `ORBIS_LINK_REQUIRED=false` is the URL trusted; the tests use that | Kept; documented |
| Sun and Moon are in different axes from the satellites | **True** | 0.32 to 0.58 deg off | Fixed: within 0.015 deg (Sun) and 0.21 deg (Moon) of JPL Horizons |
| The machine-learning documents contradict each other | **True** | `PHASE_09_IMPLEMENTATION.md` describes an older data split | Marked as superseded |

Also found: an error answer from Space-Track could overwrite stored orbits with nothing; the Overview counted every object three times; wrong operator tokens could be tried without limit; docked Space Station modules counted as "new encounters" (found with live data).

## Claims about the outside world

| Claim | Verdict | Source |
|---|---|---|
| NASA already plots burn time against burn size and re-screens the new orbit | True | [NASA CARA, step 3](https://www.nasa.gov/cara/step-3-close-approach-risk-mitigation/) |
| NASA acts above 1e-4 and aims about 1.5 orders of magnitude lower | True | Same page, and [step 2](https://www.nasa.gov/cara/step-2-close-approach-risk-assessment/) |
| Space-Track's retrieval table | True | [Space-Track documentation](https://www.space-track.org/documentation) |
| The CDM standard is CCSDS 508.0-B-1 with two corrigenda | True | [CCSDS](https://ccsds.org/publications/bluebooks/entry/3064/) |
| ESA's test set over-represents high-risk events | True | [ESA Kelvins](https://kelvins.esa.int/collision-avoidance-challenge/data/) |
| The NASA handbook was updated in August 2026 | True that it exists; **its text was not read** | [NASA CARA](https://www.nasa.gov/cara/) |

## Second review, same day

An outside review of commit `89a676b` was checked in the same way.

| Finding | Verdict | Measured | Result |
|---|---|---|---|
| The covariance is not carried through a burn | **True** | The state part changes by 1 %; burn errors raise sigma from 100 to 537 m (0.5 m/s, 10 h early) | Fixed |
| Slow encounters fall back to a distance goal | **True** | | Fixed: undecided, and it says why |
| Random tries skip some limits and all other objects | **True** | In one test 18 % of the tries met an object that the planned burn missed | Fixed: every limit, every try |
| Other objects are compared with the old path during a burn | **True** | 3.3 km off at the end of a 5,333 s burn | Fixed |
| The deadline shown is not a robust one | **True** | About a minute earlier in the 12 h electric example; no robust burn at all can be found in other cases | Fixed: both are shown, the robust one leads |
| Wording suggests safety, authority or completeness | **True** | | Fixed, and a test forbids such words |
| A longer orbit history starts a second query | **True** | | Fixed: one record per object |
| GCRF is treated as J2000 | **True**, tiny effect | 0.8 m, equal for both objects | Fixed |
| No automatic tests on GitHub | **True** | | Added |
| `main` is not protected | Not changed | A GitHub setting for the repository owner | Open |

## Where the brief was not followed

- **Name.** The brief says ORBIS. The team renamed the product VYOMA, so VYOMA stays.
- **NASA's code** was not copied. One published test value was used as a reference.
- **`gp_history` once per lifetime** is taken literally: an old history grows only through VYOMA's own stored elements.
