"""Viscous-inviscid coupling for L0 by surface transpiration (no calibrated coefficients).

Sources sigma = d(ue*delta_star)/ds on the fixed section represent displacement; the wake mass
defect is held at its TE value (no wake model). Solved by Newton on a smooth spline representation of the mass defect.
Not valid once separation is extensive.
"""
from dataclasses import dataclass

import numpy as np

from .boundary_layer import _dedupe, march, split
from .panel import _te_influence, _vortex_influence

_G, _W = np.polynomial.legendre.leggauss(6)


@dataclass
class CoupledResult:
    cl: float
    cd: float
    converged: bool
    iterations: int
    cp: np.ndarray
    x_sep: float | None   # second side (suction side of the inverted wing)
    cl_history: list
    cl_spread: float      # final relative residual


def _force(xy, cp, alpha):
    p, c = np.vstack([xy, xy[0]]), np.r_[cp, cp[0]]
    d, m = np.diff(p, axis=0), (c[1:] + c[:-1]) / 2
    a = np.radians(alpha)
    chord = np.hypot(*((xy[0] + xy[-1]) / 2 - xy[np.argmin(xy[:, 0])]))
    return ((m * d[:, 0]).sum() * np.cos(a) + (m * d[:, 1]).sum() * np.sin(a)) / chord


def _source_influence(pts, xy, cut_up=False):
    """psi at pts per unit source strength on each panel. The branch cut leaves the body along the
    outward normal (or straight up, for mirrored points below the body)."""
    a, b = xy[:-1], xy[1:]
    d = b - a
    L = np.hypot(*d.T)
    t = d / L[:, None]
    inward = np.c_[-t[:, 1], t[:, 0]]
    if cut_up:
        inward = np.tile([0.0, -1.0], (len(L), 1))
    out = np.zeros((len(pts), len(L)))
    for g, w in zip(_G, _W):
        r = pts[:, None] - (a + d * (g + 1) / 2)[None]
        c = (r * inward).sum(-1)
        s = inward[:, 0] * r[..., 1] - inward[:, 1] * r[..., 0]
        out += w / 2 * L * np.arctan2(s, c) / (2 * np.pi)
    return out


class System:
    """gamma = g0 + D @ m : surface velocity as a linear function of nodal mass defect."""

    def __init__(self, xy, alpha=0.0, ground=False):
        n, a = len(xy), np.radians(alpha)
        mirror = xy * [1, -1]
        A, B = _vortex_influence(xy, xy), _source_influence(xy, xy)
        src, vor = _te_influence(xy, xy[-1], xy[0])
        if ground:
            A -= _vortex_influence(mirror, xy)
            B -= _source_influence(mirror, xy, cut_up=True)
            s2, v2 = _te_influence(mirror, xy[-1], xy[0])
            src, vor = src - s2, vor - v2
        te = xy[0] - xy[-1]
        gap = np.hypot(*te)
        e1, e2 = xy[0] - xy[1], xy[-1] - xy[-2]
        bis = e1 / np.hypot(*e1) + e2 / np.hypot(*e2)
        bis /= np.hypot(*bis)
        th = te / gap
        cross, dot = bis[0] * th[1] - bis[1] * th[0], bis @ th
        q = 0.5 * (cross * src - dot * vor)
        A[:, 0] += q
        A[:, -1] -= q
        M = np.zeros((n + 1, n + 1))
        M[:n, :n], M[:n, n], M[n, 0], M[n, n - 1] = A, -1, 1, 1
        rhs = np.r_[-(xy[:, 1] * np.cos(a) - xy[:, 0] * np.sin(a)), 0.0]
        inv = np.linalg.inv(M)
        self.g0 = (inv @ rhs)[:n]
        self.Dsig = -(inv @ np.vstack([B, np.zeros(n - 1)]))[:n]
        self.L = np.hypot(*np.diff(xy, axis=0).T)

    def velocity(self, m, stag):
        sig = np.diff(m) / self.L
        sig[:stag] *= -1  # first side flows against the contour direction
        sig[stag] = 0.0
        return self.g0 + self.Dsig @ sig


