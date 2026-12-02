"""Linear lifting-line response for an untwisted rectangular wing.

Full-span collocation includes even and odd Fourier modes; validation uses a
separate half-span odd-mode implementation. Both solve the same inviscid theory.
MIT Unified Engineering, Spring 2008, f08 equations 1-3 and f09 pages 1-3.
No experimental, viscous, stall or total-drag accuracy is implied.
"""
from functools import lru_cache
import math
import numbers
import numpy as np


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be positive and finite")
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be positive and finite")
    return value


def _unit_response(aspect_ratio, stations, planform="rectangular"):
    """Unit effective incidence; elliptic chord is for analytical tests only."""
    ar = _positive(aspect_ratio, "aspect_ratio")
    if isinstance(stations, bool) or not isinstance(stations, numbers.Integral) or stations < 2:
        raise ValueError("stations must be an integer >= 2")
    if planform not in ("rectangular", "elliptic"):
        raise ValueError("unsupported planform")
    theta = np.pi * np.arange(1, stations+1) / (stations+1)
    n = np.arange(1, stations+1)
    chord_b = np.full(stations, 1/ar) if planform == "rectangular" else 4*np.sin(theta)/(np.pi*ar)
    # Gamma/(2*b*V) = sum A_n sin(n*theta), a0 = 2*pi.
    # Multiply boundary condition by sin(theta), avoiding tip division.
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        matrix = np.sin(np.outer(theta, n)) * (2*np.sin(theta[:, None])/(np.pi*chord_b[:, None]) + n)
    rhs = np.sin(theta)
    if not np.all(np.isfinite(matrix)):
        raise ValueError("nonfinite lifting-line matrix")
    coefficients = np.linalg.solve(matrix, rhs)
    residual = float(np.max(np.abs(matrix @ coefficients - rhs)))
    lift_slope = float(np.pi*ar*coefficients[0])
    drag_factor = float(np.pi*ar*np.dot(n, coefficients**2))
    if not all(math.isfinite(x) for x in (lift_slope, drag_factor, residual)) or lift_slope <= 0 or drag_factor <= 0:
        raise ValueError("invalid lifting-line response")
    if residual > 1e-10:
        raise ValueError("lifting-line residual exceeds 1e-10")
    return lift_slope, drag_factor, residual


@lru_cache(maxsize=32)
def _checked_response(ar):
    coarse = _unit_response(ar, 64)
    fine = _unit_response(ar, 128)
    if any(abs(a-b)/abs(b) > 1e-4 for a,b in zip(coarse[:2],fine[:2])):
        raise ValueError("lifting-line refinement exceeds 0.01%")
    return fine[:2]


def rectangular_coefficients(section_cl, aspect_ratio):
    """Whole-wing CL/CDi from uniform section cl at geometric incidence.

    Section cl/(2*pi) is incidence minus zero-lift angle, before downwash.
    Cache only immutable geometry responses; never cache design results.
    """
    ar = _positive(aspect_ratio, "aspect_ratio")
    if isinstance(section_cl, bool) or not isinstance(section_cl, numbers.Real) or not math.isfinite(section_cl):
        raise ValueError("section_cl must be finite")
    lift_slope, drag_factor = _checked_response(ar)
    alpha = float(section_cl)/(2*math.pi)
    cl = lift_slope*alpha
    cdi = drag_factor*alpha*alpha
    if not all(math.isfinite(v) for v in (cl, cdi)):
        raise ValueError("nonfinite finite-wing output")
    return cl, cdi
