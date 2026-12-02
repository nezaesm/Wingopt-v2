"""VLM-1: linearized, inviscid rectangular camber-surface horseshoe lattice.

Normals encode inverted NACA mean-line slope; incidence enters RHS once.
Planar bound filaments and analytical semi-infinite x wakes implement the
small-disturbance approximation. No viscous drag, thickness or stall model.
See docs/vlm_verification.md for equations, evidence and limitations.
"""
from functools import lru_cache
import math
import numpy as np
from scipy.linalg import lu_factor, lu_solve
from threadpoolctl import threadpool_limits
from engineering_case import normalize_inputs, references
from config import REFERENCE_CHORD, REFERENCE_SPAN

SOLVER_VERSION = "VLM-1"


def prepare_request(data):
    return normalize_inputs(data)


def _horseshoe_w(x, y, xb, ya, yb):
    """Unit-circulation z velocity; bound filament points from ya to yb."""
    dx, a, b = x-xb, y-ya, y-yb
    ra, rb = np.hypot(dx, a), np.hypot(dx, b)
    bound = -(a/ra-b/rb)/dx
    wake = (1+dx/rb)/b - (1+dx/ra)/a
    return (bound+wake)/(4*np.pi)


def _wake_w(y, edges, gamma):
    """Half Trefftz-plane downwash (the lifting-plane equivalent)."""
    return ((1/(y[:, None]-edges[None, 1:])
             -1/(y[:, None]-edges[None, :-1])) @ gamma)/(4*np.pi)


@lru_cache(maxsize=6)
def _lattice(nc, ns, chord, span):
    xe = chord*(1-np.cos(np.linspace(0, np.pi, nc+1)))/2
    ye = -span*np.cos(np.linspace(0, np.pi, ns+1))/2
    xc = xe[:-1]+.75*np.diff(xe)
    xb = xe[:-1]+.25*np.diff(xe)
    yc = (ye[:-1]+ye[1:])/2
    xx, yy = np.meshgrid(xc, yc, indexing="ij")
    bx, ay = np.meshgrid(xb, ye[:-1], indexing="ij")
    by = np.tile(ye[1:], nc)
    matrix = _horseshoe_w(xx.ravel()[:, None], yy.ravel()[:, None],
                         bx.ravel()[None, :], ay.ravel()[None, :], by[None, :])
    factor = lu_factor(matrix)
    return xe, ye, xx, yy, matrix, factor


def _solve(camber, position, alpha, nc=12, ns=48, chord=.25, span=1.6):
    """Unit-speed solution; geometry generalized privately for analytic tests."""
    xe, ye, xx, yy, matrix, factor = _lattice(nc, ns, chord, span)
    x = xx.ravel()/chord
    m, p = camber/100, position/100
    slope = -np.where(x < p, 2*m*(p-x)/p**2, 2*m*(p-x)/(1-p)**2)
    rhs = slope-math.radians(alpha)
    gamma = lu_solve(factor, rhs)
    residual = float(np.max(np.abs(matrix@gamma-rhs))/max(1., np.max(np.abs(rhs))))
    strip = gamma.reshape(nc, ns).sum(axis=0)
    dy = np.diff(ye)
    w = _wake_w(yy[0], ye, strip)
    cl_strip, cdi_strip = 2*strip/chord, -2*strip*w/chord
    cl = float(np.dot(cl_strip, dy)/span)
    cdi = float(np.dot(cdi_strip, dy)/span)
    if not np.all(np.isfinite(gamma)) or not all(map(math.isfinite, (cl, cdi, residual))):
        raise ValueError("VLM returned nonfinite output")
    if residual > 1e-10 or cdi < -1e-12:
        raise ValueError("VLM residual/induced-drag check failed")
    return dict(CL=cl, CD_induced=cdi, residual=residual, strip=strip,
                cl_strip=cl_strip, cdi_strip=cdi_strip, xx=xx, yy=yy,
                delta_cp=2*gamma.reshape(nc, ns)/np.diff(xe)[:, None])


def evaluate_vlm(params):
    p = prepare_request(params)
    with threadpool_limits(limits=1, user_api="blas"):
        args = (p["camber_pct"], p["camber_pos_pct"], p["aoa_deg"])
        coarse = _solve(*args, nc=8, ns=32)
        fine = _solve(*args, nc=16, ns=64)
    # Absolute floors keep the zero-lift neighborhood well-defined.
    changes = {k: abs(fine[k]-coarse[k]) for k in ("CL", "CD_induced")}
    if changes["CL"] > max(.003, .03*abs(fine["CL"])) or changes["CD_induced"] > max(.0001, .06*abs(fine["CD_induced"])):
        raise ValueError("VLM mesh refinement failed; no result available")
    refs = references(p)
    qS = refs["q_Pa"]*refs["reference_area_m2"]
    return {
        "CL": fine["CL"], "CD_induced": fine["CD_induced"],
        "downforce_N": -qS*fine["CL"], "induced_drag_N": qS*fine["CD_induced"],
        "converged": True, "validated": False, "method": "VLM",
        "solver_version": SOLVER_VERSION, "drag_kind": "induced_only",
        "total_drag_available": False, "references": refs,
        "n_panels": 16*64,
        "diagnostics": {"relative_residual": fine["residual"], "mesh_change": changes,
                        "coarse_mesh": [8, 32], "fine_mesh": [16, 64]},
        "spanwise": {"eta": (2*fine["yy"][0]/REFERENCE_SPAN).tolist(),
                     "cl_strip": fine["cl_strip"].tolist(),
                     "cdi_strip": fine["cdi_strip"].tolist(),
                     "gamma": (p["velocity_ms"]*fine["strip"]).tolist(),
                     "chord": [REFERENCE_CHORD]*64},
        "pressure": {"cp": fine["delta_cp"].ravel().tolist(),
                     "kind": "linearized_pressure_jump",
                     "panel_x": fine["xx"].ravel().tolist(),
                     "panel_y": fine["yy"].ravel().tolist()},
        "warnings": ["Inviscid small-disturbance VLM; induced drag only, not total drag.",
                     "Thickness, separation/stall and viscous effects are not modeled.",
                     "Numerically checked; no independent physical validation."],
    }
