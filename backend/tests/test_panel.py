import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity.panel import solve
from geometry.cst import contour, inflections


def karman_trefftz(n, alpha, eps=0.08, kap=0.08, tau=np.radians(10)):
    """Exact section, lift (on the LE-TE chord used by solve) and Cp."""
    k = 2 - tau / np.pi
    mu = -eps + 1j * kap
    R = abs(1 - mu)
    b = np.arcsin(kap / R)
    z = mu + R * np.exp(1j * (np.linspace(0, 2 * np.pi, 2 * n + 1) - b))
    w = k * ((z + 1) ** k + (z - 1) ** k) / ((z + 1) ** k - (z - 1) ** k)
    w[0] = w[-1] = k
    a = np.radians(alpha)
    G = 4 * np.pi * R * np.sin(a + b)
    V = np.exp(-1j * a) - R**2 * np.exp(1j * a) / (z - mu) ** 2 + 1j * G / (2 * np.pi * (z - mu))
    with np.errstate(all="ignore"):
        dw = 4 * k * k * (z**2 - 1) ** (k - 1) / ((z + 1) ** k - (z - 1) ** k) ** 2
        cp = 1 - abs(V / dw) ** 2
    return np.c_[w.real, w.imag], 2 * G / abs(w[0] - w[np.argmin(w.real)]), cp


@pytest.mark.parametrize("alpha", [0, 4, 8])
def test_exact_karman_trefftz(alpha):
    xy, cl, cp = karman_trefftz(100, alpha)
    r = solve(xy, alpha)
    assert abs(r.cl / cl - 1) < 0.002
    assert np.sqrt(((r.cp - cp)[3:-3] ** 2).mean()) < 0.01
    assert abs(r.cd) < 0.001


def test_ground_far_limit_and_monotonic_rise():
    c = contour(100)
    free = solve(c).cl

    def at(h):
        d = c.copy()
        d[:, 1] += h - d[:, 1].min()
        return solve(d, ground=True).cl

    assert abs(at(50) / free - 1) < 0.005
    cl = [-at(h) for h in (0.671, 0.448, 0.224, 0.134)]
    assert all(np.diff(cl) > 0)


def test_baseline_meets_curvature_rule():
    assert inflections() == (0, 1)


XFOIL = Path(__file__).parent / "data" / "xfoil_inviscid.csv"


def _xfoil_cases():
    cases = {}
    for line in XFOIL.read_text().splitlines():
        if line and not line.startswith("#"):
            k, a, *v = line.split(",")
            cases.setdefault((k, float(a)), []).append([float(t) for t in v])
    return [(k, a, np.array(v)) for (k, a), v in cases.items()]


@pytest.mark.parametrize("name,alpha,d", _xfoil_cases(), ids=lambda v: str(v) if not isinstance(v, np.ndarray) else "")
def test_matches_xfoil_inviscid(name, alpha, d):
    """Sharp (NACA) and blunt (Tyrrell) TE; roadmap target is 2 % on lift."""
    r = solve(d[:, :2], alpha)
    assert np.sqrt(((r.cp - d[:, 2]) ** 2).mean()) < 0.002
    xy = np.vstack([d[:, :2], d[0, :2]])
    cp = np.r_[d[:, 2], d[0, 2]]
    cm, dd, a = (cp[1:] + cp[:-1]) / 2, np.diff(xy, axis=0), np.radians(alpha)
    cl = (cm * dd[:, 0]).sum() * np.cos(a) + (cm * dd[:, 1]).sum() * np.sin(a)
    assert abs(r.cl - cl) < 0.002


