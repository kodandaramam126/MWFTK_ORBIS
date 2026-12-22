# Phase 11: regression report

| Suite | Baseline (`19fdb83`) | Phase 11 |
|---|---|---|
| Backend (pytest) | 158 passed, 1 failed | 201 passed, 1 failed (the same test) |
| Frontend (vitest) | 55 passed | 66 passed |
| Typecheck and production build | clean | clean |

**The failing test** is `test_alarm_and_risk_value_come_from_the_validation_selected_models`. It fails on untouched `main`: the trained models on this laptop date from 2026-12-12 and lack the `regression_model` field that newer code expects. The model files are not in git. Get the current files from the teammate who trained them, or retrain with `scripts/train-models.py`.

No existing test was removed or weakened.

## Checked in the browser (live data)

| Check | Result |
|---|---|
| Opens in Original with the existing cameras | Pass |
| ISS selected, solar view opened, then closed with Backspace and with key 1 | Selection and camera kept |
| Graphics context lost in a solar view | View closes with a message; the operational scene continues |
| Earth textures missing | Near-Earth still renders, with plain colours |
| One planet model missing | Only that planet is left out |
| Environment endpoint down | "Positions unavailable"; the operational scene stays visible |

## Intentional change to the Original view

The camera panel gains one selector, so the Context panel starts about 35 px lower.

## Not checked

Two paired laptops, the Avoidance Planner and practice copies opened by hand after a view change (their automated tests pass), and browsers other than Edge.

Screenshots: `docs/images/phase11/`.
