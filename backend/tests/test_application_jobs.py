"""Step 9 fault injection, persistence and public API acceptance checks."""
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs import JobError, JobManager


@pytest.fixture
def worker(tmp_path):
    path = tmp_path / "fixture_worker.py"
    path.write_text('''import json, pathlib, sys, time
p = pathlib.Path(sys.argv[1]) / sys.argv[2]
spec = json.loads((p / "request.json").read_text())
print("fixture run", sys.argv[2], flush=True)
if spec.get("mode") == "crash": sys.exit(7)
if spec.get("mode") == "hang": time.sleep(20)
if spec.get("mode") == "missing": sys.exit(0)
if spec.get("mode") == "overflow":
    (p / "response.json").write_text('{"status_code":200,"body":{"value":1e999}}')
    sys.exit(0)
body = {"value": spec.get("value", 3)}
if spec.get("mode") == "nonfinite": body["value"] = float("nan")
if spec.get("mode") == "badshape": body = []
if spec.get("mode") == "large": body["value"] = "x" * (2 * 1024 * 1024)
if spec.get("status", 200) >= 400: body = {"error": "fixture rejection"}
(p / "response.json").write_text(json.dumps({"status_code": spec.get("status", 200), "body": body}))
''', encoding="utf-8")
    return path


@pytest.fixture
def service(tmp_path, worker):
    manager = JobManager(tmp_path / "jobs", worker_path=worker, timeout_s=4)
    yield manager
    manager.close()


def test_success_isolated_results_logs_and_bad_ids(service):
    first = service.submit({"value": 11})
    second = service.submit({"value": 22})
    assert first["run_id"] != second["run_id"]
    for job, value in [(first, 11), (second, 22)]:
        result = service.wait(job["run_id"])
        assert result["status"] == "succeeded"
        assert result["result"]["body"]["value"] == value
        assert job["run_id"] in (service.root / job["run_id"] / "run.log").read_text()
    for run_id in ("../jobs", "x", "A" * 32):
        with pytest.raises(JobError) as caught:
            service.get(run_id)
        assert caught.value.status == 400
    with pytest.raises(JobError) as caught:
        service.get("0" * 32)
    assert caught.value.status == 404


@pytest.mark.parametrize("spec", [{"mode": "crash"}, {"mode": "missing"}, {"mode": "nonfinite"},
                                     {"mode": "badshape"}, {"mode": "large"}, {"mode": "overflow"}, {"status": 302}])
def test_worker_failures_cannot_succeed(service, spec):
    job = service.submit(spec)
    result = service.wait(job["run_id"])
    assert result["status"] == "failed"
    assert result["result"] is None


def test_http_failure_preserved(service):
    result = service.wait(service.submit({"status": 422})["run_id"])
    assert result["status"] == "failed"
    assert result["status_code"] == 422
    assert result["result"]["body"] == {"error": "fixture rejection"}


@pytest.mark.parametrize("damage", ["missing", "modified"])
def test_damaged_results_never_serve_success(service, damage):
    job = service.wait(service.submit({})["run_id"])
    path = service.root / job["run_id"] / "response.json"
    if damage == "missing":
        path.unlink()
    else:
        path.write_text('{"status_code":200,"body":{"value":99}}')
    result = service.get(job["run_id"])
    assert result["status"] == "failed" and result["result"] is None


def test_capacity_cancel_and_immutable_terminal(service):
    jobs = [service.submit({"mode": "hang"}) for _ in range(2)]
    with pytest.raises(JobError) as caught:
        service.submit({})
    assert caught.value.status == 429
    for job in jobs:
        assert service.cancel(job["run_id"])["status"] == "cancelled"
        assert service.wait(job["run_id"])["result"] is None
    job = service.wait(service.submit({})["run_id"])
    assert service.cancel(job["run_id"])["status"] == "succeeded"


def test_timeout_kills_process(tmp_path, worker):
    manager = JobManager(tmp_path / "timeout", worker_path=worker, timeout_s=0.15)
    try:
        job = manager.submit({"mode": "hang"})
        process = manager._processes[job["run_id"]]
        result = manager.wait(job["run_id"])
        assert result["status"] == "timed_out" and result["status_code"] == 504
        assert result["result"] is None and process.poll() is not None
    finally:
        manager.close()


def test_owner_lock_and_storage_limit(tmp_path, worker):
    manager = JobManager(tmp_path / "limited", worker_path=worker, max_jobs=1)
    try:
        with pytest.raises(JobError) as caught:
            JobManager(manager.root)
        assert caught.value.status == 503
        manager.wait(manager.submit({})["run_id"])
        with pytest.raises(JobError) as caught:
            manager.submit({})
        assert caught.value.status == 503
    finally:
        manager.close()


