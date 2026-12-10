"""One-way integral boundary layer on a given edge velocity: Thwaites (laminar) + Head (turbulent).

No feedback on the pressure field. Not valid downstream of separation: past it the shape factor is
held, so drag there is indicative only. Lengths in chords, velocities in U_inf.
"""
from dataclasses import dataclass

import numpy as np
from scipy.interpolate import PchipInterpolator

H_SEP = 2.4  # turbulent separation flag (usual Head range 1.8-2.4)
H_MAX = 2.8


@dataclass
class Layer:
    s: np.ndarray
    x: np.ndarray
    ue: np.ndarray
    theta: np.ndarray
    H: np.ndarray
    cf: np.ndarray
    x_tr: float
    x_sep: float | None  # turbulent separation
    laminar_separation: bool


def _thwaites_H_l(lam):
    lam = np.clip(lam, -0.09, 0.25)
    if lam >= 0:
        return 2.61 - 3.75 * lam + 5.24 * lam**2, 0.22 + 1.57 * lam - 1.8 * lam**2
    return 2.088 + 0.0731 / (0.14 + lam), 0.22 + 1.402 * lam + 0.018 * lam / (0.107 + lam)


def _H1(H):
    return 3.3 + 0.8234 * (H - 1.1) ** -1.287 if H <= 1.6 else 3.3 + 1.5501 * (H - 0.6778) ** -3.064


def _H_from_H1(h1):
    if h1 <= 3.32:
        return H_MAX
    if h1 >= _H1(1.6):
        return 1.1 + (0.8234 / (h1 - 3.3)) ** (1 / 1.287)
    return min(H_MAX, 0.6778 + (1.5501 / (h1 - 3.3)) ** (1 / 3.064))


def march(s, x, ue, re, x_trip=0.1, n=800):
    """s from stagnation, ue >= 0. Transition at x_trip, or at laminar separation if earlier."""
    f, gx = PchipInterpolator(s, ue), PchipInterpolator(s, x)
    df = f.derivative()
    S = s[-1] * np.linspace(0, 1, n) ** 1.5
    le = int(np.argmin(x))
    if x[le] < x_trip < x[-1]:  # put a station exactly on the trip
        S = np.unique(np.r_[S, np.interp(x_trip, x[le:], s[le:])])
        n = len(S)
    U, X, dU = np.maximum(f(S), 1e-6), gx(S), df(S)
    I = np.concatenate([[0], np.cumsum(np.diff(S) * (U[1:] ** 5 + U[:-1] ** 5) / 2)])
    th2 = np.empty(n)
    th2[1:] = 0.45 / re * I[1:] / U[1:] ** 6
    th2[0] = 0.075 / (re * max(dU[0], 1e-6))
    # near stagnation use the exact limit: the quadrature is inaccurate there
    th2[1:4] = np.where(dU[1:4] > 0, 0.075 / (re * np.maximum(dU[1:4], 1e-6)), th2[1:4])
    theta, H, cf = np.sqrt(th2), np.empty(n), np.empty(n)
    lam = th2 * re * dU
    lamsep, k = False, n
    for i in range(n):
        # X decreases from the stagnation point to the LE on one side: trip only once past the LE
        past_le = i > int(np.argmin(X))
        if past_le and X[i] >= x_trip - 1e-4:
            k = i
            break
        if lam[i] < -0.09 and i > 4:
            k, lamsep = i, True
            break
        H[i], l = _thwaites_H_l(lam[i])
        cf[i] = 2 * l / max(re * U[i] * theta[i], 1e-9)
    xtr, xsep = (X[k] if k < n else 1.0), None
    if k < n:
        Hk = 1.4
        y = np.array([theta[k], U[k] * theta[k] * _H1(Hk)])

        def rhs(u, du, th, e):
            th = th if th > 1e-9 else 1e-9
            h1 = e / (u * th)
            h = _H_from_H1(h1)
            c = 0.246 * 10 ** (-0.678 * h) * (re * u * th) ** -0.268
            return c / 2 - (h + 2) * th / u * du, u * 0.0306 * max(h1 - 3.0, 1e-3) ** -0.6169

        M = 2  # RK4 sub-steps per station, edge velocity tabulated at step ends and midpoints
        fine = (S[:-1, None] + np.diff(S)[:, None] * np.arange(2 * M + 1) / (2 * M))
        uf, duf = np.maximum(f(fine), 1e-6).tolist(), df(fine).tolist()
        th, e = float(y[0]), float(y[1])
        for i in range(k, n):
            if i > k:
                d, u_, v_ = (S[i] - S[i - 1]) / M, uf[i - 1], duf[i - 1]
                for j in range(M):
                    q = 2 * j
                    a1, b1 = rhs(u_[q], v_[q], th, e)
                    a2, b2 = rhs(u_[q + 1], v_[q + 1], th + d / 2 * a1, e + d / 2 * b1)
                    a3, b3 = rhs(u_[q + 1], v_[q + 1], th + d / 2 * a2, e + d / 2 * b2)
                    a4, b4 = rhs(u_[q + 2], v_[q + 2], th + d * a3, e + d * b3)
                    th = max(th + d / 6 * (a1 + 2 * a2 + 2 * a3 + a4), 1e-9)
                    e += d / 6 * (b1 + 2 * b2 + 2 * b3 + b4)
            theta[i] = th
            H[i] = _H_from_H1(e / (U[i] * th))
            cf[i] = 0.246 * 10 ** (-0.678 * H[i]) * (re * U[i] * th) ** -0.268
            if xsep is None and H[i] >= H_SEP:
                xsep = float(X[i])
    return Layer(S, X, U, theta, H, cf, float(xtr), xsep, lamsep)


def split(xy, vel):
    """Split a closed contour's signed surface velocity at stagnation. Returns (first, second) sides."""
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    i = int(np.where(np.sign(vel[:-1]) != np.sign(vel[1:]))[0][0])
    t = vel[i] / (vel[i] - vel[i + 1])
    s0, x0 = s[i] + t * (s[i + 1] - s[i]), xy[i, 0] + t * (xy[i + 1, 0] - xy[i, 0])
    a = (np.r_[0, s0 - s[i::-1]], np.r_[x0, xy[i::-1, 0]], np.r_[0, np.abs(vel[i::-1])])
    b = (np.r_[0, s[i + 1:] - s0], np.r_[x0, xy[i + 1:, 0]], np.r_[0, np.abs(vel[i + 1:])])
    return a, b


def _dedupe(side):
    s, x, u = side
    keep = np.r_[True, np.diff(s) > 1e-9]
    return s[keep], x[keep], u[keep]


def analyse(xy, vel, re, x_trip=0.1):
    """Returns (first_side, second_side, cd). cd from Squire-Young at the trailing edge."""
    L = [march(*_dedupe(p), re, x_trip) for p in split(xy, vel)]
    cd = sum(2 * l.theta[-1] * l.ue[-1] ** ((l.H[-1] + 5) / 2) for l in L)
    return L[0], L[1], float(cd)
