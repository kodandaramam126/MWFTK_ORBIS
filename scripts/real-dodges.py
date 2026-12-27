"""What 13,154 real collision warnings say about dodging. Writes backend/app/aegis/real_warnings.json (totals only; ESA's data stay out of git).

    python scripts/real-dodges.py

Data: ESA Collision Avoidance Challenge, train_data.csv (data/metadata/kelvins_cac_train.md). Each event has several warnings (CDMs) with the
position errors of both objects. Questions: from where do the objects come? How often is an early alarm false? How far would a satellite
have to jump, straight up or down, and how late could it decide?
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.aegis import manta  # noqa: E402

KEYS = ["r", "t", "n"]
use = ["event_id", "time_to_tca", "risk", "miss_distance", "relative_speed", "t_j2k_sma"] + [f"relative_{a}_{k}" for a in ("position", "velocity") for k in KEYS] + [f"{o}_{x}" for o in "tc" for x in ("sigma_r", "sigma_t", "sigma_n", "ct_r", "cn_r", "cn_t")]
d = pd.read_csv(ROOT / "data/raw/kelvins/train_data.csv", usecols=use).sort_values(["event_id", "time_to_tca"])
last = d.groupby("event_id").first()
v = last[[f"relative_velocity_{k}" for k in KEYS]].to_numpy()
elev = np.degrees(np.arcsin(np.abs(v[:, 0]) / np.linalg.norm(v, axis=1)))
out = {"events": int(len(last)), "warnings": int(len(d)), "source": {"title": "ESA Collision Avoidance Challenge, real warnings of 2015 to 2019", "url": "https://kelvins.esa.int/collision-avoidance-challenge/data/"},
       "arrival_deg": {str(q): float(np.percentile(elev, q)) for q in (50, 90, 95, 99)}, "within_5_deg": float(np.mean(elev < 5)), "speed_km_s": float(np.median(last.relative_speed) / 1000)}

# position error of the other object against the time that is left
rows = []
for a, b in ((0, 0.5), (0.5, 1), (1, 1.5), (1.5, 2.5), (2.5, 4), (4, 7)):
    q = d[(d.time_to_tca >= a) & (d.time_to_tca < b)]
    rows.append({"h": 24 * (a + b) / 2, "up_m": float(q.c_sigma_r.median()), "along_m": float(q.c_sigma_t.median()), "side_m": float(q.c_sigma_n.median())})
out["errors"] = rows

# false alarms: an event counts as an alarm if the newest warning at that moment says 1 in 10,000 or more; true if the final one still does
final = last[last.time_to_tca < 0.5]
alarm = []
for h in (120, 96, 72, 48, 36, 24, 16, 12):
    seen = d[d.time_to_tca >= h / 24].groupby("event_id").first()
    both = seen.merge(final[["risk"]], left_index=True, right_index=True, suffixes=("", "_final"))
    on = both[both.risk >= -4]
    alarm.append({"h": h, "alarms": int(len(on)), "real_in_the_end": int((both.risk_final >= -4).sum()), "still_real": int((on.risk_final >= -4).sum()), "false_share": float(1 - (on.risk_final >= -4).mean()) if len(on) else None})
out["alarms"] = alarm


def cov(e, o):
    s = [e[f"{o}_sigma_{k}"] for k in KEYS]
    c = np.diag(np.square(s))
    for i, j, k in ((1, 0, "ct_r"), (2, 0, "cn_r"), (2, 1, "cn_t")):
        c[i, j] = c[j, i] = np.clip(e[f"{o}_{k}"], -0.999, 0.999) * s[i] * s[j]
    return c


G, W = np.polynomial.legendre.leggauss(8)


def chance(m, C, parts):
    """Integral of the position error over the silhouette: signed rectangles (width across, height up) around the satellite."""
    return sum(sign * _rect(m, C, w, h) for sign, w, h in parts)


def _rect(m, C, w, h):
    P, k = np.linalg.inv(C), 1 / (2 * math.pi * math.sqrt(np.linalg.det(C)))
    x, y = np.meshgrid(m[0] + G * w / 2, m[1] + G * h / 2)
    q = P[0, 0] * x * x + 2 * P[0, 1] * x * y + P[1, 1] * y * y
    return float((k * np.exp(-q / 2) * np.outer(W, W)).sum() * w * h / 4)


def frame(e):
    """Expected miss and its error in the plane across the approach (side, up), both satellites' own errors included."""
    vr, x = np.array([e[f"relative_velocity_{k}"] for k in KEYS]), np.array([e[f"relative_position_{k}"] for k in KEYS])
    vo = math.sqrt(398600.4418e9 / (e["t_j2k_sma"] * 1000))
    T = vr + [0, vo, 0]
    T /= np.linalg.norm(T)
    N = np.cross([1, 0, 0], T)
    N /= np.linalg.norm(N)
    R = np.stack([np.cross(T, N), T, N], 1)  # the other object's own radial, along, across axes
    C = cov(e, "t") + R @ cov(e, "c") @ R.T
    s = vr / np.linalg.norm(vr)
    up = np.array([1.0, 0, 0]) - s[0] * s
    up /= np.linalg.norm(up)
    B = np.stack([np.cross(s, up), up])
    C2 = B @ C @ B.T
    good = np.isfinite(C2).all() and np.linalg.det(C2) > 0 and C2[0, 0] < 1e10
    return (B @ x, C2, abs(math.degrees(math.atan2(s[2], -s[1])))) if good else None


