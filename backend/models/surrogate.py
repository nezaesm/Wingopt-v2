"""
models/surrogate.py
-------------------
Uncertainty-aware surrogate model abstraction layer for WingOpt.

This module wraps the trained ML models (XGBoost, GP, MLP) behind a
consistent SurrogateModel interface that:

  1. Always reports confidence / uncertainty alongside predictions
  2. Tags results with trust labels ("high" / "moderate" / "low" / "extrapolation")
  3. Detects likely extrapolation via training-distribution proximity
  4. Exposes an active-learning candidate ranking method
  5. Clearly marks results as surrogate estimates — NOT validated CFD results

Hierarchy
---------
  SurrogateModel (abstract base)
      └── EnsembleSurrogate   ← primary class (XGBoost + GP + MLP)
           ├── XGBoostSurrogate
           ├── GaussianProcessSurrogate   ← primary uncertainty source
           └── MLPSurrogate
"""

from __future__ import annotations

import os
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# backend/ must be importable as the root of the `models`/`config` namespace
# packages — mirrors the same pattern used by models/predict.py.
sys.path.insert(0, str(Path(__file__).parent.parent))
from models.predict import _params_to_features  # noqa: E402  (single source of truth for feature engineering)

# ── Config ────────────────────────────────────────────────────────────────────
from config import MODELS_DIR
_MODEL_DIR = MODELS_DIR

# Ensemble weights (kept consistent with predict.py)
_WEIGHTS = {"xgboost": 0.35, "gp": 0.25, "mlp": 0.40}

# Distribution proximity threshold (Mahalanobis distance percentile)
# Predictions with distance > this threshold are flagged as extrapolation.
_EXTRAPOLATION_THRESHOLD = 3.0   # std-deviations from training centre


# ── Result type ───────────────────────────────────────────────────────────────

@dataclass
class SurrogateResult:
    """
    Prediction from the surrogate model with uncertainty quantification.

    All values are surrogate ESTIMATES based on a model trained on
    Level-0 (conceptual) physics data.  These are NOT validated CFD
    results.  Confidence values reflect interpolation vs extrapolation
    within the training distribution, not absolute physical accuracy.
    """

    # ── Point estimates ──────────────────────────────────────────────────────
    Cl:             Optional[float] = None
    Cd:             Optional[float] = None
    Cl_Cd:          Optional[float] = None
    downforce_N:    Optional[float] = None
    drag_N:         Optional[float] = None
    efficiency:     Optional[float] = None

    # ── Per-model predictions ─────────────────────────────────────────────────
    per_model:      Dict[str, Dict[str, Optional[float]]] = field(default_factory=dict)

    # ── Uncertainty (from GP posterior std, where available) ─────────────────
    Cl_std:         Optional[float] = None
    Cd_std:         Optional[float] = None

    # ── Confidence & trust ────────────────────────────────────────────────────
    confidence:     float = 0.0   # [0, 1]  interpolation quality
    trust_label:    str   = "unset"
    # Mahalanobis-style distance from training data centre
    distribution_distance: Optional[float] = None
    is_extrapolation:      bool = False

    # ── Active learning score ─────────────────────────────────────────────────
    # Higher = more informative for next training sample
    acquisition_score: float = 0.0

    # ── Provenance ────────────────────────────────────────────────────────────
    source_label:   str = "Surrogate Estimate (NOT validated CFD)"
    models_used:    List[str] = field(default_factory=list)
    notes:          List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_label":          self.source_label,
            "Cl":                    self.Cl,
            "Cd":                    self.Cd,
            "Cl_Cd":                 self.Cl_Cd,
            "downforce_N":           self.downforce_N,
            "drag_N":                self.drag_N,
            "efficiency":            self.efficiency,
            "Cl_std":                self.Cl_std,
            "Cd_std":                self.Cd_std,
            "confidence":            self.confidence,
            "trust_label":           self.trust_label,
            "distribution_distance": self.distribution_distance,
            "is_extrapolation":      self.is_extrapolation,
            "acquisition_score":     self.acquisition_score,
            "models_used":           self.models_used,
            "per_model":             self.per_model,
            "notes":                 self.notes,
        }


# ── Feature engineering ────────────────────────────────────────────────────────
# Feature building lives in exactly one place — models/predict.py's
# _params_to_features — and is imported above. Do not re-derive it here;
# a second implementation previously drifted from predict.py's formulas
# (loading_index scaling, natural-log vs log10 Reynolds), silently
# producing features the trained models were never fit on.


# ── Surrogate model classes ────────────────────────────────────────────────────

class SurrogateModel:
    """Abstract base."""
    name: str = "base"

    def predict(self, params: Dict[str, float]) -> Dict[str, Optional[float]]:
        raise NotImplementedError

    def predict_with_std(
        self, params: Dict[str, float]
    ) -> Tuple[Dict[str, Optional[float]], Dict[str, Optional[float]]]:
        """Returns (means, stds). Base returns zeros for stds."""
        means = self.predict(params)
        stds  = {k: None for k in means}
        return means, stds


