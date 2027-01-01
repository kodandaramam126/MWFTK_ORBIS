"""Covariance checks and rotation. A matrix that passes here is mathematically usable; that says nothing about realism:
realism needs past prediction errors of the same object, which VYOMA does not have."""
from __future__ import annotations

import numpy as np

ROUNDING = 1e-3  # CDMs carry 4 digits: a correlation matrix may lose definiteness by about this much through rounding alone


def rtn_axes(r, v) -> np.ndarray:
    """Columns R, T, N in the frame of r and v."""
    R = np.asarray(r, float) / np.linalg.norm(r)
    N = np.cross(r, v)
    N = N / np.linalg.norm(N)
    return np.column_stack((R, np.cross(N, R), N))


def check(cov, method: str | None = None) -> dict:
    """{"usable", "problems", "warnings", "matrix"}: symmetry, size, sign, definiteness and conditioning of a 3x3 or 6x6 matrix."""
    out: dict = {"usable": False, "problems": [], "warnings": [], "matrix": None, "condition_number": None}
    if cov is None:
        out["problems"].append("no covariance")
        return out
    c = np.asarray(cov, float)
    if c.shape not in ((3, 3), (6, 6)) or not np.isfinite(c).all():
        out["problems"].append("the covariance must be a finite 3x3 or 6x6 matrix")
        return out
    d = np.diag(c)
    if not np.allclose(c, c.T, rtol=1e-9, atol=1e-9 * max(d.max(), 1e-30)):
        out["problems"].append("the covariance is not symmetric")
        return out
    if (d[:3] <= 0).any():
        out["problems"].append("a position variance is zero or negative (the standard says to discount such a row)")
        return out
    if len(d) == 6 and (d[3:] <= 0).any():
        out["warnings"].append("a velocity variance is zero: only the position part is used")
        c, d = c[:3, :3], d[:3]
    s = np.sqrt(d)
    w, q = np.linalg.eigh(c / np.outer(s, s))
    if w[0] < -ROUNDING and len(c) == 6:
        part = check(c[:3, :3], method)
        if part["usable"]:  # the 2-D method needs only the position part, which the provider did state
            part["warnings"].insert(0, f"the full 6x6 covariance is not positive semidefinite (smallest correlation eigenvalue {w[0]:.2e}): only its position part is used")
            return part
    if w[0] < -ROUNDING:
        out["problems"].append(f"the covariance is not positive semidefinite (smallest correlation eigenvalue {w[0]:.2e})")
        return out
    if w[0] <= 0:
        out["warnings"].append("rounding made the covariance slightly indefinite: the negative part was removed")
        c = (q * np.maximum(w, 1e-12)) @ q.T * np.outer(s, s)
    out["condition_number"] = float(w[-1] / max(w[0], 1e-12))
    if out["condition_number"] > 1e10:
        out["warnings"].append("the covariance is almost singular")
    if (method or "").upper() == "DEFAULT":
        out["warnings"].append("the provider says this covariance is a DEFAULT value, not calculated: treat any probability with caution")
    out.update(usable=True, matrix=c)
    return out


def to_inertial(c: np.ndarray, r, v) -> np.ndarray:
    m = rtn_axes(r, v)
    m = m if len(c) == 3 else np.block([[m, np.zeros((3, 3))], [np.zeros((3, 3)), m]])
    return m @ c @ m.T
