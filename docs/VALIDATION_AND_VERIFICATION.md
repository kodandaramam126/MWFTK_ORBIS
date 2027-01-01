# Verification, and what may be claimed

| Capability | Method | Needs | Evidence | Level |
|---|---|---|---|---|
| Live positions | SGP4 | Published orbits | Library reference cases, `test_phase03_physics.py` | Cross-checked |
| Close passes | SGP4 grid and refinement | Published orbits | Planted approaches | Synthetic |
| CDM reading | CCSDS 508.0-B-1 | A message | The standard's sample, KVN equals XML, damaged messages | Numerically verified |
| Collision probability | Foster-Estes; Monte Carlo | States, covariance, size | NASA case, exact formula, sampling | Cross-checked |
| Burns and flight | Two-body + J2, finite thrust | Spacecraft data | Two independent formulations | Cross-checked |
| Response feasibility | Grid, sampling, screening | All of the above | Cases A to H, 18 experiments | Synthetic |
| Uncertainty after a burn | M C M^T + burn errors | 6x6 covariance | 3,000 direct flights in each of four cases | Numerically verified |
| New encounters | Comparison with every available object | A catalogue | Fine search, planted objects | Synthetic |
| Historical risk models | Machine learning | ESA Kelvins | Test events from a later period | External historical data |

Nothing here is hardware-tested or operationally validated.

## Claims that hold

- VYOMA shows which responses stay feasible *under stated assumptions*, until when, and why others fail.
- Its collision probability reproduces a published NASA test case.
- It says "not known" when covariance or size is missing.
- It carries the spacecraft's uncertainty through the burn and applies every limit to 400 tries of each listed response.

## Claims to avoid

- That the trade-space idea is new, or that VYOMA replaces or beats NASA, ESA or SpaceX tools.
- "Safe", "flight-ready", "optimal" or "guaranteed".
- That the probability after a burn is validated: the method is checked against sampling, not against real manoeuvres.
- That a pasted message is authentic.
- That positions are measurements, or that every object in orbit is checked.
- That the historical models predict today's encounters.

## Next research steps

- A three-dimensional probability method, compared with NASA CARA's published one.
- Correlated errors between the two objects.
- The risk after a burn for slow encounters.

## Run the checks

GitHub runs the Python and website tests for every change of `main` (`.github/workflows/tests.yml`). Five tests need trained models, which are not in the repository; they are reported as skipped. The experiment can be started there by hand.


```powershell
.\.venv\Scripts\python -m pytest tests -q
```
```powershell
cd frontend; npx vitest run; npm run build
```
```powershell
.\.venv\Scripts\python scripts\orfe-experiments.py
```
