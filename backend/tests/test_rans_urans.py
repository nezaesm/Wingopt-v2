"""URANS helpers in fidelity/rans.py (no OpenFOAM needed)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity.rans import _system_transient, time_average


def test_time_average_uneven_steps():
    rng = np.random.default_rng(0)
    t = np.cumsum(rng.uniform(0.001, 0.01, 6000))          # adjustable time step
    cl = -1.5 + 0.05 * np.sin(2 * np.pi * 0.8 * t)
    cd = 0.05 + 0.004 * np.sin(2 * np.pi * 0.8 * t + 1.0)
    cl[t < 5] -= 0.3                                        # start-up transient, skipped
    r = time_average(t, cl, cd, t_skip=5.0)
    assert r["downforce"] == pytest.approx(1.5, abs=2e-3)
    assert r["cd"] == pytest.approx(0.05, abs=2e-4)
    assert r["freq"] == pytest.approx(0.8, rel=0.05)
    assert r["cl_range"] == pytest.approx(0.1, rel=0.02)
    assert abs(r["cl_halves"][0] - r["cl_halves"][1]) < 5e-3


def test_time_average_too_short():
    assert time_average([0, 1, 2], [1, 1, 1], [0, 0, 0], t_skip=5) is None


def test_transient_dictionaries():
    s = _system_transient("kOmegaSST", 30.0, 0.01, 4)
    assert "adjustTimeStep no;" in s["controlDict"] and "endTime 30.0;" in s["controlDict"]
    assert "deltaT 0.01;" in s["controlDict"] and "nOuterCorrectors 20;" in s["fvSolution"]
    assert "outerCorrectorResidualControl" in s["fvSolution"] and "\"(k|omega)\" { tolerance" in s["fvSolution"]
    assert "default Euler;" in s["fvSchemes"] and "bounded" not in s["fvSchemes"]
    assert "PIMPLE" in s["fvSolution"] and "pFinal" in s["fvSolution"] and "SIMPLE" not in s["fvSolution"]
    assert '"(U|k|omega)Final"' in s["fvSolution"]