@pytest.mark.parametrize("gap", [1.0, 0.3, 0.1])
@pytest.mark.parametrize("circ", [0.0, -3.0])
def test_ground_image_exact_cylinder(gap, circ):
    """Cylinder with circulation near a wall: doublet image series + limiting-point vortices."""
    from fidelity.panel import _vortex_influence

    n, a = 240, 0.5
    H = a + gap
    th = np.linspace(0, 2 * np.pi, n + 1)
    xy = np.c_[a * np.cos(th), H + a * np.sin(th)]
    xy[-1] = xy[0]
    u = xy[:-1]
    A = _vortex_influence(u, xy) - _vortex_influence(u * [1, -1], xy)
    A[:, 0] += A[:, -1]
    M = np.zeros((n + 1, n + 1))
    M[:n, :n], M[:n, n] = A[:, :-1], -1
    M[n, :n] = np.hypot(*np.diff(xy, axis=0).T)
    g = np.linalg.solve(M, np.r_[-u[:, 1], circ])[:n]

    z = u[:, 0] + 1j * u[:, 1]
    W, s, m = np.ones_like(z), H, a * a
    for _ in range(200):
        W = W - m / (z - 1j * s) ** 2 - m / (z + 1j * s) ** 2
        d = H + s
        m, s = m * a * a / d**2, H - a * a / d
    c = np.sqrt(H * H - a * a)
    W = W + 1j * circ / (2 * np.pi) * (1 / (z - 1j * c) - 1 / (z + 1j * c))
    exact = 1 - abs(W) ** 2
    assert np.sqrt((((1 - g**2) - exact) ** 2).mean()) < 0.001 * np.ptp(exact)


@pytest.mark.parametrize("h", [0.448, 0.134, 0.09])
def test_wing_and_ground_forces_balance(h):
    """Newton's third law on the blunt-TE Tyrrell. Not sensitive to the TE panel's image; see next test."""
    from fidelity.panel import _te_influence, _vortex_influence

    c = contour(140)
    c[:, 1] += h - c[:, 1].min()
    r = solve(c, ground=True)
    g = r.gamma
    te = c[0] - c[-1]
    gap = np.hypot(*te)
    e1, e2 = c[0] - c[1], c[-1] - c[-2]
    b = e1 / np.hypot(*e1) + e2 / np.hypot(*e2)
    b /= np.hypot(*b)
    t = te / gap
    cross, dot = b[0] * t[1] - b[1] * t[0], b @ t

    def psi(p):
        s, v = _te_influence(p, c[-1], c[0])
        return _vortex_influence(p, c) @ g + 0.5 * (g[0] - g[-1]) * (cross * s - dot * v)

    R, eps = 40, 1e-3
    x = np.unique(np.r_[np.linspace(-2, 3, 2001), -np.geomspace(2, R, 600), np.geomspace(3, R, 600)])
    p = np.c_[x, np.full_like(x, eps)]
    u = 1 + (psi(p) - psi(p * [1, -1])) / eps
    cp = 1 - u**2
    ground = np.trapezoid(cp, x) + R * (cp[0] + cp[-1])
    assert abs(ground / r.cl - 1) < 0.005


@pytest.mark.parametrize("h", [0.448, 0.134, 0.09])
def test_te_image_matches_explicit_mirrored_body(h):
    """Image TE panel must equal a physically mirrored one: equal source, opposite vorticity."""
    from fidelity.panel import _te_influence, _vortex_influence

    c = contour(70)
    c[:, 1] += h - c[:, 1].min()
    r = solve(c, ground=True)
    g, m = r.gamma, c * [1, -1]
    te = c[0] - c[-1]
    gap = np.hypot(*te)
    e1, e2 = c[0] - c[1], c[-1] - c[-2]
    b = e1 / np.hypot(*e1) + e2 / np.hypot(*e2)
    b /= np.hypot(*b)
    t = te / gap
    cross, dot = b[0] * t[1] - b[1] * t[0], b @ t
    k = 0.5 * (g[0] - g[-1])
    s, v = _te_influence(c, c[-1], c[0])
    sm, vm = _te_influence(c, m[-1], m[0])  # real source/vortex panel at the mirrored location
    psi = c[:, 1] + _vortex_influence(c, c) @ g - _vortex_influence(c, m) @ g
    psi = psi + k * (cross * (s + sm) - dot * (v - vm))
    assert np.ptp(psi) < 1e-9
