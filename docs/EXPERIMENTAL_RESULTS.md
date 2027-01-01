# Experiments: what does each part of the response model change?

Run with `scripts/orfe-experiments.py` (2 to 8 minutes). Engine version `orfe-2.0`, after the second review. Raw data: `docs/data/orfe_experiments.json`. All encounters are **synthetic**.

**Design.** 18 encounters, fixed before the first result: 3, 8 or 24 hours of warning; a chemical, an electric or an almost empty spacecraft; and two geometries (50 m and 300 m apart). Each planner proposes one burn by its own rules, and the complete model then judges it. Half of the encounters were assigned an extra object, planted on the path of the E5 proposal (5 of these 9 got one; where E5 proposes nothing there is no path).

| | Planner | Proposes a burn | Accepted by the complete model | Meets another object | Median push | Median decision time |
|---|---|---|---|---|---|---|
| E0 | Instant push, 2 km goal | 18 | 0 | 0 | 36 mm/s | 0.4 h before |
| E1 | + engine and propellant limits | 17 | 0 | 0 | 27 mm/s | 0.7 h |
| E2 | + finite burns | 17 | 0 | 0 | 27 mm/s | 1.3 h |
| E3 | + uncertainty | 9 | 0 | 4 | 12 mm/s | 0.1 h |
| E4 | + burn errors | 9 | 0 | 4 | 19 mm/s | 0.1 h |
| E5 | + delays | 8 | 0 | 5 | 19 mm/s | 2.0 h |
| E6 | + check for new encounters | 7 | 0 | 0 | 19 mm/s | 2.0 h |
| E7 | + half and double uncertainty (complete) | 7 | 7 | 0 | 36 mm/s | 2.0 h |

## What this shows

- **Distance alone asks for too much.** The 2 km rule proposed a burn in all 18 encounters; the probability asked for none in 9 of them.
- **Delays move the deadline most.** With realistic delays the decision is due about 2 hours before the encounter, not minutes.
- **The check for other objects works.** All 5 planted objects were found, and a clear burn was still found in 4 of those 5 encounters. In total, 7 of the 9 encounters that need a response had one.
- **Two encounters have no answer:** the electric and the almost empty spacecraft, each with 3 hours of warning.

## What this does not show

- "0 accepted" for E0 to E6 is largely **by construction**: planners without delays start at once, and the smallest burn sits exactly on its own limit, so a stricter judge refuses it. It is not evidence that simpler tools are bad.
- The 5 planted objects are deliberate traps, put exactly where E5 would fly. They say nothing about how often this happens in real traffic.
- 18 encounters are too few for statistics, and nothing here says how VYOMA compares with NASA or any operator.
- In one encounter (24 h, planted object) the clear burn found was 0.95 m/s, a hundred times the smallest. A finer search would probably find a smaller one.

Version 1.0 of the engine gave the same counts, and the same medians except for E4 (13 mm/s): the stricter uncertainty and robustness checks did not change which encounters have an answer.

A first run had two mistakes, both corrected before these results: the planted objects sat only in the closer geometry, and a response could bring an already known approach closer without being refused.
