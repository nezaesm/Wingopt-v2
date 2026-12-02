"""CST section geometry: class function sqrt(x)(1-x) times Bernstein polynomials, plus a linear TE term."""
import csv
from math import comb
from pathlib import Path

import numpy as np

BASELINE = Path(__file__).resolve().parents[2] / "data" / "baseline" / "tyrrell026.csv"


def basis(x, n):
    x = np.asarray(x, float)
    cls = np.sqrt(x) * (1 - x)
    return np.stack([cls * comb(n - 1, i) * x**i * (1 - x) ** (n - 1 - i) for i in range(n)], axis=1)


def surface(x, coeffs, y_te):
    x = np.asarray(x, float)
    return basis(x, len(coeffs)) @ np.asarray(coeffs, float) + x * y_te


def fit(x, y, n):
    """Least-squares CST coefficients for one chord-aligned surface. Returns (coeffs, y_te)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    y_te = y[-1]
    coeffs, *_ = np.linalg.lstsq(basis(x, n), y - x * y_te, rcond=None)
    return coeffs, y_te


def load_baseline(path=BASELINE):
    """Return (suction, pressure, incidence_deg), chord-aligned with unit chord."""
    pts = {"suction": [], "pressure": []}
    with open(path) as f:
        for row in csv.DictReader(line for line in f if not line.startswith("#")):
            pts[row["surface"]].append((float(row["x_c"]), float(row["y_c"])))
    s, p = np.array(pts["suction"]), np.array(pts["pressure"])
    te = (s[-1] + p[-1]) / 2
    a, chord = np.arctan2(te[1], te[0]), np.hypot(*te)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) / chord
    s, p = s @ rot, p @ rot
    # the blunt TE leaves the two end points a hair off x=1; CST needs x in [0, 1]
    for c in (s, p):
        c[:, 0] = np.clip(c[:, 0] / c[-1, 0], 0, 1)
    return s, p, float(np.degrees(a))


# --- v3 parameterization: smooth baseline + CST changes ---
BASE_INCIDENCE_DEG = 3.4536
SMOOTHING_RMS = 2e-4
_base_cache = None


def base_splines():
    global _base_cache
    if _base_cache is None:
        from scipy.interpolate import UnivariateSpline

        s, p, _ = load_baseline()
        _base_cache = tuple(
            (UnivariateSpline(np.sqrt(c[:, 0]), c[:, 1], k=5, s=len(c) * SMOOTHING_RMS**2), c[-1, 1])
            for c in (s, p)
        )
    return _base_cache


def section(x, d_suction=(0,) * 5, d_pressure=(0,) * 5):
    """Chord-aligned (y_suction, y_pressure). The smooth base is pinned to the exact LE and TE."""
    x = np.asarray(x, float)
    out = []
    for (f, y_te), d in zip(base_splines(), (d_suction, d_pressure)):
        y0, y1 = float(f(0.0)), float(f(1.0))
        y = f(np.sqrt(x)) - y0 * (1 - x) - (y1 - y_te) * x
        out.append(y + surface(x, d, 0.0))
    return out[0], out[1]


def contour(n=100, d_suction=(0,) * 5, d_pressure=(0,) * 5, incidence_deg=BASE_INCIDENCE_DEG):
    """Closed section, TE -> pressure (upper) -> LE -> suction (lower) -> TE; nose-down-force attitude."""
    x = (1 - np.cos(np.linspace(0, np.pi, n + 1))) / 2
    ys, yp = section(x, d_suction, d_pressure)
    pts = np.vstack([np.c_[x, yp][::-1], np.c_[x, ys][1:]])
    a = np.radians(incidence_deg)
    return pts @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])


def inflections(d_suction=(0,) * 5, d_pressure=(0,) * 5):
    x = np.linspace(0.03, 0.98, 1500)
    out = []
    for y in section(x, d_suction, d_pressure):
        d2 = np.gradient(np.gradient(y, x), x)[5:-5]
        sg = np.sign(d2[np.abs(d2) > 0.05])
        out.append(int((np.diff(sg) != 0).sum()))
    return tuple(out)
