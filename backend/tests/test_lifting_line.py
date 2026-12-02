"""Analytical verification of the independent reference, not validation of L0."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from validation.lifting_line import naca_zero_lift_rad, solve_lifting_line


@pytest.mark.parametrize("ar", [3., 6.4, 12.])
def test_ellipse_exact(ar):
    alpha = .08
    result = solve_lifting_line(alpha, ar, planform="elliptic")
    exact_cl = 2*math.pi*alpha/(1+2/ar)
    assert result["CL"] == pytest.approx(exact_cl, rel=1e-10)
    assert result["CDi"] == pytest.approx(exact_cl**2/(math.pi*ar), rel=1e-10)
    assert result["span_efficiency"] == pytest.approx(1., abs=1e-10)
    assert result["residual_inf"] < 1e-12


def test_zero_reflection_and_scaling():
    zero = solve_lifting_line(0.)
    assert zero == {"CL": 0., "CDi": 0., "span_efficiency": None, "residual_inf": 0.}
    one, negative, two = [solve_lifting_line(a) for a in (.05, -.05, .1)]
    assert negative["CL"] == pytest.approx(-one["CL"], rel=1e-12)
    assert negative["CDi"] == pytest.approx(one["CDi"], rel=1e-12)
    assert two["CL"] == pytest.approx(2*one["CL"], rel=1e-12)
    assert two["CDi"] == pytest.approx(4*one["CDi"], rel=1e-12)
    assert two["span_efficiency"] == one["span_efficiency"]
    assert 0 < one["span_efficiency"] <= 1


def test_rectangle_convergence():
    coarse, medium, fine = [solve_lifting_line(.1, terms=n) for n in (16, 32, 64)]
    for key in ("CL", "CDi"):
        assert abs(medium[key]-fine[key]) < abs(coarse[key]-medium[key])
        assert abs(medium[key]-fine[key])/abs(fine[key]) < 1e-4
    assert fine["residual_inf"] < 1e-12


def test_naca_zero_lift_analytic_midchord():
    # p=1/2 gives z'=4*m*cos(theta), hence alpha_L0=-2*m.
    assert naca_zero_lift_rad(4, 50, False) == pytest.approx(-.08, abs=1e-12)
    normal = naca_zero_lift_rad(invert=False)
    assert normal < 0
    assert naca_zero_lift_rad() == pytest.approx(-normal, abs=1e-12)
    assert naca_zero_lift_rad(2) == pytest.approx(-normal/2, abs=1e-12)
    assert naca_zero_lift_rad(0) == 0


@pytest.mark.parametrize("kwargs", [
    {"alpha_effective_rad": float("nan")}, {"alpha_effective_rad": float("inf")},
    {"alpha_effective_rad": True}, {"aspect_ratio": 0}, {"aspect_ratio": -1},
    {"aspect_ratio": float("inf")}, {"section_slope": 0},
    {"section_slope": float("nan")}, {"terms": 0}, {"terms": -1},
    {"terms": 2.5}, {"terms": True}, {"planform": "swept"},
    {"alpha_effective_rad": 1e308},
])
def test_invalid_solver_arguments(kwargs):
    with pytest.raises(ValueError):
        solve_lifting_line(**({"alpha_effective_rad": .1} | kwargs))


@pytest.mark.parametrize("kwargs", [
    {"camber_pct": float("nan")}, {"camber_pct": -1},
    {"camber_pos_pct": 0}, {"camber_pos_pct": 100},
    {"camber_pos_pct": float("inf")}, {"invert": 1},
])
def test_invalid_naca_arguments(kwargs):
    with pytest.raises(ValueError):
        naca_zero_lift_rad(**kwargs)