class EnsembleSurrogate(SurrogateModel):
    """
    Uncertainty-aware ensemble surrogate.

    Loads all three trained models and returns:
    - weighted-average point estimates
    - GP posterior standard deviation as uncertainty estimate
    - inter-model spread as an additional confidence signal
    - distribution-proximity score via GP posterior
    """

    name = "ensemble"

    def __init__(self) -> None:
        self._xgb        = None
        self._gp         = None
        self._gp_scaler  = None   # StandardScaler fit on X_train, shared with meta's scaler_X
        self._mlp        = None
        self._mlp_scX    = None   # MLP's own input scaler
        self._mlp_scY    = None   # MLP's own target scaler (predictions must be inverse-transformed)
        self._scX        = None   # shared X scaler used for distribution-distance proximity
        self._targets:    List[str] = []
        self._features:   List[str] = []
        self._train_X:    Optional[np.ndarray] = None  # for proximity estimation
        self._loaded      = False

    def _load(self) -> None:
        if self._loaded:
            return
        try:
            import joblib
            xgb_bundle = joblib.load(_MODEL_DIR / "xgboost.joblib")
            gp_bundle  = joblib.load(_MODEL_DIR / "gp.joblib")
            mlp_bundle = joblib.load(_MODEL_DIR / "mlp.joblib")

            self._xgb       = xgb_bundle["model"]
            self._gp        = gp_bundle["model"]
            self._gp_scaler = gp_bundle["scaler"]
            self._mlp       = mlp_bundle["model"]
            self._mlp_scX   = mlp_bundle["scaler"]["x"]
            self._mlp_scY   = mlp_bundle["scaler"]["y"]

            self._targets  = xgb_bundle.get("tgt_names",  [])
            self._features = xgb_bundle.get("feat_names", [])

            meta_path = _MODEL_DIR / "meta.joblib"
            if meta_path.exists():
                meta = joblib.load(meta_path)
                self._targets  = meta.get("targets",  self._targets)
                self._features = meta.get("features", self._features)
                self._scX      = meta.get("scaler_X")
                self._train_X  = meta.get("train_X_sample")

            self._loaded = True
        except Exception as exc:
            warnings.warn(f"EnsembleSurrogate: failed to load models — {exc}")

    def predict(self, params: Dict[str, float]) -> Dict[str, Optional[float]]:
        means, _ = self.predict_with_std(params)
        return means

    def predict_with_std(
        self, params: Dict[str, float]
    ) -> Tuple[Dict[str, Optional[float]], Dict[str, Optional[float]]]:
        self._load()
        from models.predict import _validate_params
        params = _validate_params(params)
        X = _params_to_features(params)

        means: Dict[str, Optional[float]] = {}
        stds:  Dict[str, Optional[float]] = {}

        if not self._loaded or self._xgb is None:
            return means, stds

        try:
            targets = self._targets or ["Cl", "Cd", "Cl_Cd", "downforce_N", "drag_N", "efficiency"]

            # ── Predict with each model, using that model's own scaling ─────────
            raw: Dict[str, np.ndarray] = {}

            # XGBoost — trained on raw (unscaled) features
            raw["xgboost"] = self._xgb.predict(X)[0]

            # MLP — scaled features in, scaled targets out; must inverse-transform
            X_mlp_s   = self._mlp_scX.transform(X)
            y_mlp_s   = self._mlp.predict(X_mlp_s)
            raw["mlp"] = self._mlp_scY.inverse_transform(y_mlp_s)[0]

            # GP — scaled features in; MultiOutputRegressor doesn't expose
            # return_std, so loop per-estimator like predict.py's
            # predict_with_uncertainty does
            X_gp_s = self._gp_scaler.transform(X) if self._gp_scaler else X
            gp_means: List[float] = []
            gp_stds:  List[float] = []
            for estimator in self._gp.estimators_:
                m, s = estimator.predict(X_gp_s, return_std=True)
                gp_means.append(float(m[0]))
                gp_stds.append(float(s[0]))
            raw["gp"] = np.array(gp_means)

            # ── Ensemble mean ──────────────────────────────────────────────────
            w = _WEIGHTS
            for i, t in enumerate(targets):
                vals = []
                wts  = []
                for m, wt in w.items():
                    if raw.get(m) is not None:
                        vals.append(raw[m][i])
                        wts.append(wt)
                if vals:
                    total_w = sum(wts)
                    means[t] = sum(v * wt for v, wt in zip(vals, wts)) / total_w
                else:
                    means[t] = None

            # ── GP posterior std as uncertainty ────────────────────────────────
            for i, t in enumerate(targets):
                stds[t] = float(gp_stds[i]) if i < len(gp_stds) else None

        except Exception as exc:
            warnings.warn(f"EnsembleSurrogate.predict_with_std error: {exc}")

        return means, stds

    def distribution_distance(self, params: Dict[str, float]) -> Optional[float]:
        """
        Estimate distance from training distribution using Euclidean
        distance to nearest training sample (normalised by feature std).
        Returns None if training data not available.
        """
        self._load()
        if self._train_X is None or self._scX is None:
            return None
        try:
            X   = _params_to_features(params)
            X_s = self._scX.transform(X)
            dists = np.linalg.norm(self._train_X - X_s, axis=1)
            return float(np.min(dists))
        except Exception:
            return None

    def get_per_model(self, params: Dict[str, float]) -> Dict[str, Dict[str, Optional[float]]]:
        """Return predictions from each individual model, each using its own scaling."""
        self._load()
        if not self._loaded:
            return {}

        from models.predict import _validate_params
        params = _validate_params(params)
        X = _params_to_features(params)
        targets = self._targets or ["Cl", "Cd", "Cl_Cd", "downforce_N", "drag_N", "efficiency"]

        per: Dict[str, Dict[str, Optional[float]]] = {}

        try:
            pred = self._xgb.predict(X)[0]
            per["xgboost"] = {t: float(pred[i]) for i, t in enumerate(targets)}
        except Exception:
            per["xgboost"] = {t: None for t in targets}

        try:
            X_mlp_s = self._mlp_scX.transform(X)
            y_mlp_s = self._mlp.predict(X_mlp_s)
            pred    = self._mlp_scY.inverse_transform(y_mlp_s)[0]
            per["mlp"] = {t: float(pred[i]) for i, t in enumerate(targets)}
        except Exception:
            per["mlp"] = {t: None for t in targets}

        try:
            X_gp_s = self._gp_scaler.transform(X) if self._gp_scaler else X
            pred   = [float(est.predict(X_gp_s)[0]) for est in self._gp.estimators_]
            per["gp"] = {t: pred[i] for i, t in enumerate(targets)}
        except Exception:
            per["gp"] = {t: None for t in targets}

        return per


