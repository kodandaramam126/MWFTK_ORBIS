"""Physics of the AEGIS laboratory (Phase 12): how a hypothetical spacecraft moves, is powered and is shielded.

Frame ECI J2000 axes; km, km/s, s unless a name says otherwise. Forces: point-mass gravity + J2 + drag (exponential
atmosphere, co-rotation ignored) + finite thrust fixed in the RTN frame. Integrator SciPy DOP853. Nothing here reads or
changes the live mission.
"""
from __future__ import annotations

import bisect
import math

import numpy as np
from scipy.integrate import solve_ivp

from app.orbital_physics.numerical import J2
from app.orbital_physics.twobody import MU_EARTH, R_EARTH

G0 = 9.80665
CD = 2.2  # free-molecular drag coefficient, the usual assumption for compact spacecraft

# Vallado, Fundamentals of Astrodynamics, table 8-4: base altitude km, density kg/m^3, scale height km (mean solar activity).
ATMOSPHERE = ((0, 1.225, 7.249), (100, 5.297e-7, 5.877), (110, 9.661e-8, 7.263), (120, 2.438e-8, 9.473), (130, 8.484e-9, 12.636),
              (140, 3.845e-9, 16.149), (150, 2.070e-9, 22.523), (180, 5.464e-10, 29.740), (200, 2.789e-10, 37.105),
              (250, 7.248e-11, 45.546), (300, 2.418e-11, 53.628), (350, 9.518e-12, 53.298), (400, 3.725e-12, 58.515),
              (450, 1.585e-12, 60.828), (500, 6.967e-13, 63.822), (600, 1.454e-13, 71.835), (700, 3.614e-14, 88.667),
              (800, 1.170e-14, 124.64), (900, 5.245e-15, 181.05), (1000, 3.019e-15, 268.00))
_BASE = [row[0] for row in ATMOSPHERE]


def density(alt_km: float) -> float:
    """Air density [kg/m^3]. Real density varies by a factor of several with solar activity; callers scale it."""
    h0, rho, scale = ATMOSPHERE[max(0, bisect.bisect_right(_BASE, alt_km) - 1)]
    return rho * math.exp(-(alt_km - h0) / scale)


class Trajectory:
    """Piecewise dense solution. at(t) -> (r, v) tuples; positions(ts) -> (n, 6) array."""

    def __init__(self, pieces):
        self.pieces = sorted(pieces, key=lambda p: p[0])  # (t_lo, t_hi, OdeSolution)
        self.starts = [p[0] for p in self.pieces]
        self.t0, self.t1 = self.pieces[0][0], self.pieces[-1][1]

    def states(self, ts) -> np.ndarray:
        ts = np.clip(np.atleast_1d(np.asarray(ts, float)), self.t0, self.t1)
        which = np.clip(np.searchsorted(self.starts, ts, side="right") - 1, 0, len(self.pieces) - 1)
        out = np.empty((len(ts), 6))
        for k in np.unique(which):
            m = which == k
            out[m] = self.pieces[k][2](ts[m]).T
        return out

    def at(self, t: float):
        y = self.states([t])[0]
        return tuple(y[:3]), tuple(y[3:])


def _rhs(area_over_m: float, rho_factor: float, thrust=None):
    """thrust = (force_N, (R,T,N) unit direction, mass at t_on [kg], mass flow [kg/s], t_on)."""
    k_drag = 0.5 * CD * area_over_m * rho_factor * 1000.0  # with v in km/s gives km/s^2: 0.5 rho (1000 v)^2 / 1000

    def f(t, y):
        x, y_, z, vx, vy, vz = y.tolist()
        r2 = x * x + y_ * y_ + z * z
        r = math.sqrt(r2)
        k = -MU_EARTH / (r2 * r)
        j = 1.5 * J2 * MU_EARTH * R_EARTH ** 2 / (r2 * r2 * r)
        z2 = 5 * z * z / r2
        ax, ay, az = k * x + j * x * (z2 - 1), k * y_ + j * y_ * (z2 - 1), k * z + j * z * (z2 - 3)
        if k_drag:
            q = k_drag * density(r - R_EARTH) * math.sqrt(vx * vx + vy * vy + vz * vz)
            ax -= q * vx
            ay -= q * vy
            az -= q * vz
        if thrust is not None:
            force, (dr, dt, dn), m0, flow, t_on = thrust
            a = force / (m0 - flow * (t - t_on)) / 1000.0
            hx, hy, hz = y_ * vz - z * vy, z * vx - x * vz, x * vy - y_ * vx
            h = math.sqrt(hx * hx + hy * hy + hz * hz)
            rx, ry, rz, nx, ny, nz = x / r, y_ / r, z / r, hx / h, hy / h, hz / h
            tx, ty, tz = ny * rz - nz * ry, nz * rx - nx * rz, nx * ry - ny * rx
            ax += a * (dr * rx + dt * tx + dn * nx)
            ay += a * (dr * ry + dt * ty + dn * ny)
            az += a * (dr * rz + dt * tz + dn * nz)
        return [vx, vy, vz, ax, ay, az]
    return f


