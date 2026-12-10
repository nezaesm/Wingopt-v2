import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity.boundary_layer import analyse, march
from fidelity.panel import solve
from geometry.cst import contour

RE = 462000


def plate(re, trip):
    s = np.linspace(0, 1, 200)
    return march(s, s, np.r_[0, np.ones(199)], re, trip)


def test_blasius():
    layer = plate(1e6, 2.0)
    assert abs(layer.theta[-1] / (0.664 / np.sqrt(1e6)) - 1) < 0.02
    assert abs(layer.H[-1] - 2.61) < 0.02


def test_turbulent_plate_drag():
    assert abs(2 * plate(1e7, 0.001).theta[-1] / 0.0030 - 1) < 0.08


@pytest.fixture(scope="module")
def xfoil():
    return np.loadtxt(Path(__file__).parent / "data" / "xfoil_viscous.csv", delimiter=",")


def test_against_xfoil_edge_velocity(xfoil):
    up, lo, cd = analyse(xfoil[:, :2], xfoil[:, 2], RE)
    assert abs(cd / 0.01485 - 1) < 0.05
    k = int(np.where(np.diff(np.sign(xfoil[:, 2])))[0][0])
    for layer, e in ((up, xfoil[: k + 1][::-1]), (lo, xfoil[k + 1:])):
        le, b = int(e[:, 0].argmin()), int(layer.x.argmin())
        for x in (0.05, 0.5, 0.8, 0.95):
            def ref(j):
                return np.interp(x, e[le:, 0], e[le:, j])

            def mine(v):
                return np.interp(x, layer.x[b:], v[b:])

            assert abs(mine(layer.theta) / ref(4) - 1) < 0.05
            assert abs(mine(layer.H) / ref(6) - 1) < 0.08
            if x > 0.4:  # XFOIL normalizes cf by the freestream
                assert abs(mine(layer.cf * layer.ue**2) / ref(5) - 1) < 0.16


def test_drag_from_l0_pressures():
    c = contour(140)
    r = solve(c)
    _, suction, cd = analyse(c, r.gamma, RE)
    assert abs(cd / 0.01485 - 1) < 0.10
    assert suction.x_sep is None or suction.x_sep > 0.97


def test_separation_moves_forward_toward_ground():
    xs = []
    for h in (0.448, 0.224, 0.134, 0.09):
        c = contour(140)
        c[:, 1] += h - c[:, 1].min()
        xs.append(analyse(c, solve(c, ground=True).gamma, RE)[1].x_sep)
    assert all(np.diff(xs) < 0)