def _layer(xy, vel, re, x_trip, n):
    i = int(np.where(np.sign(vel[:-1]) != np.sign(vel[1:]))[0][0])
    layers, m = [], np.zeros(len(xy))
    for k, side in enumerate(split(xy, vel)):
        s, x, u = _dedupe(side)
        layer = march(s, x, u, re, x_trip, n)
        layers.append(layer)
        v = np.interp(s[1:], layer.s, layer.theta * layer.H * layer.ue)
        if k == 0:
            m[i::-1] = v
        else:
            m[i + 1:] = v
    cd = sum(2 * l.theta[-1] * l.ue[-1] ** ((l.H[-1] + 5) / 2) for l in layers)
    return m, i, float(cd), layers


KNOTS = np.array([0.0, 0.06, 0.12, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 1.0])  # fraction of side length


def _basis(frac):
    """Cubic B-spline basis, first function dropped so m(0)=0."""
    from scipy.interpolate import BSpline

    k = 3
    kn = np.r_[[0.0] * k, KNOTS, [1.0] * k]
    return BSpline.design_matrix(np.clip(frac, 0, 1), kn, k).toarray()[:, 1:]


def solve_coupled(xy, re, alpha=0.0, ground=False, x_trip=0.1, tol=2e-3, max_iter=25, n_bl=800, start=0.5):
    """Newton on spline coefficients of the mass defect (12 per side), finite-difference Jacobian.

    The stagnation panel is frozen within a Newton step. tol is relative to the TE mass defect.
    start scales the uncoupled mass defect used as the initial guess.
    """
    xy = np.asarray(xy, float)
    sys_, hist = System(xy, alpha, ground), []
    arc = np.r_[0, np.cumsum(sys_.L)]

    def basis_for(i):
        f1 = (arc[i] - arc[: i + 1]) / arc[i]
        f2 = (arc[i + 1:] - arc[i + 1]) / (arc[-1] - arc[i + 1])
        B1, B2 = _basis(f1), _basis(f2)
        nb = B1.shape[1]
        B = np.zeros((len(xy), 2 * nb))
        B[: i + 1, :nb], B[i + 1:, nb:] = B1, B2
        return B, np.linalg.pinv(B)

    def evaluate(c, i, B, Pinv):
        vel = sys_.velocity(B @ c, i)
        mn, i2, cd, layers = _layer(xy, vel, re, x_trip, n_bl)
        return Pinv @ mn - c, vel, i2, cd, layers

    vel = sys_.g0
    try:
        mn, i, cd, layers = _layer(xy, vel, re, x_trip, n_bl)
        B, Pinv = basis_for(i)
        c = start * (Pinv @ mn)
        r, vel, i2, cd, layers = evaluate(c, i, B, Pinv)
    except (IndexError, ValueError):
        return CoupledResult(np.nan, np.nan, False, 0, None, None, hist, np.nan)

    def out(ok, it):
        return CoupledResult(hist[-1] if hist else np.nan, cd, ok, it, 1 - vel**2, layers[1].x_sep, hist,
                             float(np.abs(r).max() / max(np.abs(c).max(), 1e-9)))

    for it in range(1, max_iter + 1):
        hist.append(_force(xy, 1 - vel**2, alpha))
        scale = max(np.abs(c).max(), 1e-6)
        if np.abs(r).max() < tol * scale:
            return out(True, it)
        J = np.empty((len(c), len(c)))
        h = 1e-3 * scale
        try:
            for k in range(len(c)):
                cp_ = c.copy()
                cp_[k] += h
                J[:, k] = (evaluate(cp_, i, B, Pinv)[0] - r) / h
            step = np.linalg.lstsq(J, -r, rcond=1e-6)[0]
        except (IndexError, ValueError, np.linalg.LinAlgError):
            return out(False, it)
        lam, best = 1.0, None
        for _ in range(7):
            try:
                e = evaluate(c + lam * step, i, B, Pinv)
                if np.isfinite(e[0]).all() and np.linalg.norm(e[0]) < (1 - 1e-3 * lam) * np.linalg.norm(r):
                    best = e
                    break
            except (IndexError, ValueError):
                pass
            lam /= 2
        if best is None:
            return out(False, it)
        c = c + lam * step
        r, vel, i2, cd, layers = best
        if i2 != i:  # stagnation moved to another panel: re-express m and continue
            if not 0 < i2 < len(xy) - 2:  # at the trailing edge: no valid split of the two layers
                return out(False, it)
            m_old, i = B @ c, i2
            B, Pinv = basis_for(i)
            c = Pinv @ m_old
            try:
                r, vel, i2, cd, layers = evaluate(c, i, B, Pinv)
            except (IndexError, ValueError):
                return out(False, it)
    return out(False, max_iter)
