"""Named inertial frames -> the J2000 axes (EME2000) in which VYOMA computes.

GCRF and EME2000 differ by the constant frame bias of the IERS Conventions (2010), chapter 5: about 0.02 arcsec, 0.8 m at 7,000 km.
Both objects of an encounter move together, so the effect on a miss distance is negligible; it is corrected so that the J2 force
always acts about the pole it was written for. The Earth-fixed ITRF needs Earth-orientation data and is refused.
"""
from __future__ import annotations

import math

import numpy as np

_AS = math.pi / (180 * 3600)
XI0, ETA0, DA0 = -0.016617 * _AS, -0.0068192 * _AS, -0.0146 * _AS
SAME = ("EME2000", "J2000")


def _r(axis: int, a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    m = np.eye(3)
    m[i, i] = m[j, j] = c
    m[i, j], m[j, i] = s, -s
    return m


GCRF_TO_J2000 = _r(0, -ETA0) @ _r(1, XI0) @ _r(2, DA0)


def to_j2000(frame: str, *vectors) -> list[list[float]]:
    """Positions or velocities given in `frame`, in J2000 axes. Raises ValueError for a frame VYOMA cannot convert."""
    if frame in SAME:
        return [[float(c) for c in v] for v in vectors]
    if frame == "GCRF":
        return [(GCRF_TO_J2000 @ np.asarray(v, float)).tolist() for v in vectors]
    raise ValueError(f"states in the {frame} frame are not supported yet; ask for EME2000 or GCRF")