# ── High-level helper ─────────────────────────────────────────────────────────

_ENSEMBLE = EnsembleSurrogate()


def predict_uncertain(params: Dict[str, float]) -> SurrogateResult:
    """
    Single-call interface: predict with full uncertainty quantification.

    Returns a SurrogateResult with confidence labels and trust tags.
    This is the recommended replacement for the old predict_all() when
    uncertainty context is needed.
    """
    sr = SurrogateResult(models_used=["xgboost", "gp", "mlp"])
    sr.notes.append(
        "Surrogate estimate based on a model trained on Level-0 conceptual data. "
        "This is NOT a validated CFD result."
    )

    try:
        means, stds = _ENSEMBLE.predict_with_std(params)
        per_model   = _ENSEMBLE.get_per_model(params)
        dist        = _ENSEMBLE.distribution_distance(params)
    except Exception as exc:
        sr.notes.append(f"Surrogate prediction failed: {exc}")
        sr.trust_label = "failed"
        return sr

    sr.Cl          = means.get("Cl")
    sr.Cd          = means.get("Cd")
    sr.Cl_Cd       = means.get("Cl_Cd")
    sr.downforce_N = means.get("downforce_N")
    sr.drag_N      = means.get("drag_N")
    sr.efficiency  = means.get("efficiency")

    sr.Cl_std = stds.get("Cl")
    sr.Cd_std = stds.get("Cd")

    sr.per_model             = per_model
    sr.distribution_distance = dist

    # ── Confidence & trust label ───────────────────────────────────────────────
    sr.is_extrapolation = dist is not None and dist > _EXTRAPOLATION_THRESHOLD

    if sr.is_extrapolation:
        sr.confidence  = max(0.15, 0.50 - (dist - _EXTRAPOLATION_THRESHOLD) * 0.10)
        sr.trust_label = "extrapolation"
        sr.notes.append(
            f"Point is {dist:.2f} std-deviations from training distribution. "
            "Prediction quality is reduced — consider running L0 or L1 evaluation."
        )
    elif dist is not None and dist > 2.0:
        sr.confidence  = 0.65
        sr.trust_label = "low"
    elif dist is not None and dist > 1.2:
        sr.confidence  = 0.80
        sr.trust_label = "moderate"
    else:
        sr.confidence  = 0.90
        sr.trust_label = "high"

    # Penalise if GP std is very large relative to mean
    if sr.Cl_std is not None and sr.Cl is not None and sr.Cl != 0:
        rel_std = abs(sr.Cl_std / sr.Cl)
        if rel_std > 0.25:
            sr.confidence  = min(sr.confidence, 0.55)
            sr.trust_label = "low"
            sr.notes.append(
                f"GP posterior std / mean = {rel_std:.0%} for Cl — high model uncertainty."
            )

    # ── Active-learning acquisition score ─────────────────────────────────────
    # Upper confidence bound: high uncertainty + promising mean efficiency
    eff = sr.efficiency or 0.0
    unc = (sr.Cl_std or 0.0) * 3.0
    sr.acquisition_score = float(eff + unc)   # UCB-style

    return sr


def rank_candidates_by_acquisition(
    candidates: List[Dict[str, float]]
) -> List[Tuple[int, float, SurrogateResult]]:
    """
    Rank a list of candidate designs by acquisition score (UCB).
    Returns list of (original_index, acquisition_score, SurrogateResult).
    """
    scored = []
    for i, params in enumerate(candidates):
        sr = predict_uncertain(params)
        scored.append((i, sr.acquisition_score, sr))
    return sorted(scored, key=lambda x: -x[1])
