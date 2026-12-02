"""Bounded execution for existing L0 routes and durable asynchronous jobs."""
import atexit
import functools
import json
import os
from pathlib import Path
import threading

from flask import jsonify, request
from werkzeug.exceptions import HTTPException
from engineering_case import CaseInputError, CaseUnavailableError, normalize_inputs, resolve_inputs, finite_number

OPERATIONS = {
    "ml": ("predict", "/predict", "POST"),
    "ml_uncertain": ("predict_uncertain", "/predict/uncertain", "POST"),
    "vlm": ("analyze_3d", "/design/analyze-3d", "POST"),
    "optimization": ("run_live_optimization", "/optimization/run", "POST"),
    "evaluate": ("evaluate", "/design/evaluate", "POST"),
    "baseline": ("get_baseline", "/design/baseline", "GET"),
    "sweep": ("polar_sweep", "/design/sweep", "POST"),
    "sensitivity": ("sensitivity", "/sensitivity", "GET"),
    "sensitivity_all": ("sensitivity_all", "/sensitivity/all", "GET"),
    "fidelity": ("fidelity_evaluate", "/fidelity/evaluate", "POST"),
    "multi_condition": ("multi_condition_evaluate", "/fidelity/multi-condition", "POST"),
}
_manager = None
_manager_lock = threading.Lock()


def manager():
    global _manager
    with _manager_lock:
        if _manager is None:
            from jobs import JobManager
            root = os.environ.get("WINGOPT_JOB_ROOT", str(Path(__file__).parent / "runtime" / "jobs"))
            _manager = JobManager(root)
            atexit.register(_manager.close)
        return _manager


def _fields(data, allowed):
    if not isinstance(data, dict) or set(data) - set(allowed):
        raise CaseInputError("Request must be an object containing only supported fields.")


def _count(data, default, maximum):
    value = data.get("n_points", default)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise CaseInputError("n_points must be an integer.")
    try:
        count = int(value)
    except ValueError:
        raise CaseInputError("n_points must be an integer.") from None
    if not 2 <= count <= maximum:
        raise CaseInputError(f"n_points must be in [2, {maximum}].")


def prepare(operation, payload=None, query=None):
    """Validate before reserving a process; worker routes repeat contract checks."""
    from config import PARAM_NAMES, DESIGN_VARIABLES
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise CaseInputError("Unsupported job operation.")
    _, path, method = OPERATIONS[operation]
    payload = {} if payload is None else payload
    query = {} if query is None else query
    if not isinstance(payload, dict) or not isinstance(query, dict):
        raise CaseInputError("payload and query must be objects.")
    if method == "POST":
        _fields(query, ())
    else:
        _fields(payload, ())
    if operation in {"ml", "ml_uncertain"}:
        from models.live import prepare_request
        prepare_request(payload)
    elif operation == "vlm":
        from analysis.study_vlm import prepare_request
        prepare_request(payload)
    elif operation == "optimization":
        from optimization.live import prepare_request
        prepare_request(payload)
    elif operation == "evaluate":
        if payload.get('mode') == 'design-sandbox-v1':
            from sandbox import prepare_comparison
            prepare_comparison(payload)
        else:
            normalize_inputs(payload, nominal=True)
    elif operation in {"sweep", "fidelity", "multi_condition"}:
        allowed = {"sweep": ("params", "aoa_start", "aoa_end", "n_points"),
                   "fidelity": ("params", "condition", "level"),
                   "multi_condition": ("params", "condition_set", "level")}[operation]
        _fields(payload, allowed)
        if "params" in payload and not isinstance(payload["params"], dict):
            raise CaseInputError("params must be an object.")
        params = normalize_inputs(payload.get("params", {}), nominal=True)
        if operation == "sweep":
            start = finite_number(payload.get("aoa_start", -10), "aoa_start")
            end = finite_number(payload.get("aoa_end", 0), "aoa_end")
            if not -10 <= start <= end <= 0:
                raise CaseInputError("Sweep incidence must satisfy -10 <= start <= end <= 0.")
            _count(payload, 17, 200)
        else:
            level = payload.get("level", 0)
            if isinstance(level, bool) or not isinstance(level, int) or level not in (0, 1, 2):
                raise CaseInputError("level must be 0, 1, or 2.")
            if level != 0:
                raise CaseUnavailableError("CFD remains unavailable; only L0 jobs are supported.")
            if operation == "fidelity":
                if "condition" in payload and not isinstance(payload["condition"], dict):
                    raise CaseInputError("condition must be an object.")
                resolve_inputs(params, payload.get("condition"))
            elif payload.get("condition_set", "study_envelope") != "study_envelope":
                raise CaseInputError("Only study_envelope is supported.")
    elif operation == "baseline":
        _fields(query, ())
    elif operation == "sensitivity":
        _fields(query, {"param", "n_points"} | {"base_" + name for name in PARAM_NAMES})
        if query.get("param", "aoa_deg") not in DESIGN_VARIABLES:
            raise CaseInputError("Unknown parameter name.")
        normalize_inputs({name: query["base_" + name] for name in PARAM_NAMES if "base_" + name in query}, nominal=True)
        _count(query, 20, 100)
    else:
        _fields(query, ("n_points",))
        _count(query, 15, 50)
    spec = {"path": path, "method": method, "json": payload if method == "POST" else None, "query": query}
    # Reject nonfinite JSON even in otherwise inactive fields.
    try:
        encoded = json.dumps(spec, allow_nan=False)
    except (ValueError, TypeError):
        raise CaseInputError("Job input must be finite JSON.") from None
    if len(encoded.encode()) > 16384:
        raise CaseInputError("Job input exceeds 16 KiB.")
    return spec


