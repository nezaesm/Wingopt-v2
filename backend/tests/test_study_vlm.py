"""Independent analytic checks and numerical consistency; not physical validation."""
import math
import sys
from pathlib import Path
import numpy as np
import pytest
from threadpoolctl import threadpool_limits
sys.path.insert(0, str(Path(__file__).parent.parent))
from analysis import study_vlm as vlm
from engineering_case import CaseInputError


@pytest.fixture(autouse=True)
def one_blas_thread():
    with threadpool_limits(limits=1, user_api="blas"):
        yield


def test_horseshoe_matches_independent_numerical_biot_savart():
    # Numerical line integration rather than the analytical kernel used by VLM.
    point = np.array([.3, .17, 0.])
    velocity = np.zeros(3)
    for a, b in [(np.array([100., -.8, 0]), np.array([0., -.8, 0])),
                 (np.array([0., -.8, 0]), np.array([0., .8, 0])),
                 (np.array([0., .8, 0]), np.array([100., .8, 0]))]:
        steps = 100000
        dl = (b-a)/steps
        r = point-(a+(np.arange(steps)[:, None]+.5)*dl)
        velocity += np.sum(np.cross(dl, r)/np.linalg.norm(r, axis=1)[:, None]**3, axis=0)/(4*np.pi)
    assert vlm._horseshoe_w(.3, .17, 0., -.8, .8) == pytest.approx(velocity[2], rel=3e-5)


def test_elliptic_wake_matches_exact_induced_drag():
    # Prescribed elliptic circulation gives w=-Gamma0/(2b), e=1.
    span, chord, gamma0, n = 1.6, .25, .1, 2048
    edges = -span*np.cos(np.linspace(0, np.pi, n+1))/2
    y = (edges[:-1]+edges[1:])/2
    gamma = gamma0*np.sqrt(1-(2*y/span)**2)
    w = vlm._wake_w(y, edges, gamma)
    cl = 2*np.dot(gamma, np.diff(edges))/(span*chord)
    cd = -2*np.dot(gamma*w, np.diff(edges))/(span*chord)
    assert w[n//2] == pytest.approx(-gamma0/(2*span), rel=.002)
    assert cd == pytest.approx(cl**2/(np.pi*span/chord), rel=.002)


def test_infinite_span_thin_airfoil_slope():
    # At AR=1000 the central strip tends to the exact 2*pi/rad 2D slope.
    r = vlm._solve(0, 40, 1, nc=16, ns=32, chord=1., span=1000.)
    assert r["cl_strip"][16]/math.radians(1) == pytest.approx(2*np.pi, rel=.002)


def test_zero_reflection_quadratic_drag_and_symmetry():
    zero = vlm._solve(0, 40, 0)
    assert zero["CL"] == zero["CD_induced"] == 0
    a, b = vlm._solve(0, 40, 2), vlm._solve(0, 40, -4)
    assert b["CL"] == pytest.approx(-2*a["CL"], rel=1e-12)
    assert b["CD_induced"] == pytest.approx(4*a["CD_induced"], rel=1e-12)
    np.testing.assert_allclose(a["strip"], a["strip"][::-1], atol=1e-13)
    assert a["CD_induced"] >= a["CL"]**2/(np.pi*6.4)*.97


def test_separate_lifting_line_is_consistent_not_identical():
    from validation.lifting_line import solve_lifting_line
    r = vlm._solve(0, 40, 2, nc=16, ns=64)
    reference = solve_lifting_line(math.radians(2), aspect_ratio=6.4, terms=64)
    # Different finite-chord lifting-surface theory: 10% screening, not equality.
    assert r["CL"] == pytest.approx(reference["CL"], rel=.10)
    # Drag scales with CL squared: compare wake efficiency at matched load.
    # Fixed-alpha CDi differs 15.28%; retained in docs/vlm_verification.md.
    matched = solve_lifting_line(math.radians(2)*r["CL"]/reference["CL"],
                                 aspect_ratio=6.4, terms=64)
    assert r["CD_induced"] == pytest.approx(matched["CDi"], rel=.10)


@pytest.mark.parametrize("camber", [0., 6.])
@pytest.mark.parametrize("position", [30., 50.])
@pytest.mark.parametrize("alpha", [-10., 0.])
def test_envelope_has_finite_refined_result(camber, position, alpha):
    r = vlm.evaluate_vlm(dict(camber_pct=camber, camber_pos_pct=position, aoa_deg=alpha))
    assert r["converged"] and not r["validated"]
    assert r["CD_induced"] >= 0
    assert r["diagnostics"]["relative_residual"] < 1e-10


def test_baseline_refinement_force_units_and_provenance():
    rows = [vlm._solve(4, 40, -5, nc=n, ns=4*n) for n in (8, 16, 24)]
    for key in ("CL", "CD_induced"):
        assert abs(rows[2][key]-rows[1][key])/abs(rows[2][key]) < .015
    r = vlm.evaluate_vlm({})
    fast = vlm.evaluate_vlm({"velocity_ms": 50})
    assert r["CL"] < 0 and r["downforce_N"] > 0
    assert fast["CL"] == r["CL"]
    assert fast["downforce_N"]/r["downforce_N"] == pytest.approx((50/41.67)**2)
    assert r["solver_version"] == "VLM-1"
    assert not r["total_drag_available"] and r["drag_kind"] == "induced_only"
    assert "CD" not in r and "drag_N" not in r
    assert r["pressure"]["kind"] == "linearized_pressure_jump"
    assert vlm.evaluate_vlm({"thickness_pct": 15})["CL"] == r["CL"]


@pytest.mark.parametrize("params", [{"ride_height_pct": 5}, {"flap_angle_deg": 1},
                                    {"span_m": 2}, {"camber_pct": float("nan")}])
def test_extensions_rejected(params):
    with pytest.raises(CaseInputError):
        vlm.evaluate_vlm(params)


def test_refinement_failure_is_not_success(monkeypatch):
    original = vlm._solve
    def inconsistent(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs.get("nc") == 16:
            result["CL"] *= 2
        return result
    monkeypatch.setattr(vlm, "_solve", inconsistent)
    with pytest.raises(ValueError, match="refinement"):
        vlm.evaluate_vlm({})


def test_bad_linear_solve_is_not_success(monkeypatch):
    monkeypatch.setattr(vlm, "lu_solve", lambda factor, rhs: np.zeros_like(rhs))
    with pytest.raises(ValueError, match="residual"):
        vlm.evaluate_vlm({})
