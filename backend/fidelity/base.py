"""
fidelity/base.py
----------------
Core abstractions for the multi-fidelity evaluation stack.

Fidelity levels in WingOpt
---------------------------
Level 0  – Conceptual screening
           Thin-airfoil theory with empirical friction, transition, and stall
           models plus an assumed finite-wing correction.
           Unvalidated screening estimates; no measured uncertainty is available.

Level 1  – Planned 2-D CFD section analysis
           Unavailable until a solver integration and its outputs are verified.
           Intended capabilities and accuracy have not been demonstrated.

Level 2  – Planned 3-D RANS CFD
           Unavailable until a solver integration and its outputs are verified.
           Validation and uncertainty assessment remain required.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional


class FidelityLevel(Enum):
    LEVEL_0_CONCEPTUAL  = 0   # fast in-house solver
    LEVEL_1_CFD_2D      = 1   # 2-D RANS section analysis
    LEVEL_2_CFD_3D      = 2   # 3-D full-wing RANS


# Human-readable labels used in UI and API responses
FIDELITY_LABELS: Dict[FidelityLevel, Dict[str, str]] = {
    FidelityLevel.LEVEL_0_CONCEPTUAL: {
        "short":       "L0 Conceptual",
        "full":        "Level 0 — Conceptual Screening (unvalidated estimates)",
        "badge_color": "amber",
        "description": (
            "Thin-airfoil theory with empirical friction, transition, and stall "
            "models plus an assumed finite-wing correction. Unvalidated "
            "screening estimates; no measured uncertainty is available."
        ),
        "suitable_for": [
            "Exploratory design-space screening",
            "Exploratory surrogate training with unvalidated estimates",
            "Conceptual NSGA-II population evaluation",
            "Rapid parametric sweeps",
        ],
        "not_suitable_for": [
            "Sign-off or final design validation",
            "Predicting separation or reattachment",
            "Multi-element interaction fidelity",
            "Accurate drag breakdown",
        ],
    },
    FidelityLevel.LEVEL_1_CFD_2D: {
        "short":       "L1 2-D CFD",
        "full":        "Level 1 — Planned 2-D RANS Section CFD (unavailable)",
        "badge_color": "blue",
        "description": (
            "Planned 2-D CFD section analysis; unavailable until the solver "
            "integration and its outputs are verified. Section-flow and "
            "multi-element capabilities have not been demonstrated. "
            "No measured uncertainty is available."
        ),
        "suitable_for": [
            "Planned section-level aerodynamic evaluation after verification",
            "Planned surrogate calibration after independent validation",
        ],
        "not_suitable_for": [
            "Current aerodynamic evaluation (integration unavailable)",
            "3-D tip effects and endplate interaction",
            "Spanwise twist / taper effects",
            "Final 3-D force sign-off",
        ],
    },
    FidelityLevel.LEVEL_2_CFD_3D: {
        "short":       "L2 3-D RANS",
        "full":        "Level 2 — Planned 3-D Full-Wing RANS CFD (unavailable)",
        "badge_color": "green",
        "description": (
            "Planned 3-D RANS analysis of the assembled wing; unavailable "
            "until the solver integration and its outputs are verified. "
            "Full-wing capabilities have not been demonstrated. Independent "
            "validation and uncertainty assessment remain required."
        ),
        "suitable_for": [
            "Planned full-wing aerodynamic evaluation after verification",
            "Planned 3-D flow analysis after independent validation",
        ],
        "not_suitable_for": [
            "Current aerodynamic evaluation (integration unavailable)",
            "Design sign-off without independent validation",
            "Rapid parametric sweeps",
        ],
    },
}


@dataclass
class FidelityResult:
    """Standardised result container for any fidelity level."""

    # ── Identification ──────────────────────────────────────────────────────
    fidelity:        FidelityLevel
    design_params:   Dict[str, float]
    condition:       Optional[Dict[str, float]] = None   # operating point

    # ── Primary aerodynamic outputs ─────────────────────────────────────────
    Cl:              Optional[float] = None
    Cd:              Optional[float] = None
    Cm:              Optional[float] = None
    downforce_N:     Optional[float] = None
    drag_N:          Optional[float] = None
    efficiency:      Optional[float] = None
    Cl_Cd:           Optional[float] = None

    # ── Uncertainty / confidence ─────────────────────────────────────────────
    Cl_uncertainty:  Optional[float] = None   # ±1σ or interval half-width
    Cd_uncertainty:  Optional[float] = None
    confidence:      float = 0.0              # [0, 1]  global confidence score
    trust_label:     str   = "unset"          # "high" | "moderate" | "low" | "extrapolation"

    # ── Run metadata ──────────────────────────────────────────────────────────
    converged:       bool  = False
    stall_flag:      bool  = False
    solver_time_s:   float = 0.0
    run_id:          Optional[str] = None
    artifact_dir:    Optional[str] = None
    notes:           List[str] = field(default_factory=list)

    # ── Extras (pressure, BL, mesh info …) ──────────────────────────────────
    extras:          Dict[str, Any] = field(default_factory=dict)

    @property
    def fidelity_label(self) -> str:
        return FIDELITY_LABELS[self.fidelity]["short"]

    @property
    def badge_color(self) -> str:
        return FIDELITY_LABELS[self.fidelity]["badge_color"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fidelity":        self.fidelity.value,
            "fidelity_label":  self.fidelity_label,
            "badge_color":     self.badge_color,
            "design_params":   self.design_params,
            "condition":       self.condition,
            "Cl":              self.Cl,
            "Cd":              self.Cd,
            "Cm":              self.Cm,
            "downforce_N":     self.downforce_N,
            "drag_N":          self.drag_N,
            "efficiency":      self.efficiency,
            "Cl_Cd":           self.Cl_Cd,
            "Cl_uncertainty":  self.Cl_uncertainty,
            "Cd_uncertainty":  self.Cd_uncertainty,
            "confidence":      self.confidence,
            "trust_label":     self.trust_label,
            "converged":       self.converged,
            "stall_flag":      self.stall_flag,
            "solver_time_s":   self.solver_time_s,
            "run_id":          self.run_id,
            "artifact_dir":    self.artifact_dir,
            "notes":           self.notes,
            "extras":          self.extras,
        }


class FidelityEvaluator:
    """
    Abstract base class for fidelity-level evaluators.
    Concrete subclasses implement `evaluate()`.
    """

    level: FidelityLevel = NotImplemented

    def evaluate(
        self,
        design_params: Dict[str, float],
        condition: Optional[Dict[str, float]] = None,
    ) -> FidelityResult:
        raise NotImplementedError

    def _base_result(
        self,
        design_params: Dict[str, float],
        condition: Optional[Dict[str, float]],
    ) -> FidelityResult:
        return FidelityResult(
            fidelity=self.level,
            design_params=design_params,
            condition=condition,
        )
