import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from geometry.cst import fit, load_baseline, surface


def test_baseline_matches_thesis():
    s, p, incidence = load_baseline()
    assert len(s) == len(p) == 44
    assert abs(incidence - 3.45) < 0.01
    x = np.linspace(0.01, 0.99, 500)
    t = np.interp(x, p[:, 0], p[:, 1]) - np.interp(x, s[:, 0], s[:, 1])
    assert abs(t.max() - 0.126) < 0.001
    assert abs(p[-1, 1] - s[-1, 1] - 0.0073) < 1e-4


def test_fit_recovers_known_coefficients():
    x = np.linspace(0, 1, 80)
    k = np.array([0.17, 0.15, 0.2, 0.1, 0.12])
    got, te = fit(x, surface(x, k, 0.004), 5)
    np.testing.assert_allclose(got, k, atol=1e-9)
    assert abs(te - 0.004) < 1e-12
