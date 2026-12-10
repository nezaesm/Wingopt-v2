import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity.coupled import solve_coupled
from fidelity.panel import solve
from geometry.cst import BASE_INCIDENCE_DEG, contour

RE = 462000
XFOIL_CL, XFOIL_CD = 0.8887, 0.01485  # tests/data/xfoil_viscous.csv header (baseline, free air)
SA = {0.448: 1.174, 0.224: 1.475}      # Zerihan thesis, 2D Spalart-Allmaras downforce


def upright():
    """Baseline chord-aligned, suction side up, counter-clockwise (the XFOIL case)."""
    return (contour(140, incidence_deg=0.0) * [1, -1])[::-1].copy()


def at(h, **kw):
    c = contour(140, **kw)
    c[:, 1] += h - c[:, 1].min()
    return c


@pytest.fixture(scope="module")
def free():
    return solve_coupled(upright(), RE, alpha=BASE_INCIDENCE_DEG)


def test_free_air_matches_xfoil(free):
    # pass mark 1: Cl within 3%; drag held to the boundary-layer module's 10%
    assert free.converged
    assert abs(free.cl / XFOIL_CL - 1) < 0.03
    assert abs(free.cd / XFOIL_CD - 1) < 0.10
    assert free.x_sep is None


def test_coupling_reduces_free_air_lift(free):
    inviscid = solve(upright(), alpha_deg=BASE_INCIDENCE_DEG).cl
    assert 0.05 < 1 - free.cl / inviscid < 0.20


def test_far_from_ground_equals_free_air(free):
    r = solve_coupled(at(50.0, incidence_deg=BASE_INCIDENCE_DEG), RE, ground=True)
    assert r.converged
    assert abs(-r.cl / free.cl - 1) < 0.005


_ground = {}


def in_ground(h):
    if h not in _ground:
        _ground[h] = solve_coupled(at(h), RE, ground=True)
    return _ground[h]


@pytest.mark.parametrize("h", sorted(SA))
def test_ground_effect_matches_thesis(h):
    # pass mark 2: within 10% of S-A for h/c >= 0.224
    r = in_ground(h)
    assert r.converged
    assert abs(-r.cl / SA[h] - 1) < 0.10


def test_regression_lock_at_h_0224():
    # Change detection, not accuracy: values validated on 2026-12-04 (validation/coupled_checks.py).
    # The 10% accuracy band above cannot see a lost source image (+5.5% Cl) or a wrong drag formula (-4.5% Cd).
    # If a deliberate solver change moves these, re-run the validation checks before updating them.
    r = in_ground(0.224)
    assert abs(-r.cl / 1.4747 - 1) < 0.01
    assert abs(r.cd / 0.02782 - 1) < 0.02


def test_answer_does_not_depend_on_starting_guess():
    a = solve_coupled(at(0.448), RE, ground=True, start=0.5)
    b = solve_coupled(at(0.448), RE, ground=True, start=1.0)
    assert a.converged and b.converged
    assert abs(a.cl / b.cl - 1) < 1e-3


def test_stagnation_reaching_trailing_edge_is_reported_not_raised():
    # Regression: this design and starting guess moved stagnation onto the TE panel and raised ValueError.
    rng = np.random.default_rng(2)
    d = [dict(ds=rng.uniform(-0.02, 0.02, 5), dp=rng.uniform(-0.02, 0.02, 5), inc=rng.uniform(1.5, 5.5))
         for _ in range(8)][7]
    r = solve_coupled(at(0.134, d_suction=d["ds"], d_pressure=d["dp"], incidence_deg=d["inc"]), RE,
                      ground=True, start=1.5)
    assert not r.converged