def propagate(state, t0: float, t1: float, area_over_m: float, rho_factor: float = 1.0, burns=(), area_changes=()) -> Trajectory:
    """Integrate from t0 to t1 (either direction). burns: (t_on, t_off, force_N, direction_rtn, mass_kg, flow_kg_s);
    area_changes: (t_on, t_off, area_over_m). Every switch is an integration boundary, so no step crosses a discontinuity."""
    sign = 1 if t1 >= t0 else -1
    cuts = {t0, t1}
    for b in (*burns, *area_changes):
        cuts.update(t for t in b[:2] if min(t0, t1) < t < max(t0, t1))
    cuts = sorted(cuts, reverse=sign < 0)
    y, pieces = np.array([*state[0], *state[1]], float), []
    for a, b in zip(cuts, cuts[1:]):
        mid = (a + b) / 2
        burn = next((x for x in burns if x[0] <= mid < x[1]), None)
        aom = next((x[2] for x in area_changes if x[0] <= mid < x[1]), area_over_m)
        thrust = (burn[2], burn[3], burn[4], burn[5], burn[0]) if burn else None
        sol = solve_ivp(_rhs(aom, rho_factor, thrust), (a, b), y, method="DOP853", rtol=1e-9, atol=1e-7, dense_output=True)
        if not sol.success or np.linalg.norm(sol.y[:3, -1]) < R_EARTH + 90:
            raise ArithmeticError("the trajectory re-enters or could not be integrated")
        pieces.append((min(a, b), max(a, b), sol.sol))
        y = sol.y[:, -1]
    if not pieces:
        raise ValueError("empty time span")
    return Trajectory(pieces)


def response(n: float, tau: np.ndarray) -> np.ndarray:
    """Clohessy-Wiltshire displacement (R, T, N) at time tau after a unit velocity change, for each thrust axis:
    result[..., i, j] = displacement i [s] per unit velocity change along j. Used to size a manoeuvre, never as the result."""
    s, c, z = np.sin(n * tau), np.cos(n * tau), np.zeros_like(tau)
    return np.stack([np.stack([s / n, 2 * (1 - c) / n, z], -1), np.stack([-2 * (1 - c) / n, 4 * s / n - 3 * tau, z], -1),
                     np.stack([z, z, s / n], -1)], -2)


def rtn_basis(r, v) -> np.ndarray:
    """Rows R, T, N."""
    r, v = np.asarray(r, float), np.asarray(v, float)
    R = r / np.linalg.norm(r)
    N = np.cross(r, v)
    N /= np.linalg.norm(N)
    return np.stack([R, np.cross(N, R), N])


def closest(sat: Trajectory, deb: Trajectory, near: float) -> dict:
    """Closest approach next to `near`. Newton steps on the straight relative motion; converges in a few steps at km/s speeds."""
    t = near
    for _ in range(12):
        d = np.subtract(deb.states([t])[0], sat.states([t])[0])
        step = -float(d[:3] @ d[3:]) / float(d[3:] @ d[3:])
        t = min(max(t + step, sat.t0), sat.t1)
        if abs(step) < 1e-6:
            break
    s, q = sat.states([t])[0], deb.states([t])[0]
    return {"t": float(t), "miss_km": float(np.linalg.norm(q[:3] - s[:3])), "sat": s, "deb": q}