def test_restart_backup_restore_and_rollback(tmp_path, worker):
    root = tmp_path / "original"
    manager = JobManager(root, worker_path=worker)
    success = manager.wait(manager.submit({"value": 91})["run_id"])
    interrupted = manager.submit({"mode": "hang"})
    manager.close()
    # Simulate the persisted state left by abrupt death, including a stale output.
    with sqlite3.connect(root / "jobs.sqlite3") as db:
        db.execute("UPDATE jobs SET status='running' WHERE run_id=?", (interrupted["run_id"],))
    (root / interrupted["run_id"] / "response.json").write_text('{"status_code":200,"body":{"value":99}}')
    backup = tmp_path / "backup"
    shutil.copytree(root, backup)
    before = {p.relative_to(backup): p.read_bytes() for p in backup.rglob('*') if p.is_file()}
    restored = tmp_path / "restored"
    shutil.copytree(backup, restored)
    resumed = JobManager(restored, worker_path=worker)
    try:
        assert resumed.get(success["run_id"])["result"] == success["result"]
        stale = resumed.get(interrupted["run_id"])
        assert stale["status"] == "interrupted" and stale["result"] is None
        assert resumed.wait(resumed.submit({})["run_id"])["status"] == "succeeded"
    finally:
        resumed.close()
    # Rollback chooses the untouched backup; reopening never promotes unfinished work.
    assert before == {p.relative_to(backup): p.read_bytes() for p in backup.rglob('*') if p.is_file()}
    rollback = JobManager(backup, worker_path=worker)
    try:
        assert rollback.get(success["run_id"])["status"] == "succeeded"
        assert rollback.get(interrupted["run_id"])["status"] == "interrupted"
    finally:
        rollback.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    import main
    import app_hardening
    instance = JobManager(tmp_path / "api", timeout_s=30)
    monkeypatch.setattr(app_hardening, "_manager", instance)
    main.app.config.update(TESTING=True, RATELIMIT_ENABLED=False)
    yield main.app.test_client()
    instance.close()


@pytest.mark.parametrize("value", [True, 2.5, 0, 201, "oops", "3.5", None])
def test_strict_counts_rejected_before_launch(client, value):
    response = client.post("/design/sweep", json={"n_points": value})
    assert response.status_code == 400
    assert "X-WingOpt-Run-ID" not in response.headers


@pytest.mark.parametrize("path,payload", [("/jobs", []), ("/jobs", {"operation": "optimize"}),
    ("/jobs", {"operation": "evaluate", "payload": {"camber_pct": True}}),
    ("/jobs", {"operation": "evaluate", "payload": []}),
    ("/jobs", {"operation": "sweep", "payload": {"params": None}}),
    ("/fidelity/evaluate", {"condition": []})])
def test_bad_inputs_json_errors(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 400 and "error" in response.get_json()


def test_body_limit_malformed_json_duplicate_query(client):
    assert client.post("/jobs", data="x" * 17000, content_type="application/json").status_code == 413
    response = client.post("/design/evaluate", data="{", content_type="application/json")
    assert response.status_code == 400 and response.is_json
    assert client.get("/sensitivity?n_points=2&n_points=3").status_code == 400


def test_real_async_worker_and_legacy_shape(client):
    import app_hardening
    response = client.post("/jobs", json={"operation": "evaluate", "payload": {}})
    assert response.status_code == 202
    run_id = response.get_json()["run_id"]
    completed = app_hardening.manager().wait(run_id)
    assert completed["status"] == "succeeded", completed
    body = client.get(response.headers["Location"]).get_json()["result"]["body"]
    assert body["metrics"]["validated"] is False
    assert body["metrics"]["solver_version"] == "L0-4"
    assert body["qualification"]["numerical_status"] == "passed"
    assert body["qualification"]["applicability_status"] == "unqualified"
    assert body["qualification"]["optimization_eligible"] is False
    legacy = client.post("/design/evaluate", json={})
    assert legacy.status_code == 200
    assert legacy.get_json() == body
    assert legacy.headers["X-WingOpt-Run-ID"] != run_id
    assert client.delete("/jobs/" + run_id).get_json()["status"] == "succeeded"


def test_stalled_sweep_fails_instead_of_successful_curve(client):
    import app_hardening
    response = client.post("/design/sweep", json={"aoa_start": -10, "aoa_end": 0, "n_points": 3})
    assert response.status_code == 422
    assert "sweep" not in response.get_json()
    assert app_hardening.manager().get(response.headers["X-WingOpt-Run-ID"])["status"] == "failed"


@pytest.mark.parametrize("fault", ["exception", "nonfinite", "missing", "stall", "convergence"])
def test_injected_solver_failures_are_not_success(client, monkeypatch, fault):
    import main
    monkeypatch.setitem(main.app.config, "WINGOPT_INLINE_WORKER", True)
    def broken(*args, **kwargs):
        if fault == "exception":
            raise RuntimeError("injected failure")
        record = {"Cl": 1, "Cd": 1, "downforce_N": 1, "drag_N": 1, "efficiency": 1, "converged": True}
        if fault == "nonfinite": record["drag_N"] = float("nan")
        if fault == "missing": del record["Cl"]
        if fault == "stall": record["stall_flag"] = True
        if fault == "convergence": record["converged"] = False
        return record
    monkeypatch.setattr(main, "evaluate_design", broken)
    response = client.post("/design/evaluate", json={})
    assert response.status_code in (422, 500)
    assert set(response.get_json()) == {"error", "code", "qualification"}
    assert response.get_json()["qualification"]["numerical_status"] == "failed"
    assert response.get_json()["qualification"]["trusted"] is False


def test_deferred_methods_remain_closed(client):
    assert client.post("/optimize", json={}).status_code == 409
    assert client.post("/jobs", json={"operation": "fidelity", "payload": {"level": 1}}).status_code == 409
    assert client.post("/upload/geometry", json={}).status_code == 409
