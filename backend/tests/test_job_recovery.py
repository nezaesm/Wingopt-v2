"""Abrupt process death exercises the production worker watchdog and recovery."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs import JobManager


def _alive(pid):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(handle, 0) == 0x102
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # An orphan zombie has exited even if the container's init has not reaped it.
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists() and stat.read_text().rsplit(")", 1)[1].strip().startswith("Z"):
        return False
    return True


def _until(predicate, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    assert predicate(), "Timed out waiting for the recovery condition"


def test_abrupt_parent_death_interrupts_orphan_and_preserves_restored_success(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    root = tmp_path / "jobs"
    marker = tmp_path / "manager-ready.json"
    worker = tmp_path / "production_worker_wrapper.py"
    # Replace only the analysis handler. Lifecycle, request/response artifacts,
    # and the watchdog are the actual production job_worker implementation.
    worker.write_text(f'''import json, os, pathlib, sys, time, types
sys.path.insert(0, {str(backend)!r})
from flask import Flask, jsonify, request
app = Flask(__name__)
@app.post("/design/evaluate")
def evaluate():
    if request.get_json().get("slow"):
        (pathlib.Path(sys.argv[1]) / sys.argv[2] / "entered").write_text(str(os.getpid()))
        time.sleep(30)
    return jsonify(value=91)
module = types.ModuleType("main")
module.app = app
sys.modules["main"] = module
from job_worker import main
main()
''', encoding="utf-8")
    harness = tmp_path / "manager_harness.py"
    harness.write_text(f'''import json, pathlib, sys, time
sys.path.insert(0, {str(backend)!r})
from jobs import JobManager
manager = JobManager({str(root)!r}, worker_path={str(worker)!r}, timeout_s=60)
def spec(slow):
    return {{"path":"/design/evaluate", "method":"POST", "json":{{"slow":slow}}, "query":{{}}}}
success = manager.wait(manager.submit(spec(False))["run_id"])
assert success["status"] == "succeeded", success
pending = manager.submit(spec(True))
marker = pathlib.Path({str(marker)!r})
temporary = marker.with_suffix(".tmp")
temporary.write_text(json.dumps({{"success":success, "pending":pending,
    "pid":manager._processes[pending["run_id"]].pid}}))
temporary.replace(marker)
time.sleep(120)
''', encoding="utf-8")
    orphan_pid = None
    recovered = None
    with (tmp_path / "harness.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-B", str(harness)], stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            _until(lambda: marker.exists() or process.poll() is not None, 20)
            assert process.poll() is None, (tmp_path / "harness.log").read_text()
            saved = json.loads(marker.read_text())
            orphan_pid = saved["pid"]
            pending_id = saved["pending"]["run_id"]
            _until(lambda: (root / pending_id / "entered").exists())
            assert _alive(orphan_pid)
            process.kill()  # No JobManager.close or Python exit handlers.
            process.wait(timeout=5)
            assert _alive(orphan_pid), "Worker should still be running before recovery"
            recovered = JobManager(root, worker_path=worker)
            _until(lambda: not _alive(orphan_pid), 5)
            interrupted = recovered.get(pending_id)
            assert interrupted["status"] == "interrupted"
            assert interrupted["result"] is None
            assert not (root / pending_id / "response.json").exists()
            assert recovered.get(saved["success"]["run_id"])["result"] == saved["success"]["result"]
            recovered.close()
            recovered = None
            restored_root = tmp_path / "restored"
            shutil.copytree(root, restored_root)
            recovered = JobManager(restored_root, worker_path=worker)
            assert recovered.get(saved["success"]["run_id"])["result"] == saved["success"]["result"]
            assert recovered.get(pending_id)["status"] == "interrupted"
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            if recovered is not None:
                recovered.close()
            if orphan_pid is not None and _alive(orphan_pid):
                os.kill(orphan_pid, signal.SIGTERM)
                _until(lambda: not _alive(orphan_pid), 5)
