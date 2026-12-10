"""separation_point: suction-side x_sep from wall shear (no OpenFOAM needed)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity.rans import separation_point
from geometry.cst import contour


@pytest.fixture
def wing():
    xy = contour(300)
    xy[:, 1] += 0.2 - xy[:, 1].min()
    faces = (xy[1:] + xy[:-1]) / 2
    i_le = int(np.argmin(xy[:, 0]))
    le, te = xy[i_le], (xy[0] + xy[-1]) / 2
    e = (te - le) / np.hypot(*(te - le))
    x = (faces - le) @ e / np.hypot(*(te - le))
    suction = np.arange(len(faces)) >= i_le
    return xy, faces, e, x, suction


def shear(e, sign):
    return sign[:, None] * e[None, :] * 1e-3


def test_attached_returns_none(wing):
    xy, faces, e, x, suction = wing
    assert separation_point(xy, faces, shear(e, np.ones(len(faces)))) is None


def test_trailing_edge_separation(wing):
    xy, faces, e, x, suction = wing
    sign = np.where(suction & (x > 0.7), -1.0, 1.0)
    assert separation_point(xy, faces, shear(e, sign)) == pytest.approx(0.7, abs=0.01)


def test_pressure_side_reversal_ignored(wing):
    xy, faces, e, x, suction = wing
    sign = np.where(~suction & (x > 0.6), -1.0, 1.0)   # e.g. the concave pressure side near the TE
    assert separation_point(xy, faces, shear(e, sign)) is None


def test_te_corner_and_single_face_ignored(wing):
    xy, faces, e, x, suction = wing
    sign = np.ones(len(faces))
    sign[suction & (x > 0.995)] = -1.0                   # blunt TE corner
    k = np.where(suction & (x > 0.5))[0][0]
    sign[k] = -1.0                                       # one noisy face
    assert separation_point(xy, faces, shear(e, sign)) is None
