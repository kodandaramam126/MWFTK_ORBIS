# Response feasibility (ORFE): method

ORFE, the Orbital Response Feasibility Envelope, answers one question: *which responses to this close approach remain possible, until when, and why do the others fail?* ORFE is our name for the feature. The idea of a manoeuvre trade space is not ours: NASA CARA publishes it.

Code: `backend/app/response_feasibility/`. Interface: **Protect** (real data) and **Explore** (made-up examples).

## Steps

1. **Reference.** Everything is counted in seconds from the time of closest approach (TCA). Both states are given there and flown backwards.
2. **Without a response.** The collision probability is calculated if covariance and object size exist ([COLLISION_ASSESSMENT.md](COLLISION_ASSESSMENT.md)).
3. **Grid.** 40 start times x 12 sizes x 6 directions = 2,880 burns, all flown with two-body + J2 and finite thrust.
4. **Constraints.** Every burn keeps its first failure: no time, engine, propellant, burn length, orbit change, goal.
5. **Goal.** With covariance: probability at most 3e-6, also if the stated uncertainty is half or double. Without: at least 2 km apart.
6. **Last moment.** The last working start time is narrowed down twice; its resolution is reported. Delays are counted back from it, step by step.
7. **Short list.** The smallest working burn at several times, and a larger version that leaves room for errors.
8. **Checks on the short list.** A second calculation by other code, 400 tries with random burn errors, and a search for new encounters. If every first choice meets another object, up to 14 clearly different burns are screened.
9. **Suggestion.** The smallest push among the responses that pass everything.

## Words

| Status | Meaning |
|---|---|
| Robustly feasible | Passes every check; the lower 95 % confidence limit of the success share is at least 95 % |
| Nominally feasible | Passes as calculated, but fails with burn errors, or the uncertainty is unknown |
| Not feasible | At least one check fails |
| Indeterminate | Essential information is missing, for example the engine |

Public orbits have no covariance, so a response for a catalogue pair is never called robust.

## Limits of the method

- The grid is a search, not a proof. A smaller burn may exist between its points or in a mixed direction.
- The map tests the calculated burn. Burn errors and new encounters are tested for the short list only.
- "No response works" means: none found under these assumptions.
- Waiting never improves anything by itself. The "what if I wait" answer uses numbers the user assumes.
- Results are kept in memory (the newest 40) and disappear when the server restarts. Download the report to keep one.
