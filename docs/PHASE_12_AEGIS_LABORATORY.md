# Phase 12: AEGIS, the debris-mitigation laboratory

The Simulator answers "will there be a collision?". The laboratory asks **"what can the spacecraft physically do about it, and at what cost?"** Open `/simulation-lab` (Home → Laboratory, or the link in the Simulator). `?scenario=C` opens a scenario directly.

Everything in it is hypothetical. It never reads or changes the live mission and cannot command anything. `ORBIS_FEATURE_AEGIS_LAB=false` switches it off.

## How an experiment works

1. The encounter is defined at closest approach, and both objects are integrated backwards to "now".
2. Each strategy is sized with linear relative motion, then **flown** by full numerical integration. Every reported number comes from the flown trajectory.
3. Risk is the 2-D collision probability from the assumed uncertainties and the area exposed.
4. The selector ranks the strategies that reach the allowed risk with mature technology and cause no new close approach. It may conclude that **nothing works**.

| Part | Where |
|---|---|
| Forces, thrust, drag, battery, shield equation | `backend/app/aegis/physics.py` |
| Strategies, selection, lifetime | `backend/app/aegis/lab.py` |
| Thrusters, scenarios A–I, sources, limits | `backend/app/aegis/catalogue.py` |
| `GET /api/aegis/config`, `POST /api/aegis/run` | `backend/app/api/aegis.py` (one experiment at a time) |
| Page, split-screen replay, charts | `frontend/src/pages/SimulationLab/` |

## What each strategy models

| Strategy | Model | Can be recommended |
|---|---|---|
| Chemical, Hall-effect, gridded ion, iodine ion | Finite thrust, rocket equation, best direction and start time; electric ones need sunlight or battery and pause when it runs low | Yes |
| Differential drag | Broadside or edge-on area in an exponential atmosphere | Yes |
| Ducking | Smaller exposed area; the miss distance does not change | Yes |
| Whipple shield | Ryan & Christiansen ballistic limit equation | For untrackable particles |
| Air-breathing plasma | Thrust from the air collected and the power available | No: experimental |
| Laser nudging | Photon pressure, best case | No: concept |
| Active debris removal | Velocity budget of a servicing mission | No: long-term measure |

**Cost** = weighted sum of five parts on fixed scales: remaining share of the allowed risk; share of the tank used per year (out and back); share of the usable battery; hours of interruption; kilometres of orbit change. The user sets the weights. The scales are a judgement, not a law: they decide the ranking, never whether a strategy works.

## Results of the nine scenarios

| | Outcome |
|---|---|
| A 48 h | Five strategies work. Chemical and plasma are practically equal per encounter; plasma uses about a sixth of the propellant |
| B 6 h, 1 tonne | Chemical, Hall and ion work; the iodine thruster is too weak |
| C 12 min | **No feasible mitigation.** Ducking cuts the risk to about a third |
| D 0.2 g of propellant | The engine cannot do it; differential drag can |
| E Eclipse | The Hall thruster runs out of power and pauses, but just succeeds; the ion thruster does not |
| F 200 km | Every manoeuvre and differential drag work in the thick air. The air-breathing thruster gives 9.6 mN against 14.9 mN of drag |
| G 3 mm particle | Only the shield matters, and it holds. A 10 mm particle goes through |
| H Dead satellite | Dodging works. Removal is shown as a separate, planned mission |
| I 30 threats a year | Air drag, not debris avoidance, empties the tank |

## Is adaptive choice worth it?

`scripts/aegis-experiment.py` flies every strategy through 200 random encounters (seed 12; results in `data/aegis_experiment.json`).

| Policy | Solved | 95 % interval | Median propellant |
|---|---|---|---|
| Always chemical | 63.0 % | 56–70 % | 1.65 g |
| Always Hall-effect | 68.0 % | 62–75 % | 0.23 g |
| Always gridded ion | 69.0 % | 63–75 % | 0.12 g |
| Always iodine ion | 40.0 % | 33–47 % | 0.06 g |
| Always differential drag | 33.0 % | 27–40 % | 0 |
| **Adaptive** | **78.5 %** | 73–84 % | 0.27 g (0.15 g if propellant matters most) |

In 43 of 200 cases nothing worked, 40 of them with under two hours of warning.

Read this with care. An adaptive choice solves whatever any of its strategies solves, so it cannot do worse; the measured gain is the size of the difference. It assumes a spacecraft that carries **all** these engines, and their mass and price are not counted. The random ranges are ours, not a survey of real encounters. This does not show that the approach is new or better than published methods.

## Validation

`tests/physics/test_aegis.py` checks: the propagator against the validated J2 one (5 m after a day), forward against backward integration (20 m after four days), drag decay against the analytic formula (1 %), small pushes against linear theory (0.2 %), the rocket equation, the battery's energy balance, the shield equation by hand, and the collision probability against 4 million random samples.

An experiment takes 0.1 to about 5 seconds. During the longest one the live mission still sent 11.7 updates a second, with a worst gap of 147 ms (115 ms without an experiment).

The spec's research claims were checked too. Two are worded more carefully here: ClearSpace-1's November 2026 milestone was a construction contract (ESA plans the launch for 2030), and OMLET is still moving from requirements to design. A 2026 review attributes the "6 mN against 26 mN" ground test to another company than NewOrbit's own paper does; the paper is cited.

## Limits

- Exponential atmosphere at mean solar activity; real density varies several-fold (slider "Air density").
- Uncertainties are assumed and constant during the warning time. Real tracking improves them, which often makes a manoeuvre unnecessary.
- New close approaches are checked against 60 synthetic neighbours, not the real catalogue.
- No attitude dynamics, thruster warm-up, plume effects or thermal limits. Turning broadside does not reduce solar power in the model.
- The shield equation is for aluminium spheres hitting head-on and does not cover solar panels.
- Real conjunctions from the live mission cannot be loaded into the laboratory yet.
