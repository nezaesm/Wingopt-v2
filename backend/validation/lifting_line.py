"""Independent, linear, inviscid lifting-line reference for Step 4.

MIT Unified Engineering f08/f09 (Spring 2008) conventions:
Gamma = 2*b*V*sum(A_n*sin(n*theta)), b is full span.
Only symmetric, untwisted rectangular wings are benchmark cases; the
elliptic planform exists solely for an exact analytical verification.
No production geometry or aerodynamic implementation is imported here.
"""
import math
import numbers

import numpy as np
from scipy.integrate import quad


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a finite real number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite real number")
    return value


def naca_zero_lift_rad(camber_pct=4, camber_pos_pct=40, invert=True):
    """Thin-airfoil zero-lift angle from the analytic NACA mean-line slope.

    Integrates z'(theta)*(1-cos(theta))/pi, splitting at the camber maximum.
    Thickness, viscosity, transition and separation are outside this model.
    """
    m = _finite(camber_pct, "camber_pct") / 100
    p = _finite(camber_pos_pct, "camber_pos_pct") / 100
    if m < 0 or not 0 < p < 1 or not isinstance(invert, bool):
        raise ValueError("require nonnegative camber, 0 < camber position < 100, and boolean invert")
    if m == 0:
        return 0.0
    m *= -1 if invert else 1
    split = math.acos(1 - 2*p)

    def integrand(theta):
        x = (1 - math.cos(theta)) / 2
        denominator = p*p if x <= p else (1-p)**2
        slope = 2*m*(p-x) / denominator
        return slope*(1-math.cos(theta))/math.pi

    result = sum(quad(integrand, a, b, epsabs=1e-12, epsrel=1e-12)[0]
                 for a, b in ((0, split), (split, math.pi)))
    if not math.isfinite(result):
        raise ValueError("nonfinite NACA zero-lift angle")
    return result


def solve_lifting_line(alpha_effective_rad, aspect_ratio=6.4, terms=32,
                       planform="rectangular", section_slope=2*math.pi):
    """Return CL, induced CD, span efficiency and collocation residual.

    alpha_effective_rad is incidence minus section zero-lift angle. ``terms``
    counts odd symmetric Fourier modes (1, 3, ..., 2*terms-1). Collocation
    spans one half-wing, including its center and excluding its tip.
    """
    alpha = _finite(alpha_effective_rad, "alpha_effective_rad")
    ar = _finite(aspect_ratio, "aspect_ratio")
    a0 = _finite(section_slope, "section_slope")
    if ar <= 0 or a0 <= 0:
        raise ValueError("aspect_ratio and section_slope must be positive")
    if isinstance(terms, bool) or not isinstance(terms, numbers.Integral) or terms < 1:
        raise ValueError("terms must be a positive integer")
    if planform not in ("rectangular", "elliptic"):
        raise ValueError("planform must be rectangular or elliptic")
    theta = np.arange(1, terms+1)*math.pi/(2*terms)
    modes = np.arange(1, 2*terms, 2)
    sin_theta = np.sin(theta)
    chord_over_span = (np.full(terms, 1/ar) if planform == "rectangular"
                       else 4*sin_theta/(math.pi*ar))
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        matrix = np.sin(theta[:, None]*modes)*(4/(a0*chord_over_span[:, None])
                                               + modes/sin_theta[:, None])
    if not np.all(np.isfinite(matrix)):
        raise ValueError("nonfinite lifting-line system")
    # Solve at unit incidence to retain efficiency for very small nonzero angles.
    coefficients = np.linalg.solve(matrix, np.ones(terms))
    weighted_norm = float(np.dot(modes, coefficients**2))
    with np.errstate(over="ignore", invalid="ignore"):
        cl = float(math.pi*ar*coefficients[0]*alpha)
        cdi = float(math.pi*ar*weighted_norm*alpha*alpha)
        efficiency = float(coefficients[0]**2/weighted_norm) if alpha else None
        residual = float(np.max(np.abs(matrix@coefficients-1))*abs(alpha))
    values = [cl, cdi, residual] + ([] if efficiency is None else [efficiency])
    if not all(math.isfinite(value) for value in values):
        raise ValueError("nonfinite lifting-line output")
    return {"CL": cl, "CDi": cdi, "span_efficiency": efficiency,
            "residual_inf": residual}
