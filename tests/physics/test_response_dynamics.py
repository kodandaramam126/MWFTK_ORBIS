"""The batch integrator and burn model against independent answers."""
import math

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from app.orbital_physics import batch as B
from app.orbital_physics.numerical import J2, integrate
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state, propagate

R0, V0 = circular_state(550, 53, 40, 75)
Y = np.array([[*R0, *V0]])


def test_gravity_is_the_gradient_of_the_potential():
    def pot(r):
        m = np.linalg.norm(r)
        return MU_EARTH / m * (1 - J2 * (R_EARTH / m) ** 2 * (1.5 * (r[2] / m) ** 2 - 0.5))
    r = np.array(R0)
    for i in range(3):
        h = np.eye(3)[i] * 1e-2
        assert B.gravity(r[None])[0][i] == pytest.approx((pot(r + h) - pot(r - h)) / 2e-2, rel=1e-7)


@pytest.mark.parametrize("alt", [350, 550, 1200])
def test_long_flights_agree_with_the_adaptive_integrator(alt):
    r, v = circular_state(alt, 97, 10, 20)
    T = 72 * 3600.0
    ref = integrate(r, v, 0, T, "j2", rtol=1e-12, atol=1e-10)(T)[0]
    assert np.linalg.norm(B.advance(np.array([[*r, *v]]), T, B.steps_for(T))[0, :3] - ref) * 1000 < 0.3  # metres after 3 days
    assert np.linalg.norm(B.path(r, v, 0, T)(np.array([T]))[0, :3] - ref) * 1000 < 0.05


def test_backward_then_forward_returns_to_the_start():
    back = B.path(R0, V0, 0, -24 * 3600.0)(np.array([-24 * 3600.0]))
    assert np.linalg.norm(B.advance(back, 24 * 3600.0, 480)[0, :3] - Y[0, :3]) * 1000 < 0.05


def test_energy_is_kept():
    def energy(y):
        r, v = y[0, :3], y[0, 3:6]
        m = np.linalg.norm(r)
        return v @ v / 2 - MU_EARTH / m * (1 - J2 * (R_EARTH / m) ** 2 * (1.5 * (r[2] / m) ** 2 - 0.5))
    assert energy(B.advance(Y, 86400.0, 480)) == pytest.approx(energy(Y), rel=1e-10)


def test_rocket_equation_time_and_mass():
    t = float(B.burn_time_s(50.0, 500.0, 20.0, 220.0))
    y = B.advance(np.array([[*R0, *V0, 500.0]]), t, 60, 20.0, 220.0, np.array([[0, 1.0, 0]]))
    assert y[0, 6] == pytest.approx(500 * math.exp(-50 / (220 * B.G0)), rel=1e-9)


def test_finite_burn_agrees_with_an_inertial_formulation():
    """Same burn written differently: cylindrical-style RTN basis from angular momentum, mass from the closed formula."""
    F, isp, m0, T = 0.5, 300.0, 400.0, 900.0
    u = np.array([0.6, 0.64, 0.48])
    got = B.advance(np.array([[*R0, *V0, m0]]), T, 24, F, isp, u[None])[0]

    def f(t, s):
        x, v = s[:3], s[3:]
        h = np.array([x[1] * v[2] - x[2] * v[1], x[2] * v[0] - x[0] * v[2], x[0] * v[1] - x[1] * v[0]])
        er, eh = x / math.sqrt(x @ x), h / math.sqrt(h @ h)
        et = np.array([eh[1] * er[2] - eh[2] * er[1], eh[2] * er[0] - eh[0] * er[2], eh[0] * er[1] - eh[1] * er[0]])
        rho2, s2 = x @ x, x[2] ** 2 / (x @ x)
        k = -MU_EARTH / rho2**1.5
        j = 1.5 * J2 * (R_EARTH**2 / rho2)
        a = k * x * np.array([1 + j * (1 - 5 * s2), 1 + j * (1 - 5 * s2), 1 + j * (3 - 5 * s2)])
        return np.concatenate((v, a + (u[0] * er + u[1] * et + u[2] * eh) * F / (m0 - F * t / (isp * 9.80665)) / 1000))
    ref = solve_ivp(f, (0, T), [*R0, *V0], method="RK45", rtol=1e-11, atol=1e-11).y[:, -1]
    assert np.linalg.norm(got[:3] - ref[:3]) * 1e6 < 5.0 and np.linalg.norm(got[3:6] - ref[3:]) * 1e6 < 0.01  # mm, mm/s


def test_a_short_strong_burn_becomes_an_instant_push():
    dv, late = 0.1, 6000.0
    inst = np.hstack((Y, [[500.0]]))
    inst[:, 3:6] += B.rtn(Y[:, :3], Y[:, 3:6], np.array([[0, dv / 1000, 0]]))
    gaps = []
    for thrust in (1.0, 10.0, 100.0):
        t = float(B.burn_time_s(dv, 500.0, thrust, 220.0))
        y = B.advance(np.hstack((Y, [[500.0]])), t, 24, thrust, 220.0, np.array([[0, 1.0, 0]]))
        gaps.append(np.linalg.norm(B.advance(y[:, :6], late - t, 60)[0, :3] - B.advance(inst[:, :6], late, 60)[0, :3]))
    assert gaps[0] > gaps[1] > gaps[2] and gaps[2] < 0.1 * gaps[0]


def test_in_track_push_drifts_three_times_dv_times_time():
    """Classic result: after whole orbits the object is 3 * dv * t away along its path (backwards for a forward push)."""
    a = np.linalg.norm(R0)
    t = 5 * 2 * math.pi * math.sqrt(a**3 / MU_EARTH)
    _, _ = propagate(R0, V0, t)
    push = Y.copy()
    push[:, 3:6] += B.rtn(Y[:, :3], Y[:, 3:6], np.array([[0, 1e-5, 0]]))
    d = np.linalg.norm(B.advance(push, t, 400)[0, :3] - B.advance(Y, t, 400)[0, :3])
    assert d == pytest.approx(3 * 1e-5 * t, rel=0.02)


def test_closest_approach_of_rows():
    a, b = B.advance(Y, -7.5, 2), Y.copy()
    b[:, :3] += [[0.3, 0, 0]]
    b[:, 3:] = B.rtn(Y[:, :3], Y[:, 3:], np.array([[0, 3.0, 7.0]]))
    b = B.advance(b, -7.5, 2)
    t, x, y = B.closest(a, b)
    d, w = y[0, :3] - x[0, :3], y[0, 3:] - x[0, 3:]
    assert abs(d @ w) < 1e-6 and t[0] == pytest.approx(7.5, abs=0.1)
