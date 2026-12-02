"""Offline, nominal-condition search against unvalidated L0-4 estimates."""
from __future__ import annotations

import json
from pathlib import Path
import time

import joblib
import numpy as np
from scipy.stats import qmc

from analysis.aero_metrics import evaluate_design
from analysis.batch_evaluator import attempt_reason, file_sha256
from config import (CASE_ID, CONTRACT_VERSION, SOLVER_VERSION, DESIGN_VARIABLES,
                    TARGET_COLS, PARAM_BOUNDS, FREESTREAM_VELOCITY, PROCESSED_DIR)
from engineering_case import normalize_inputs, references


def canonical_design(vector):
    values = np.asarray(vector, dtype=float)
    if values.shape != (len(DESIGN_VARIABLES),):
        raise ValueError("Expected exactly four physical design values")
    params = normalize_inputs(dict(zip(DESIGN_VARIABLES, values)), nominal=True)
    return {key: params[key] for key in DESIGN_VARIABLES}


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def _expected():
    return {"case_id": CASE_ID, "contract_version": CONTRACT_VERSION,
            "solver_version": SOLVER_VERSION, "validated": False}


def _match(actual, expected, label):
    for key, value in expected.items():
        if actual.get(key) != value or (value is False and actual.get(key) is not False):
            raise ValueError(f"{label} mismatch: {key}")


def evaluate_direct(design, baseline_downforce):
    """Keep every failed attempt; feasible refers only to checked L0 estimates."""
    started = time.perf_counter()
    record = {"design": _clean(design), "metrics": {}, "reason": "",
              "feasible": False, "margin_N": None, "predicted": False}
    try:
        canonical = canonical_design([design[k] for k in DESIGN_VARIABLES])
        record["design"] = canonical
        result = evaluate_design(canonical, {"velocity_ms": FREESTREAM_VELOCITY})
        record["metrics"] = _clean(result)
        _match(result, _expected(), "Evaluator provenance")
        _match(result, {**canonical, **references(canonical)}, "Evaluator input/reference")
        record["reason"] = attempt_reason(result)
        if not record["reason"]:
            margin = None if baseline_downforce is None else result["downforce_N"] - baseline_downforce
            record.update(margin_N=margin, feasible=margin is None or margin >= 0)
    except Exception as exc:
        record["reason"] = type(exc).__name__ + ": " + str(exc)
    record["elapsed_seconds"] = time.perf_counter() - started
    return record


def _safe_file(root, relative):
    relative = Path(relative)
    path = (root / relative).resolve()
    if relative.is_absolute() or root not in path.parents:
        raise ValueError("Unsafe artifact path")
    return path


def _check_files(root, hashes):
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError("Missing artifact hashes")
    for name, digest in hashes.items():
        if file_sha256(_safe_file(root, name)) != digest:
            raise ValueError("Artifact hash mismatch: " + name)


def load_surrogate(study_dir):
    """Load only a complete GP study matching current sources and processed data."""
    root = Path(study_dir).resolve()
    completion = json.loads((root / "COMPLETE.json").read_text(encoding="utf-8"))
    hashes = completion["artifacts_sha256"]
    for required in ("metrics.json", "training_plan.json", "models/gp.joblib"):
        if required not in hashes:
            raise ValueError("Missing required artifact: " + required)
    _check_files(root, hashes)
    if file_sha256(root / "metrics.json") != completion["metrics_sha256"]:
        raise ValueError("Metrics hash mismatch")
    metrics = json.loads((root / "metrics.json").read_text(encoding="utf-8"))
    if metrics.get("selected_model") != "gp":
        raise ValueError("Frozen Step 7 requires selected GP")
    expected = {**_expected(), "features": list(DESIGN_VARIABLES),
                "targets": list(TARGET_COLS), "nominal_velocity_ms": FREESTREAM_VELOCITY}
    provenance = metrics["provenance"]
    _match(provenance, expected, "Study provenance")
    backend = Path(__file__).resolve().parents[1]
    _check_files(backend, provenance["source_sha256"])
    _check_files(backend.parent, provenance["dataset_manifest"]["source_hashes"])
    processed = (PROCESSED_DIR / root.name).resolve()
    _check_files(processed, provenance["processed_files_sha256"])
    if json.loads((processed / "manifest.json").read_text(encoding="utf-8")) != provenance["dataset_manifest"]:
        raise ValueError("Dataset manifest mismatch")
    bundle = joblib.load(root / "models/gp.joblib")
    if bundle.get("offline_study_only") is not True or bundle.get("provenance") != provenance:
        raise ValueError("Bundle provenance mismatch")
    for key in ("model", "x_scaler", "y_scaler"):
        if key not in bundle:
            raise ValueError("Incomplete study bundle: " + key)
    return bundle


