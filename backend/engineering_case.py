"""Single source of truth for the WINGOPT-SE-001 input and units contract."""
import math
from collections.abc import Mapping

from config import (
    CASE_ID, CONTRACT_VERSION, BASELINE_PARAMS, PARAM_BOUNDS, DESIGN_VARIABLES,
    EVALUATION_AOA_BOUNDS, VELOCITY_BOUNDS, FREESTREAM_VELOCITY, AIR_DENSITY,
    KINEMATIC_VISCOSITY, REFERENCE_CHORD, REFERENCE_SPAN, REFERENCE_AREA,
    REFERENCE_ASPECT_RATIO,
)


class CaseInputError(ValueError):
    """Unsupported, inconsistent, or non-finite study input."""


class CaseUnavailableError(RuntimeError):
    """A legacy method has not yet adopted/verified this study."""


FIXED_INPUTS = {
    "chord_m": REFERENCE_CHORD, "span_m": REFERENCE_SPAN,
    "reference_area_m2": REFERENCE_AREA, "rho": AIR_DENSITY,
    "nu": KINEMATIC_VISCOSITY, "taper_ratio": 1.0,
    "sweep_deg": 0.0, "twist_deg": 0.0, "dihedral_deg": 0.0,
    "yaw_deg": 0.0, "flap_gap_pct": 0.0, "flap_overlap_pct": 0.0,
    "gurney_height_pct": 0.0,
}
CONDITION_KEYS = {"aoa_deg", "velocity_ms", "Re", "rho", "nu", "yaw_deg"}


def finite_number(value, name):
    if isinstance(value, bool):
        raise CaseInputError(f"{name} must be a finite number, not a boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise CaseInputError(f"{name} must be a finite number.") from None
    if not math.isfinite(number):
        raise CaseInputError(f"{name} must be finite.")
    return number


def normalize_inputs(data=None, *, nominal=False):
    if data is None:
        data = {}
    if not isinstance(data, Mapping):
        raise CaseInputError("Wing inputs must be a JSON object.")
    allowed = set(BASELINE_PARAMS) | set(FIXED_INPUTS) | {"velocity_ms", "Re", "ride_height_pct"}
    unknown = set(data) - allowed
    if unknown:
        raise CaseInputError(f"Unsupported inputs for {CASE_ID}: {', '.join(sorted(unknown))}.")
    if data.get("ride_height_pct") is not None:
        raise CaseInputError("Ride height/ground effect is unsupported; use null or omit it for free air.")
    params = {}
    for name, default in BASELINE_PARAMS.items():
        value = finite_number(data.get(name, default), name)
        lo, hi = PARAM_BOUNDS[name][:2]
        if name == "aoa_deg" and not nominal:
            lo, hi = EVALUATION_AOA_BOUNDS
        if not lo <= value <= hi:
            raise CaseInputError(f"{name} must be in [{lo}, {hi}] for {CASE_ID}; got {value}.")
        params[name] = value
    if params["camber_pct"] == 0:
        params["camber_pos_pct"] = 40.0
    for name, required in FIXED_INPUTS.items():
        if name in data and not math.isclose(finite_number(data[name], name), required, rel_tol=1e-10, abs_tol=1e-12):
            raise CaseInputError(f"{name} is fixed at {required} for {CASE_ID}.")
    velocity = finite_number(data.get("velocity_ms", FREESTREAM_VELOCITY), "velocity_ms")
    if not VELOCITY_BOUNDS[0] <= velocity <= VELOCITY_BOUNDS[1]:
        raise CaseInputError(f"velocity_ms must be in {VELOCITY_BOUNDS}.")
    reynolds = velocity * REFERENCE_CHORD / KINEMATIC_VISCOSITY
    if "Re" in data and not math.isclose(finite_number(data["Re"], "Re"), reynolds, rel_tol=1e-6):
        raise CaseInputError(f"Re is derived from V*c/nu ({reynolds:.6f}); do not vary it independently.")
    return {**params, "velocity_ms": velocity, "rho": AIR_DENSITY,
            "nu": KINEMATIC_VISCOSITY, "Re": reynolds}


def resolve_inputs(params, condition=None):
    base = normalize_inputs(params)
    if condition is None:
        return base
    if not isinstance(condition, Mapping):
        raise CaseInputError("condition must be an object.")
    unknown = set(condition) - CONDITION_KEYS
    if unknown:
        raise CaseInputError(f"Unsupported condition inputs: {', '.join(sorted(unknown))}.")
    # Derived Reynolds number must follow an overridden velocity.
    merged = {k: v for k, v in base.items() if k != "Re"}
    merged.update(condition)
    return normalize_inputs(merged)


def references(params):
    p = normalize_inputs(params)
    return {
        "case_id": CASE_ID, "contract_version": CONTRACT_VERSION,
        "chord_m": REFERENCE_CHORD, "span_m": REFERENCE_SPAN,
        "semi_span_m": REFERENCE_SPAN / 2, "reference_area_m2": REFERENCE_AREA,
        "aspect_ratio": REFERENCE_ASPECT_RATIO,
        "velocity_ms": p["velocity_ms"], "rho": p["rho"], "nu": p["nu"],
        "mu": p["rho"] * p["nu"], "Re": p["Re"],
        "q_Pa": 0.5 * p["rho"] * p["velocity_ms"] ** 2,
        "aoa_deg": p["aoa_deg"], "yaw_deg": 0.0, "ground_effect": False,
        "force_convention": "lift_N positive upward; downforce_N=-lift_N; drag_N positive resistance",
        "coefficient_reference": "Cl/Cd: section; CL/CD and Cl_3d/Cd_3d: whole wing",
    }


def case_definition():
    return {
        "case_id": CASE_ID, "contract_version": CONTRACT_VERSION,
        "baseline": BASELINE_PARAMS, "references": references(BASELINE_PARAMS),
        "bounds": {k: {"min": v[0], "max": v[1], "description": v[2], "unit": v[3]}
                   for k, v in PARAM_BOUNDS.items()},
        "design_variables": DESIGN_VARIABLES,
        "evaluation_aoa_bounds": EVALUATION_AOA_BOUNDS,
        "velocity_bounds": VELOCITY_BOUNDS,
    }


def require_supported_method(method):
    raise CaseUnavailableError(
        f"{method} is unavailable for {CASE_ID}: geometry/conditions and independent "
        "verification are pending. Use L0 conceptual analysis; see MVP_PLAN.txt."
    )