def install_hardening(app):
    from jobs import JobError
    app.config["MAX_CONTENT_LENGTH"] = 16384

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return jsonify(error=exc.description), exc.code

    @app.errorhandler(JobError)
    def job_error(exc):
        return jsonify(error=str(exc)), exc.status

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        app.logger.exception("Unhandled request failure")
        return jsonify(error="Request failed. Check server logs."), 500

    def sync_wrapper(operation, original):
        @functools.wraps(original)
        def run():
            if app.config.get("WINGOPT_INLINE_WORKER", False):
                return original()
            if any(len(request.args.getlist(k)) != 1 for k in request.args):
                raise CaseInputError("Duplicate query parameters are unsupported.")
            payload = request.get_json() if request.method == "POST" else {}
            if not isinstance(payload, dict):
                raise CaseInputError("Request body must be a JSON object.")
            spec = prepare(operation, payload, request.args.to_dict())
            job = manager().submit(spec)
            completed = manager().wait(job["run_id"])
            result = completed.get("result")
            if result is not None:
                response = jsonify(result["body"])
                response.status_code = result["status_code"]
            else:
                response = jsonify(error=completed.get("error") or "Analysis did not complete.", run_id=job["run_id"])
                response.status_code = completed.get("status_code", 500)
            response.headers["X-WingOpt-Run-ID"] = job["run_id"]
            response.headers["Link"] = f'</jobs/{job["run_id"]}>; rel="status"'
            return response
        return run

    for operation, (endpoint, _, _) in OPERATIONS.items():
        app.view_functions[endpoint] = sync_wrapper(operation, app.view_functions[endpoint])

    @app.post("/jobs")
    def submit_job():
        data = request.get_json()
        _fields(data, ("operation", "payload", "query"))
        spec = prepare(data.get("operation"), data.get("payload", {}), data.get("query", {}))
        job = manager().submit(spec)
        response = jsonify(job)
        response.status_code = 202
        response.headers["Location"] = f'/jobs/{job["run_id"]}'
        return response

    @app.get("/jobs/<run_id>")
    def get_job(run_id):
        return jsonify(manager().get(run_id))

    @app.delete("/jobs/<run_id>")
    def cancel_job(run_id):
        return jsonify(manager().cancel(run_id))

    @app.after_request
    def response_headers(response):
        response.headers["Access-Control-Expose-Headers"] = "X-WingOpt-Run-ID, Link, Location"
        response.headers["Cache-Control"] = "no-store"
        return response
