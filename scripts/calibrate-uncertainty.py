"""Re-measure the constants in backend/app/live/uncertainty.py from two copies of the CelesTrak cache taken days apart.

    python scripts/calibrate-uncertainty.py <folder with the older copy of data/cache/celestrak> [newer folder]

Each older element set is propagated with SGP4 to the epoch of the object's newer set; the difference is split into height,
along-path and sideways parts. Even catalogue numbers are used for fitting and odd ones for testing. Network is not used.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.live.elements import jd_of, parse_elements  # noqa: E402


def load(folder: Path) -> dict:
    out = {}
    for f in sorted(folder.glob("gp-*.json")):
        for s in parse_elements(json.loads(f.read_text(encoding="utf-8"))["body"], f.stem):
            out[s.norad_id] = s
    return out


old, new = load(Path(sys.argv[1])), load(Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "cache" / "celestrak")
rows = []
for n, s in new.items():
    o = old.get(n)
    if o is None or s.epoch_utc <= o.epoch_utc:
        continue
    jd, fr = jd_of(s.epoch_utc)
    e1, r1, _ = o.satrec.sgp4(jd, fr)
    e2, r2, v2 = s.satrec.sgp4(jd, fr)
    if e1 or e2:
        continue
    r2, v2 = np.array(r2), np.array(v2)
    R, N = r2 / np.linalg.norm(r2), np.cross(r2, v2) / np.linalg.norm(np.cross(r2, v2))
    d, t = np.array(r1) - r2, (s.epoch_utc - o.epoch_utc).total_seconds() / 86400
    mm = o.mean_motion_rev_day
    a = (398600.8 / (mm * 2 * math.pi / 86400) ** 2) ** (1 / 3)
    rows.append((n, t, abs(d @ R), abs(d @ np.cross(N, R)), abs(d @ N), mm, abs(o.satrec.ndot) * 1440**2 / (2 * math.pi) * t * t * 2 * math.pi * a))
n, t, H, T, S, mm, D = np.array(rows).T
print(len(rows), "objects compared; gap", round(t.min(), 2), "to", round(t.max(), 2), "days")
train = n % 2 == 0
for label, m, drag in (("low orbit", mm > 11, True), ("high orbit", mm <= 11, False)):
    for name, e in (("along", T), ("height", H), ("sideways", S)):
        use = drag and name == "along"

        def width(p, k):
            return np.sqrt(p[0] ** 2 + (p[1] * t[k]) ** 2 + ((p[2] * D[k]) ** 2 if use else 0))

        def loss(lp, k=m & train):  # 95 % quantile loss on the logarithm, so a few huge errors do not dominate
            x = np.log(e[k] + 0.01) - np.log(width(np.exp(lp), k) + 0.01)
            return np.mean(np.where(x > 0, 0.95 * x, -0.05 * x))
        best = min((minimize(loss, np.log(np.array([0.3, 0.5, 0.3]) * s0), method="Nelder-Mead", options={"maxiter": 4000}) for s0 in (0.3, 1, 3, 20)), key=lambda q: q.fun)
        p = np.exp(best.x)
        te = m & ~train
        print(f"{label:10s} {name:8s} {np.round(p if use else p[:2], 3)}  contains {np.mean(e[te] <= width(p, te)):.1%} of {te.sum()} unseen objects")
