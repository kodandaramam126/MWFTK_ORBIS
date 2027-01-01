"""Many trajectories at once: fixed-step Dormand-Prince 8th order (SciPy's DOP853 coefficients), two-body + J2, with optional thrust.

Every row has its own step length, so each burn starts and ends exactly on a step. State rows are [r km, v km/s, mass kg].
Thrust follows the local RTN direction:  a = F / m(t) * u(t),   dm/dt = -F / (Isp * g0).
Not modelled: drag, solar pressure, Sun/Moon gravity, higher gravity terms, thrust ramp-up. Checked against SciPy's adaptive
DOP853 on a separate formulation (tests/physics/test_response_dynamics.py).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.integrate import DOP853, solve_ivp

from app.orbital_physics.numerical import J2
from app.orbital_physics.twobody import MU_EARTH, R_EARTH

G0 = 9.80665
A, B, N = DOP853.A, DOP853.B, DOP853.n_stages
FORCE_MODEL = "Two-body + J2 (no drag, solar pressure, Sun or Moon); burns follow the local radial/in-track/cross-track direction"


def gravity(r: np.ndarray) -> np.ndarray:
    q = np.einsum("ij,ij->i", r, r)
    m = np.sqrt(q)
    k = 1.5 * J2 * MU_EARTH * R_EARTH**2 / (q * q * m)
    z = 5 * r[:, 2] ** 2 / q
    f = -MU_EARTH / (q * m)
    return np.stack((r[:, 0] * (f + k * (z - 1)), r[:, 1] * (f + k * (z - 1)), r[:, 2] * (f + k * (z - 3))), axis=1)


def rtn(r: np.ndarray, v: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Rows of RTN components turned into inertial vectors."""
    R = r / np.linalg.norm(r, axis=1, keepdims=True)
    n = np.cross(r, v)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return R * u[:, :1] + np.cross(n, R) * u[:, 1:2] + n * u[:, 2:3]


def advance(y: np.ndarray, dt, steps: int, thrust_n=None, isp_s: float = 1.0, u=None) -> np.ndarray:
    """Advance every row by its own total time `dt` (s, may be negative) in `steps` equal steps."""
    y = np.array(y, float)
    h = (np.broadcast_to(np.asarray(dt, float), (len(y),)) / steps)[:, None]
    flow = None if thrust_n is None else thrust_n / (isp_s * G0)

    def rhs(s):
        a = gravity(s[:, :3])
        d = np.zeros_like(s)
        if flow is not None:
            a = a + rtn(s[:, :3], s[:, 3:6], u) * (thrust_n / s[:, 6] / 1000.0)[:, None]
            d[:, 6] = -flow
        d[:, :3], d[:, 3:6] = s[:, 3:6], a
        return d
    k = np.empty((N, *y.shape))
    flat = k.reshape(N, -1)
    for _ in range(steps):
        k[0] = rhs(y)
        for i in range(1, N):
            k[i] = rhs(y + h * (A[i, :i] @ flat[:i]).reshape(y.shape))
        y += h * (B @ flat).reshape(y.shape)
    return y


def path(r, v, t0: float, t1: float):
    """One accurate J2 trajectory from t0 to t1 (either direction) as a function t -> array of [r, v] rows."""
    def f(_t, s):  # plain numbers: for a single orbit this is several times faster than arrays
        x, y, z, vx, vy, vz = s.tolist()
        q = x * x + y * y + z * z
        m = math.sqrt(q)
        g, k, w = -MU_EARTH / (q * m), 1.5 * J2 * MU_EARTH * R_EARTH**2 / (q * q * m), 5 * z * z / q
        return (vx, vy, vz, x * (g + k * (w - 1)), y * (g + k * (w - 1)), z * (g + k * (w - 3)))
    sol = solve_ivp(f, (t0, t1), np.array([*r, *v], float), method="DOP853", rtol=1e-12, atol=1e-10, dense_output=True)
    if not sol.success:
        raise ArithmeticError(f"integration failed: {sol.message}")
    return lambda t: sol.sol(np.asarray(t, float)).T


def burn_path(y0, mass_kg: float, t0: float, t1: float, thrust_n: float, isp_s: float, u):
    """One finite burn as a function of time: t -> rows of [r, v], continuous from the first second of thrust to the last."""
    flow, u = thrust_n / (isp_s * G0), np.asarray(u, float)[None]

    def f(t, s):
        a = gravity(s[None, :3])[0] + rtn(s[None, :3], s[None, 3:6], u)[0] * thrust_n / (mass_kg - flow * (t - t0)) / 1000.0
        return np.concatenate((s[3:6], a))
    sol = solve_ivp(f, (t0, t1), np.asarray(y0, float), method="DOP853", rtol=1e-11, atol=1e-10, dense_output=True, max_step=300.0)
    if not sol.success:
        raise ArithmeticError(f"integration failed: {sol.message}")
    return lambda t: sol.sol(np.asarray(t, float)).T


def burn_time_s(dv_m_s, mass_kg: float, thrust_n: float, isp_s: float):
    """Rocket equation: how long the engine must run for this velocity change."""
    return mass_kg * isp_s * G0 / thrust_n * (1 - np.exp(-np.asarray(dv_m_s, float) / (isp_s * G0)))


def closest(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Closest approach of row pairs that start near it. Returns (time shift s, rows a, rows b) at that moment."""
    a, b, t = np.array(a[:, :6], float), np.array(b[:, :6], float), np.zeros(len(a))
    for _ in range(4):
        d, w = b[:, :3] - a[:, :3], b[:, 3:] - a[:, 3:]
        dt = np.clip(-np.einsum("ij,ij->i", d, w) / np.maximum(np.einsum("ij,ij->i", w, w), 1e-18), -120, 120)
        a, b, t = advance(a, dt, 2), advance(b, dt, 2), t + dt
        if np.abs(dt).max() < 1e-6:
            break
    return t, a, b


def orbit(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(semi-major axis km, perigee altitude km), osculating."""
    r, v = y[:, :3], y[:, 3:6]
    rm = np.linalg.norm(r, axis=1)
    a = 1 / (2 / rm - np.einsum("ij,ij->i", v, v) / MU_EARTH)
    e = np.linalg.norm(np.cross(v, np.cross(r, v)) / MU_EARTH - r / rm[:, None], axis=1)
    return a, a * (1 - e) - R_EARTH


def steps_for(seconds: float, step: float = 180.0) -> int:
    """180 s keeps the error near 10 cm after 72 h at 350 km (tests/physics/test_response_dynamics.py)."""
    return max(4, math.ceil(abs(seconds) / step))
