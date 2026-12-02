"""
data/sampler.py
---------------
Latin Hypercube Sampling (LHS) over the 8-dimensional wing design space.

LHS guarantees better space-filling coverage than random sampling:
each parameter dimension is divided into N equal intervals, and exactly
one sample is placed in each interval. This prevents clustering and
ensures the ML model trains on a representative dataset.
"""

import numpy as np
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import PARAM_BOUNDS, PARAM_NAMES, N_PARAMS, N_SAMPLES, RANDOM_SEED, DESIGN_VARIABLES


def latin_hypercube_sample(
    n_samples: int = N_SAMPLES,
    seed:      int = RANDOM_SEED,
) -> list[dict]:
    """
    Generate an LHS design of experiments over the parameter space.

    Args:
        n_samples: number of design points
        seed:      random seed for reproducibility

    Returns:
        List of parameter dicts, each containing all PARAM_NAMES keys.
    """
    if isinstance(n_samples, bool) or not isinstance(n_samples, int) or n_samples < 1:
        raise ValueError("n_samples must be a positive integer")
    rng = np.random.default_rng(seed)

    # Build LHS matrix: shape (n_samples, n_params)
    # Each column is a permuted, jittered grid in [0, 1]
    lhs = np.zeros((n_samples, len(DESIGN_VARIABLES)))
    for j in range(len(DESIGN_VARIABLES)):
        # Base grid: uniform intervals
        cut  = np.linspace(0.0, 1.0, n_samples + 1)
        # Jitter within each interval
        jitter = rng.uniform(size=n_samples)
        points = cut[:-1] + jitter * (cut[1] - cut[0])
        # Permute to break correlation between parameters
        lhs[:, j] = rng.permutation(points)

    # Scale to physical bounds
    samples = []
    for i in range(n_samples):
        params = {}
        for j, name in enumerate(DESIGN_VARIABLES):
            lo, hi, _, _ = PARAM_BOUNDS[name]
            params[name] = float(lo + lhs[i, j] * (hi - lo))
        samples.append(params)

    return samples


def sobol_sample(
    n_samples: int = N_SAMPLES,
    seed:      int = RANDOM_SEED,
) -> list[dict]:
    """
    Quasi-random Sobol sequence sampling (alternative to LHS).
    Provides even better uniformity for high-dimensional spaces.
    Requires scipy >= 1.7.
    """
    try:
        from scipy.stats.qmc import Sobol
        sampler = Sobol(d=len(DESIGN_VARIABLES), scramble=True, seed=seed)
        raw     = sampler.random(n_samples)
    except ImportError:
        # Fallback to LHS
        return latin_hypercube_sample(n_samples, seed)

    samples = []
    for i in range(n_samples):
        params = {}
        for j, name in enumerate(DESIGN_VARIABLES):
            lo, hi, _, _ = PARAM_BOUNDS[name]
            params[name] = float(lo + raw[i, j] * (hi - lo))
        samples.append(params)

    return samples


def add_baseline_and_extremes(samples: list[dict]) -> list[dict]:
    """
    Append the baseline design and parameter-extreme designs to the sample list.
    These anchor points improve ML model accuracy at boundary conditions.
    """
    from config import BASELINE_PARAMS
    anchors = [BASELINE_PARAMS.copy()]

    # Min/max corners for each parameter individually (one-at-a-time)
    for name in DESIGN_VARIABLES:
        lo, hi, _, _ = PARAM_BOUNDS[name]
        for val in [lo, hi]:
            p = BASELINE_PARAMS.copy()
            p[name] = val
            anchors.append(p)

    return canonical_designs(samples + anchors)





def canonical_designs(samples: list[dict]) -> list[dict]:
    """Canonical four-variable designs, deduplicated without target information."""
    from engineering_case import normalize_inputs
    seen, result = set(), []
    for sample in samples:
        normalized = normalize_inputs(sample, nominal=True)
        design = {name: float(normalized[name]) for name in DESIGN_VARIABLES}
        key = tuple(design.values())
        if key not in seen:
            seen.add(key)
            result.append(design)
    return result


def design_id(design: dict) -> str:
    import hashlib
    import json
    canonical = canonical_designs([design])[0]
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def study_design_plan(n_samples=1200, seed=42) -> list[dict]:
    """Freeze membership from geometry alone, before any solver call."""
    samples = add_baseline_and_extremes(latin_hypercube_sample(n_samples, seed))
    import hashlib
    import json
    def geometry_id(d):
        return hashlib.sha256(json.dumps({k: d[k] for k in DESIGN_VARIABLES if k != "aoa_deg"},
                              sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    groups = {geometry_id(d) for d in samples if d["camber_pct"] < 5.0}
    shuffled = np.random.default_rng(seed).permutation(sorted(groups))
    n_train, n_val = int(len(groups) * .70), int(len(groups) * .15)
    membership = {g: "train" if j < n_train else "val" if j < n_train + n_val else "test"
                  for j, g in enumerate(shuffled)}
    return [{**d, "design_id": design_id(d), "geometry_id": geometry_id(d),
             "split": membership.get(geometry_id(d), "region_holdout")} for d in samples]