def after(m, C, az, shape, d):
    """Chance of a hit after a jump by d metres that comes out a little too short or too long."""
    return chance(m - [0, d], C + np.diag([0, (manta.AIM * d) ** 2]), manta.SHAPES[shape](az))


def plan(m, C, az, shape, target=1e-6):
    """Smallest safe jump, up or down; None if none within 3 km."""
    if after(m, C, az, shape, 0) <= target:
        return 0.0
    for d in np.concatenate([np.arange(5, 400, 5), np.arange(400, 3001, 25)]):
        ok = [q for q in (d, -d) if after(m, C, az, shape, q) <= target]
        if ok:
            return float(min(ok, key=lambda q: after(m, C, az, shape, q)))
    return None


# the real threats: last warning within a day and a chance of 1 in 100,000 or more for a satellite with a 5 m collision radius
rows = []
for eid, e in last[(last.time_to_tca < 1) & (last.risk >= -5)].iterrows():
    f = frame(e)
    if f is None:
        continue
    m, C2, az = f
    rows.append({**{k: after(m, C2, az, k, 0) for k in manta.SHAPES}, "sig_up": math.sqrt(C2[1, 1]), "sig_side": math.sqrt(C2[0, 0]), "jump": plan(m, C2, az, "turned"), "jump_box": plan(m, C2, az, "ducking")})
r = pd.DataFrame(rows)
print(r.describe(percentiles=[.1, .5, .9]).T.to_string())
out["threats"] = {"count": int(len(r)), "sigma_up_m": float(r.sig_up.median()), "sigma_side_m": float(r.sig_side.median()), "total": {k: float(r[k].sum()) for k in manta.SHAPES}, "safe_without_moving": {k: int((r[k] <= 1e-6).sum()) for k in manta.SHAPES},
                  "jump_m": {str(q): float(np.percentile(r.jump.abs(), q)) for q in (50, 75, 90, 100)}, "jump_box_max_m": float(r.jump_box.abs().max()), "jump_possible": float(r.jump.notna().mean()), "jumps": [float(q) for q in np.percentile(r.jump.abs(), np.arange(0, 101, 2))]}

# how old is the newest warning when the encounter comes?
age = last.time_to_tca * 24
gap = d.groupby("event_id").time_to_tca.diff().dropna() * 24
out["age"] = {"median_h": float(age.median()), "between_updates_h": float(gap.median()), "within_1h": float((age < 1).mean()), "within_6h": float((age < 6).mean()), "within_24h": float((age < 24).mean())}
own = d[d.time_to_tca < 1]
out["own"] = {f"{n}_m": float(own[f"t_sigma_{k}"].median()) for n, k in (("up", "r"), ("along", "t"), ("side", "n"))}

# the blind test: choose the jump with an old warning, then judge it with the last one, which the satellite did not see
judge = last[last.time_to_tca < 0.25]
blind, groups = [], dict(tuple(d[d.event_id.isin(judge.index)].groupby("event_id")))
sets = {h: [i for i, g in groups.items() if ((g.time_to_tca >= h / 24) & (g.time_to_tca < (h + 12) / 24)).any()] for h in (8, 16, 24, 48, 72)}
common = sorted(set.intersection(*map(set, sets.values())))  # the same events for every waiting time
end = {i: frame(judge.loc[i]) for i in common}
common = [i for i in common if end[i] is not None]
need = {i: after(*end[i], "turned", 0) > 1e-6 for i in common}
for h in (72, 48, 24, 16, 8):
    n = {"jumps": 0, "needless": 0, "needed": 0, "held": 0, "missed": 0, "no_plan": 0}
    risk, sizes = 0.0, []
    for i in common:
        g = groups[i]
        e = g[g.time_to_tca >= h / 24].iloc[0].to_dict()
        f = frame(e)
        dist = plan(*f, "turned") if f is not None else None
        if dist is None:
            n["no_plan"] += 1
            dist = 0.0
        if dist:
            n["jumps"] += 1
            sizes.append(abs(dist))
            n["needless"] += not need[i]
        risk += after(*end[i], "turned", dist)
        if need[i]:
            n["needed"] += 1
            n["held" if dist and after(*end[i], "turned", dist) <= 1e-6 else "missed"] += 1
    blind.append({"h": h, **n, "risk": risk, "median_m": float(np.median(sizes)) if sizes else 0.0, "p90_m": float(np.percentile(sizes, 90)) if sizes else 0.0})
out["blind"] = {"events": len(common), "needed": int(sum(need.values())), "risk_if_nothing": float(sum(after(*end[i], "turned", 0) for i in common)), "rows": blind}
print(json.dumps({k: out[k] for k in ("age", "own", "blind")}, indent=0))
print(json.dumps({k: v for k, v in out["threats"].items() if k != "jumps"}))
(ROOT / "backend/app/aegis/real_warnings.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
