"""How uncertain the spacecraft's position is at the encounter AFTER a burn.

The covariance is known at the original time of closest approach (TCA), on the unchanged orbit. For a changed orbit two things happen:

    state error      flown back along the unchanged orbit to the burn, then forward along the changed one:  M C M^T
                     with M = d(state at TCA, changed orbit) / d(state at TCA, unchanged orbit), by central differences through the
                     real burn model;
    burn error       size (along the push), pointing (two axes across it) and timing, carried from the burn to TCA.

The map tries thousands of burns, so there the state error is taken as unchanged (M = 1: measured to alter sigma by about 1 %) and
only the burn error is added. Every listed response gets the full calculation. First order: for a large burn many hours early the
true spread is slightly curved. Checked against direct sampling in tests/physics/test_response_uncertainty.py.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.integrate import solve_ivp

from app.orbital_physics import batch as B
from app.orbital_physics.numerical import J2
from app.orbital_physics.twobody import MU_EARTH, R_EARTH

STEP_R, STEP_V = 1e-2, 1e-5  # km, km/s: central-difference steps


def gravity_gradient(r) -> np.ndarray:
    """3x3 derivative of two-body + J2 acceleration by position."""
    x = np.asarray(r, float)
    q = float(x @ x)
    m, k2 = math.sqrt(q), 1.5 * J2 * MU_EARTH * R_EARTH**2
    z, e = x[2], np.array([0.0, 0.0, 1.0])
    G = -MU_EARTH / (q * m) * (np.eye(3) - 3 * np.outer(x, x) / q)
    # a_J2 = k2 m^-5 [ x (5 z^2/m^2 - 1) - 2 z e ]
    f = 5 * z * z / q - 1
    G += k2 * (-5 * m**-7 * np.outer(x * f - 2 * z * e, x) + m**-5 * (np.eye(3) * f + np.outer(x, 10 * z * e / q - 10 * z * z * x / (q * q)) - 2 * np.outer(e, e)))
    return G


class Carrier:
    """Sensitivity of the position at TCA to a push at time t on the unchanged orbit."""

    def __init__(self, y0: np.ndarray, t_end: float):
        def f(_t, s):
            P = s[6:].reshape(6, 6)
            return np.concatenate((s[3:6], B.gravity(s[None, :3])[0], np.vstack((P[3:], gravity_gradient(s[:3]) @ P[:3])).ravel()))
        sol = solve_ivp(f, (0.0, t_end), np.concatenate((y0, np.eye(6).ravel())), method="DOP853", rtol=1e-9, atol=1e-9, dense_output=True)
        if not sol.success:
            raise ArithmeticError("the sensitivity integration failed")
        self._s = sol.sol

    def at(self, t) -> np.ndarray:
        """(n, 3, 3): km at TCA per km/s of push, given in the local radial / in-track / cross-track axes at time t."""
        s = self._s(np.atleast_1d(np.asarray(t, float))).T
        P = s[:, 6:].reshape(-1, 6, 6)
        r, h = s[:, :3], np.cross(s[:, :3], s[:, 3:6])
        R, N = r / np.linalg.norm(r, axis=1, keepdims=True), h / np.linalg.norm(h, axis=1, keepdims=True)
        # gravity conserves the symplectic form, so the inverse of P is [[Pvv^T, -Prv^T], [-Pvr^T, Prr^T]]: no matrix is inverted
        return -P[:, :3, 3:].transpose(0, 2, 1) @ np.stack((R, np.cross(N, R), N), axis=2)

    def over(self, t0, length) -> np.ndarray:
        """`at`, averaged over burns that start at t0 and last `length` seconds (5-point Gauss; a long burn turns with the orbit)."""
        t0, length = np.atleast_1d(np.asarray(t0, float)), np.atleast_1d(np.asarray(length, float))
        if length.max() < 120:
            return self.at(t0 + length / 2)
        x, w = np.polynomial.legendre.leggauss(5)
        return sum(wi / 2 * self.at(t0 + length * (1 + xi) / 2) for xi, wi in zip(x, w))

    def burn_covariance(self, t0, length, dv_m_s: np.ndarray, x) -> np.ndarray:
        """(n, 3, 3) km^2 at TCA from the errors `x` of burns that start at t0 and last `length` seconds."""
        dv = np.atleast_2d(np.asarray(dv_m_s, float)) / 1000
        size = np.linalg.norm(dv, axis=1)
        t0, E = np.asarray(t0, float), self.over(t0, length)
        # constant thrust: too large a burn is a burn that runs on for longer, so its extra push comes at the end
        along = np.einsum("nij,nj->ni", self.at(t0 + np.asarray(length, float)), dv) * x.magnitude
        # pointing: equal small turns about two axes across the push have covariance  s^2 (|v|^2 1 - v v^T)
        Q = (size**2)[:, None, None] * np.eye(3) - dv[:, :, None] * dv[:, None, :]
        late = np.einsum("nij,nj->ni", self.over(t0 + 1.0, length) - self.over(t0 - 1.0, length), dv) / 2 * x.timing_s
        return E @ Q @ E.transpose(0, 2, 1) * math.radians(x.pointing_deg) ** 2 + along[:, :, None] * along[:, None, :] + late[:, :, None] * late[:, None, :]


def state_maps(pb, burns: list[tuple[float, np.ndarray]]) -> np.ndarray:
    """(n, 3, 6): the matrix M above, position rows only, for each burn."""
    h = np.array([STEP_R] * 3 + [STEP_V] * 3)
    shift = np.vstack((np.diag(h), -np.diag(h)))
    start, T, V = [], [], []
    for tb, dv in burns:
        start.append(B.advance(pb.ya + shift, tb, B.steps_for(tb)))
        T += [tb] * 12
        V += [dv] * 12
    p = pb.to_tca(np.array(T), np.array(V), np.vstack(start))[0][:, :3].reshape(len(burns), 2, 6, 3)
    return ((p[:, 0] - p[:, 1]) / (2 * h[None, :, None])).transpose(0, 2, 1)
