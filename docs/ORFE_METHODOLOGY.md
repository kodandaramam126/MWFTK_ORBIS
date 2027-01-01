# Response feasibility (ORFE): method

ORFE, the Orbital Response Feasibility Envelope, answers one question: *which responses to this close approach remain possible, until when, and why do the others fail?* ORFE is our name for the feature. The idea of a manoeuvre trade space is not ours: NASA CARA publishes it.

Code: `backend/app/response_feasibility/`. Interface: **Protect** (real data) and **Explore** (made-up examples).

## Steps

1. **Reference.** Everything is counted in seconds from the time of closest approach (TCA). Both states are given there and flown backwards.
2. **Without a response.** The collision probability is calculated if covariance and object size exist ([COLLISION_ASSESSMENT.md](COLLISION_ASSESSMENT.md)).
3. **Grid.** 40 start times x 12 sizes x 6 directions = 2,880 burns, all flown with two-body + J2 and finite thrust.
4. **Constraints.** Every burn keeps its first failure: no time, engine, propellant, burn length, orbit change, goal.
5. **Goal.** With covariance: probability at most 3e-6, burn errors included, also if the stated position uncertainty is half or double. Without: at least 2 km apart.
6. **Last moment, as calculated.** The last passing start time is narrowed down twice; its resolution is reported.
7. **Short list.** The smallest passing burn at several times, a larger version that leaves room for errors, and the latest burn found that survives errors.
8. **Checks on the short list.** See below.
9. **If nothing holds up,** up to 14 clearly different burns are screened and the best three are checked in the same way.
10. **Two deadlines.** Delays are counted back, step by step, from the last burn *as calculated* and from the last listed burn that is *robust*. The interface leads with the robust one.
11. **Suggestion.** The smallest push among the robust responses, or among the nominal ones if none is robust.

## Uncertainty after a burn

The covariance is given at the original TCA, for the unchanged orbit. For a changed orbit VYOMA uses

    C_after = M C M^T + C_burn

- **M** carries the spacecraft's 6x6 state error back to the burn and forward along the new orbit (central differences through the burn model).
- **C_burn** is the error of carrying out the burn: size, pointing and timing. With constant thrust, "too much" means a longer burn, so that error enters at the end of the burn.

Measured: M changes the position uncertainty by about 1 %; burn errors can change it a lot. For 0.5 m/s, 10 hours early, sigma along the path grows from 100 m to over 500 m. The map adds C_burn and takes M = 1; every listed response gets the full formula. Against 3,000 directly sampled flights, each sigma agrees within 6 % (four cases, one of them a 4,000 s electric burn).

If only a position covariance is supplied it cannot be carried through a burn. It is then used unchanged, this is shown, and no response is called robust.

## Robustness

Each listed burn is repeated 400 times with random size, pointing and timing errors. **Every** constraint is applied to **every** try: time window, engine, burn length, propellant, burn size, lowest point, orbit change, risk goal, and other objects. For the last one, the spacecraft's own position and velocity error is drawn too. The lower 95 % confidence limit of the share that passes must reach 95 %.

The drawn burn error is not also counted in the probability of that try; the uncertainty of both objects is.

## Other objects

The path is followed continuously, also during the burn. This matters for weak engines: a 5,333 s burn moves the spacecraft 3.3 km before it ends. Only the objects VYOMA has are checked, by distance. This never clears the orbit.

## Slow encounters

When two objects meet slowly, the risk now is sampled (Monte Carlo), but the risk after a burn is **not supported**. The result says `RESPONSE_RISK_UNSUPPORTED`, the map shows distance for orientation, and every response stays undecided. A distance never stands in for a probability.

## Words

| Status | Shown as | Meaning |
|---|---|---|
| Robustly feasible | Robust in the tested model | Passes every check, and so do enough of the 400 tries |
| Nominally feasible | Passes as calculated only | Too many tries fail, or the uncertainty cannot be carried through the burn |
| Not feasible | Fails a check | At least one check fails |
| Indeterminate | Cannot be decided | Something essential is missing or unsupported |

Public orbits have no covariance, so a response for a catalogue pair is never called robust.

## Limits of the method

- The grid is a search, not a proof. A smaller burn may exist between its points or in a mixed direction.
- The map shows planned burns, with burn errors in the probability. Repeated tries and other objects are tested for the short list only.
- C_burn is a first-order formula. For a large burn many hours early the true spread is slightly curved.
- "No response works" means: none found under these assumptions.
- Waiting never improves anything by itself. The "what if I wait" answer uses numbers the user assumes.
- Results are kept in memory (the newest 40) and disappear when the server restarts. Download the report to keep one.