def predict(bundle, designs):
    canonical = [canonical_design([d[k] for k in DESIGN_VARIABLES]) for d in designs]
    x = np.asarray([[d[k] for k in DESIGN_VARIABLES] for d in canonical])
    if not len(x):
        return []
    y = bundle["y_scaler"].inverse_transform(
        bundle["model"].predict(bundle["x_scaler"].transform(x)))
    if y.shape != (len(designs), len(TARGET_COLS)):
        raise ValueError("Prediction shape mismatch")
    return [dict(zip(TARGET_COLS, row.tolist())) for row in y]


def _predicted_record(bundle, design, baseline_downforce):
    started = time.perf_counter()
    record = {"design": design, "metrics": {}, "reason": "", "feasible": False,
              "margin_N": None, "predicted": True}
    try:
        metrics = predict(bundle, [design])[0]
        record["metrics"] = _clean(metrics)
        if not all(np.isfinite(metrics[k]) for k in TARGET_COLS):
            raise ValueError("Nonfinite prediction")
        if metrics["Cd"] <= 0 or metrics["drag_N"] <= 0:
            raise ValueError("Nonpositive predicted drag")
        margin = metrics["downforce_N"] - baseline_downforce
        record.update(margin_N=margin, feasible=margin >= 0)
    except Exception as exc:
        record["reason"] = type(exc).__name__ + ": " + str(exc)
    record["elapsed_seconds"] = time.perf_counter() - started
    return record


def search(method, seed, budget, population, baseline_downforce, bundle=None):
    """Return every proposal, without caching, verification or Pareto filtering."""
    if method not in {"random", "lhs", "direct", "surrogate"}:
        raise ValueError("Unknown search method")
    if budget < population or population < 2 or budget % population:
        raise ValueError("Budget must be a positive multiple of population")
    if not np.isfinite(baseline_downforce) or baseline_downforce <= 0:
        raise ValueError("Baseline downforce must be positive and finite")
    if method == "surrogate" and bundle is None:
        raise ValueError("Surrogate search requires verified bundle")
    lower = np.array([PARAM_BOUNDS[k][0] for k in DESIGN_VARIABLES])
    upper = np.array([PARAM_BOUNDS[k][1] for k in DESIGN_VARIABLES])
    records = []

    def evaluate(vector):
        design = canonical_design(vector)
        record = (_predicted_record(bundle, design, baseline_downforce) if method == "surrogate"
                  else evaluate_direct(design, baseline_downforce))
        records.append(record)
        return record

    if method in {"random", "lhs"}:
        unit = (np.random.default_rng(seed).random((budget, len(lower))) if method == "random"
                else qmc.LatinHypercube(len(lower), seed=seed).random(budget))
        for vector in qmc.scale(unit, lower, upper):
            evaluate(vector)
    else:
        from pymoo.algorithms.moo.nsga2 import NSGA2
        from pymoo.core.problem import ElementwiseProblem
        from pymoo.operators.crossover.sbx import SBX
        from pymoo.operators.mutation.pm import PM
        from pymoo.optimize import minimize

        class StudyProblem(ElementwiseProblem):
            def __init__(self):
                super().__init__(n_var=len(lower), n_obj=2, n_ieq_constr=1, xl=lower, xu=upper)

            def _evaluate(self, x, out, *args, **kwargs):
                record = evaluate(x)
                if record["reason"]:
                    out["F"], out["G"] = [1e12, 1e12], [1e12]
                else:
                    m = record["metrics"]
                    out["F"] = [m["drag_N"], -m["downforce_N"]]
                    out["G"] = [-record["margin_N"] / baseline_downforce]

        initial = qmc.scale(qmc.LatinHypercube(len(lower), seed=seed).random(population), lower, upper)
        algorithm = NSGA2(pop_size=population, sampling=initial,
                          crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20),
                          eliminate_duplicates=False)
        minimize(StudyProblem(), algorithm, ("n_gen", budget // population), seed=seed, verbose=False)
    if len(records) != budget:
        raise RuntimeError(f"Proposal budget mismatch: {len(records)} != {budget}")
    return records