def battery_run(t_on: float, t_end: float, sunlight, step: float, power_w: float, array_w: float, bus_w: float, battery_wh: float,
                usable: float = 0.3) -> tuple[np.ndarray, np.ndarray]:
    """Fire a thruster whenever energy allows. sunlight(t) array gives the lit fraction per step from t_on.
    Returns (running mask, state of charge). The battery starts full and may use `usable` of its capacity; after a cut-out it
    must recover a third of that before the thruster restarts. The spacecraft's own systems keep running and may go lower."""
    n = max(1, int(math.ceil((t_end - t_on) / step)))
    sun = sunlight(t_on + step * (np.arange(n) + 0.5)).tolist()
    run, soc = np.zeros(n, bool), np.empty(n)
    e, floor, on = battery_wh, battery_wh * (1 - usable), True
    restart, h = floor + battery_wh * usable / 3, step / 3600
    for k in range(n):
        gain = array_w * sun[k] - bus_w
        if on and e + (gain - power_w) * h < floor:
            on = False
        elif not on and e >= restart:
            on = True
        e = min(battery_wh, max(0.0, e + (gain - (power_w if on else 0.0)) * h))
        run[k], soc[k] = on, e / battery_wh
    return run, soc


# ---- Whipple shield: Ryan & Christiansen (2010), NTRS 20100006702, equations 1-7; the thin-bumper factor in the form of the
# NASA handbook JSC-64399, equations 4-27 to 4-32. Units there: cm, g/cm^3, km/s, ksi, degrees.
def _solve(fn) -> float:
    """The diameter d with fn(d) = d, for the thresholds that depend on the diameter itself."""
    lo, hi = 1e-3, 30.0
    for _ in range(50):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if fn(mid) > mid else (lo, mid)
    return math.sqrt(lo * hi)


def critical_diameter_cm(v_km_s: float, bumper_cm: float, wall_cm: float, spacing_cm: float, rho_p: float = 2.8, rho_b: float = 2.71,
                         yield_ksi: float = 40.0, angle_deg: float = 0.0) -> float:
    """Diameter of an aluminium sphere at the failure threshold of the rear wall (perforation or detached spall)."""
    cos = math.cos(math.radians(angle_deg))

    def low(v):  # eq. 1, cratering
        return ((wall_cm * math.sqrt(yield_ksi / 40) + bumper_cm) / (0.6 * cos ** (5 / 3) * math.sqrt(rho_p) * v ** (2 / 3))) ** (18 / 19)

    def high(v, f2=1.0):  # eq. 3, the projectile is shattered and spreads over the gap
        return 3.918 * f2 ** (-2 / 3) * wall_cm ** (2 / 3) * spacing_cm ** (1 / 3) * (yield_ksi / 70) ** (1 / 3) / (
            rho_p ** (1 / 3) * rho_b ** (1 / 9) * (v * cos) ** (2 / 3))

    def thin_bumper(d):  # required-wall factor: 1 for a thick enough bumper, rising to s without one (evaluated at Vn = 7 km/s)
        x = (bumper_cm / d) / ((0.2 if spacing_cm / d >= 30 else 0.25) * rho_p / rho_b)
        if x >= 1:
            return 1.0
        v = 7 / cos
        bare = d ** (19 / 18) * 0.6 * cos ** (5 / 3) * math.sqrt(rho_p) * v ** (2 / 3) * math.sqrt(40 / yield_ksi)
        good = (d / high(v)) ** 1.5 * wall_cm
        s = max(1.0, bare / good)
        return s - 2 * x * (s - 1) + x * x * (s - 1)

    vn = v_km_s * cos
    f2 = thin_bumper(_solve(lambda d: high(7 / cos, thin_bumper(d))))
    v_low = 2.6
    for _ in range(4):  # eq. 2 depends on the diameter, which depends on the velocity
        ratio = bumper_cm / low(v_low / cos)
        v_low = 2.6 if ratio >= 0.16 else min(6.9, 1.436 * ratio ** (-1 / 3))
    if vn <= v_low:
        return low(v_km_s)
    if vn >= 7:
        return high(v_km_s, f2)
    a, b = low(v_low / cos), high(7 / cos, f2)
    return a + (b - a) * (vn - v_low) / (7 - v_low)  # eq. 7, shatter regime
