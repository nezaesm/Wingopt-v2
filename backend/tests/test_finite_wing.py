"""L0-4 finite-wing regression evidence; no experimental validation claim."""
import math
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from analysis.aero_solver import AeroSolver
from validation.lifting_line import solve_lifting_line

@pytest.mark.parametrize("ar", [3., 6.4, 12.])
@pytest.mark.parametrize("alpha", [-.1, .04])
def test_rectangular_loading_matches_separate_reference(ar, alpha):
    cl, cdi = AeroSolver()._finite_wing(2*math.pi*alpha, ar, 0)
    reference = solve_lifting_line(alpha, aspect_ratio=ar, terms=64)
    assert cl == pytest.approx(reference["CL"], rel=1e-4)
    assert cdi == pytest.approx(reference["CDi"], rel=1e-4)

from analysis import finite_wing
from analysis.aero_metrics import evaluate_design, compare_to_baseline
from config import BASELINE_PARAMS, SOLVER_VERSION, ARTIFACT_NAMESPACE

@pytest.mark.parametrize("ar", [3., 6.4, 12.])
def test_exact_elliptic_solution_and_refinement(ar):
    slope, drag, residual = finite_wing._unit_response(ar, 32, "elliptic")
    exact = 2*math.pi/(1+2/ar)
    assert slope == pytest.approx(exact, rel=1e-12)
    assert drag == pytest.approx(exact**2/(math.pi*ar), rel=1e-12)
    assert residual < 1e-12
    rows = [finite_wing._unit_response(ar, n) for n in (32,64,128)]
    for k in (0,1):
        assert abs(rows[2][k]-rows[1][k]) < abs(rows[1][k]-rows[0][k])
        assert abs(rows[2][k]-rows[1][k])/rows[2][k] < 1e-4


def test_zero_reflection_scaling_and_drag_bound():
    run = finite_wing.rectangular_coefficients
    assert run(0.,6.4) == (0.,0.)
    cl, cd = run(.8,6.4)
    assert run(-.8,6.4) == pytest.approx((-cl,cd))
    assert run(1.6,6.4) == pytest.approx((2*cl,4*cd))
    assert cd >= cl**2/(math.pi*6.4)
    assert 0 < cl < .8


@pytest.mark.parametrize("cl,ar", [(float("nan"),6.4),(float("inf"),6.4),(True,6.4),
                                      (1.,0),(1.,-1),(1.,True),(1.,float("nan")),(1e308,6.4)])
def test_invalid_finite_wing_inputs(cl,ar):
    with pytest.raises(ValueError):
        finite_wing.rectangular_coefficients(cl,ar)


def test_failed_linear_solve_does_not_become_success(monkeypatch):
    from fidelity.level0 import Level0Evaluator
    finite_wing._checked_response.cache_clear()
    def fail(*args):
        raise ValueError("injected linear solve failure")
    monkeypatch.setattr(finite_wing.np.linalg,"solve",fail)
    result = Level0Evaluator().evaluate(BASELINE_PARAMS)
    assert not result.converged and result.trust_label == "failed"
    assert result.downforce_N is None


def test_refinement_failure_rejected(monkeypatch):
    finite_wing._checked_response.cache_clear()
    monkeypatch.setattr(finite_wing,"_unit_response",lambda ar,n: (float(n),1.,0.))
    with pytest.raises(ValueError,match="refinement"):
        finite_wing.rectangular_coefficients(1.,6.4)


def test_residual_failure_rejected(monkeypatch):
    monkeypatch.setattr(finite_wing.np.linalg,"solve",lambda matrix,rhs: rhs*0)
    with pytest.raises(ValueError):
        finite_wing._unit_response(6.4,32)


def test_solver_provenance_and_old_baseline_rejected():
    record = evaluate_design(BASELINE_PARAMS)
    assert record["solver_version"] == SOLVER_VERSION == "L0-4"
    assert ARTIFACT_NAMESPACE.endswith(SOLVER_VERSION)
    assert not record["validated"]
    assert compare_to_baseline(record)["drag_N_vs_baseline_pct"] == pytest.approx(0.)
    for version in ("L0-3",None):
        with pytest.raises(ValueError,match="solver version"):
            compare_to_baseline(record | {"solver_version":version})


@pytest.mark.parametrize("camber", [0.,6.])
@pytest.mark.parametrize("position", [30.,50.])
@pytest.mark.parametrize("thickness", [10.,15.])
@pytest.mark.parametrize("nominal", [-8.,-2.])
def test_case_corners_and_operating_envelope(camber,position,thickness,nominal):
    from validation.lifting_line import naca_zero_lift_rad
    position = position if camber else 40.
    params = BASELINE_PARAMS | {"camber_pct":camber,"camber_pos_pct":position,
                               "thickness_pct":thickness,"aoa_deg":nominal}
    alpha0 = naca_zero_lift_rad(camber,position)
    for speed in (30.,41.67,50.):
        for offset in (-2.,0.,2.):
            angle = nominal+offset
            r = evaluate_design(params,{"velocity_ms":speed,"aoa_deg":angle})
            assert all(math.isfinite(r[k]) for k in ("CL","CD","downforce_N","drag_N"))
            assert r["downforce_N"] == pytest.approx(-r["q_Pa"]*r["reference_area_m2"]*r["CL"])
            assert r["drag_N"] == pytest.approx(r["q_Pa"]*r["reference_area_m2"]*r["CD"])
            if r["stall_flag"]:
                assert not r["converged"]
                continue
            ref = solve_lifting_line(math.radians(angle)-alpha0,terms=64)
            assert r["CL"] == pytest.approx(ref["CL"],rel=1e-4,abs=1e-4)
            assert r["Cd_induced"] == pytest.approx(ref["CDi"],rel=2e-4,abs=1e-6)


@pytest.mark.parametrize("position", [30.,40.])
def test_analysis_section_resolution_converges(position):
    from geometry.naca_generator import generate_naca4
    from validation.lifting_line import naca_zero_lift_rad
    from config import ANALYSIS_N_PANELS
    ref = solve_lifting_line(-naca_zero_lift_rad(6,position),terms=64)
    errors = []
    for n in (150,300,600):
        af = generate_naca4(6,position,10,n_panels=n,invert=True)
        r = AeroSolver().evaluate(af.x_upper,af.y_upper,af.x_lower,af.y_lower,0,6.4,0)
        errors.append(abs(r.Cl_3d-ref["CL"]))
    assert errors[2] < errors[1] < errors[0]
    assert errors[1] < 1.3e-5
    assert ANALYSIS_N_PANELS == 300
