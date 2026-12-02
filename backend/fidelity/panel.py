"""L0 inviscid solver: linear-vorticity streamfunction panel method, optional mirror-image ground at y=0.

Closed contour ordered TE -> upper -> LE -> lower -> TE (open blunt TE allowed). A blunt TE is
closed by a source/vortex panel whose strength follows from the adjacent vorticity (as in XFOIL).
"""
from dataclasses import dataclass

import numpy as np

_G, _W = np.polynomial.legendre.leggauss(12)


@dataclass
class PanelResult:
    xy: np.ndarray
    cp: np.ndarray
    cl: float          # positive up, from pressure
    cd: float          # inviscid, should be ~0
    cl_circulation: float  # 2 * Gamma (equals cl in free air only)
    gamma: np.ndarray


def _vortex_influence(pts, nodes):
    """psi at pts per unit nodal vorticity on an open polyline."""
    a, b = nodes[:-1], nodes[1:]
    d = b - a
    L = np.hypot(d[:, 0], d[:, 1])
    t = d / L[:, None]
    r = pts[:, None, :] - a[None]
    x = (r * t).sum(-1)
    y = np.abs(r[..., 0] * t[:, 1] - r[..., 1] * t[:, 0])
    x2 = x - L

    def ulog(u):
        q = u * u + y * y
        lg = np.log(np.where(q > 1e-24, q, 1.0))
        return 0.5 * u * lg - u + y * np.arctan2(u, y + 1e-300), 0.25 * q * (lg - 1)

    f1, g1 = ulog(x)
    f2, g2 = ulog(x2)
    i0 = f1 - f2
    i1 = x * i0 - (g1 - g2)
    m = np.zeros((len(pts), len(nodes)))
    m[:, :-1] += (i0 - i1 / L) / (2 * np.pi)
    m[:, 1:] += (i1 / L) / (2 * np.pi)
    return m


def _te_influence(pts, p0, p1):
    """psi at pts per unit constant source and unit constant vorticity on the TE panel p0->p1."""
    s = p0 + (p1 - p0) * ((_G + 1) / 2)[:, None]
    w = _W / 2 * np.hypot(*(p1 - p0))
    dx = pts[:, None, 0] - s[None, :, 0]
    dy = pts[:, None, 1] - s[None, :, 1]
    src = np.arctan2(-dy, -dx) @ w / (2 * np.pi)  # branch cut runs downstream
    vor = _vortex_influence(pts, np.vstack([p0, p1])).sum(1)
    return src, vor


def solve(contour, alpha_deg=0.0, ground=False):
    n = len(contour)
    xy = np.asarray(contour, float)
    a = np.radians(alpha_deg)
    if ground and abs(alpha_deg) > 1e-12:
        raise ValueError("rotate the geometry, not the stream, in ground effect")
    if ground and xy[:, 1].min() <= 0:
        raise ValueError("section touches the ground")
    mirror = xy * [1, -1]

    te = xy[0] - xy[-1]
    gap = np.hypot(*te)
    A = _vortex_influence(xy, xy)
    if ground:
        A -= _vortex_influence(mirror, xy)
    if gap > 1e-9:
        src, vor = _te_influence(xy, xy[-1], xy[0])
        if ground:
            s2, v2 = _te_influence(mirror, xy[-1], xy[0])
            src, vor = src - s2, vor - v2
        e1 = xy[0] - xy[1]
        e2 = xy[-1] - xy[-2]
        bis = e1 / np.hypot(*e1) + e2 / np.hypot(*e2)
        bis /= np.hypot(*bis)
        th = te / gap
        cross, dot = bis[0] * th[1] - bis[1] * th[0], bis @ th
        # gamma = clockwise vorticity: +U on the upper side, -U on the lower side
        g0, g1 = A[:, 0].copy(), A[:, -1].copy()
        A[:, 0] = g0 + 0.5 * (cross * src - dot * vor)
        A[:, -1] = g1 - 0.5 * (cross * src - dot * vor)
    M = np.zeros((n + 1, n + 1))
    M[:n, :n] = A
    M[:n, n] = -1
    M[n, 0] = M[n, n - 1] = 1
    rhs = np.r_[-(xy[:, 1] * np.cos(a) - xy[:, 0] * np.sin(a)), 0.0]
    if gap <= 1e-9:  # coincident TE nodes: replace the duplicate row by smooth TE extrapolation
        M[n - 1] = 0
        M[n - 1, [0, 1, 2]] = [1, -2, 1]
        M[n - 1, [n - 1, n - 2, n - 3]] = [-1, 2, -1]
        rhs[n - 1] = 0
    g = np.linalg.solve(M, rhs)[:n]
    cp = 1 - g**2

    # pressure force, including the blunt base at the mean TE pressure
    cl_xy = np.vstack([xy, xy[0]])
    cpc = np.r_[cp, cp[0]]
    d = np.diff(cl_xy, axis=0)
    cm = (cpc[1:] + cpc[:-1]) / 2
    # contour runs counter-clockwise (upper surface first), outward normal = (dy, -dx)
    fx, fy = -(cm * d[:, 1]).sum(), (cm * d[:, 0]).sum()
    chord = np.hypot(*((xy[0] + xy[-1]) / 2 - xy[np.argmin(xy[:, 0])]))
    seg = np.hypot(*np.diff(xy, axis=0).T)
    circ = ((g[1:] + g[:-1]) / 2 * seg).sum()
    if gap > 1e-9:
        circ -= 0.5 * (g[0] - g[-1]) * dot * gap
    return PanelResult(xy, cp, (fy * np.cos(a) - fx * np.sin(a)) / chord,
                       (fx * np.cos(a) + fy * np.sin(a)) / chord, 2 * circ / chord, g)
