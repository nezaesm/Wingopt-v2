"""Durable, bounded L0 jobs for one application process per storage root."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

ACTIVE = ("queued", "running")


class JobError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = self.status_code = status


def _strict_json(raw):
    def invalid(value):
        raise ValueError(f"Nonfinite JSON constant: {value}")
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Nonfinite JSON number")
        return number
    return json.loads(raw, parse_constant=invalid, parse_float=finite_float)


class JobManager:
    def __init__(self, root, timeout_s=60, max_active=2, max_jobs=1000, worker_path=None):
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("timeout_s must be positive and finite")
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 1
               for v in (max_active, max_jobs)):
            raise ValueError("Job limits must be positive integers")
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout_s, self.max_active, self.max_jobs = timeout_s, max_active, max_jobs
        self.worker_path = Path(worker_path or Path(__file__).with_name("job_worker.py")).resolve()
        self._lock = threading.RLock()
        self._processes, self._threads = {}, {}
        self._closed = False
        self._owner = (self.root / "owner.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                self._owner.seek(0)
                if not self._owner.read(1):
                    self._owner.write(b"0")
                    self._owner.flush()
                self._owner.seek(0)
                msvcrt.locking(self._owner.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._owner.close()
            raise JobError("Job storage already owned by another application process.", 503) from exc
        try:
            self._db = sqlite3.connect(self.root / "jobs.sqlite3", check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            with self._db:
                self._db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    run_id TEXT PRIMARY KEY, status TEXT NOT NULL, request TEXT NOT NULL,
                    result TEXT, result_sha256 TEXT, error TEXT,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL, deadline REAL NOT NULL
                )""")
                recovered = self._db.execute("""UPDATE jobs SET status='interrupted', error=?, updated_at=?
                    WHERE status IN ('queued','running')""",
                    ("Application restarted before completion.", time.time())).rowcount
            if recovered:
                # Existing watchdogs poll every 250 ms; let them observe interruption.
                time.sleep(0.3)
        except Exception:
            if hasattr(self, "_db"):
                self._db.close()
            self._owner.close()
            raise

    def _row(self, run_id):
        try:
            if uuid.UUID(hex=run_id).hex != run_id:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise JobError("Invalid run_id.") from None
        row = self._db.execute("SELECT * FROM jobs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise JobError("Run not found.", 404)
        return row

    def _finish(self, run_id, status, error=None, result=None, digest=None):
        with self._db:
            self._db.execute("""UPDATE jobs SET status=?, error=?, result=?, result_sha256=?,
                updated_at=? WHERE run_id=? AND status IN ('queued','running')""",
                (status, error, result, digest, time.time(), run_id))

    def _ensure_open(self):
        if self._closed:
            raise JobError("Job service is closed.", 503)

    def submit(self, spec):
        try:
            if not isinstance(spec, dict):
                raise ValueError
            request_json = json.dumps(spec, allow_nan=False)
        except (TypeError, ValueError):
            raise JobError("Job request must be a finite JSON object.") from None
        if len(request_json.encode("utf-8")) > 16 * 1024:
            raise JobError("Job request exceeds 16 KiB limit.", 413)
        with self._lock:
            self._ensure_open()
            count = self._db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            if count >= self.max_jobs:
                raise JobError("Job storage limit reached; archive completed runs offline.", 503)
            active = self._db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            if active >= self.max_active:
                raise JobError("Analysis capacity reached. Try again after an active run finishes.", 429)
            run_id, now = uuid.uuid4().hex, time.time()
            folder = self.root / run_id
            folder.mkdir()
            (folder / "request.json").write_text(request_json, encoding="utf-8")
            with self._db:
                self._db.execute("""INSERT INTO jobs
                    (run_id,status,request,created_at,updated_at,deadline)
                    VALUES (?,'running',?,?,?,?)""",
                    (run_id, request_json, now, now, now + self.timeout_s))
            log, proc = None, None
            try:
                log = (folder / "run.log").open("wb")
                env = os.environ.copy()
                env.update({name: "1" for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS",
                            "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS",
                            "VECLIB_MAXIMUM_THREADS")})
                proc = subprocess.Popen(
                    [sys.executable, "-B", str(self.worker_path), str(self.root), run_id],
                    stdout=log, stderr=subprocess.STDOUT, env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                self._processes[run_id] = proc
                thread = threading.Thread(target=self._supervise, args=(run_id, proc), daemon=True)
                self._threads[run_id] = thread
                thread.start()
            except Exception as exc:
                if proc is not None:
                    self._stop(proc)
                self._processes.pop(run_id, None)
                self._threads.pop(run_id, None)
                self._finish(run_id, "failed", f"Worker launch failed: {type(exc).__name__}.")
            finally:
                if log is not None:
                    log.close()
            return self.get(run_id)

    @staticmethod
    def _stop(proc):
        if proc.poll() is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        proc.wait()

    def _supervise(self, run_id, proc):
        try:
            try:
                remaining = max(0, self._row_deadline(run_id) - time.time())
                code = proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                self._stop(proc)
                with self._lock:
                    self._finish(run_id, "timed_out", "Analysis exceeded its time limit.")
                return
            with self._lock:
                row = self._row(run_id)
                if row["status"] not in ACTIVE:
                    return
                if time.time() >= row["deadline"]:
                    self._finish(run_id, "timed_out", "Analysis exceeded its time limit.")
                    return
                if code != 0:
                    self._finish(run_id, "failed", f"Worker exited with code {code}.")
                    return
                try:
                    raw = self._read_response(run_id)
                    response = _strict_json(raw)
                    status = response["status_code"]
                    if (isinstance(status, bool) or not isinstance(status, int)
                            or not 200 <= status <= 599 or not isinstance(response["body"], dict)):
                        raise ValueError("Invalid response envelope")
                    if 300 <= status < 400 or (status < 300 and "error" in response["body"]):
                        raise ValueError("Unexpected redirect or error in successful response")
                    if status >= 400:
                        self._finish(run_id, "failed", str(response["body"].get("error", "Analysis failed."))[:1000],
                                     result=json.dumps(response, allow_nan=False),
                                     digest=hashlib.sha256(raw).hexdigest())
                    else:
                        self._finish(run_id, "succeeded", result=json.dumps(response, allow_nan=False),
                                     digest=hashlib.sha256(raw).hexdigest())
                except Exception:
                    self._finish(run_id, "failed", "Worker result missing or invalid.")
        except Exception:
            with self._lock:
                self._finish(run_id, "failed", "Job supervisor failed.")
        finally:
            with self._lock:
                self._processes.pop(run_id, None)

    def _row_deadline(self, run_id):
        with self._lock:
            return self._row(run_id)["deadline"]

    def _read_response(self, run_id):
        with (self.root / run_id / "response.json").open("rb") as source:
            raw = source.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("Response exceeds 2 MB limit")
        return raw

    def get(self, run_id):
        with self._lock:
            self._ensure_open()
            row = self._row(run_id)
            record = {key: row[key] for key in
                      ("run_id", "status", "created_at", "updated_at", "deadline", "error")}
            record["result"] = None
            record["status_code"] = {"failed": 500, "timed_out": 504, "cancelled": 409,
                                     "interrupted": 409}.get(row["status"], 200)
            if row["status"] == "succeeded" and row["result"] is None:
                record.update(status="failed", status_code=500, error="Stored result missing or corrupt.")
            if row["status"] in ("succeeded", "failed") and row["result"] is not None:
                try:
                    raw = self._read_response(run_id)
                    result = _strict_json(raw)
                    if hashlib.sha256(raw).hexdigest() != row["result_sha256"] or result != _strict_json(row["result"]):
                        raise ValueError("Integrity mismatch")
                    record["result"] = result
                    record["status_code"] = result["status_code"]
                except Exception:
                    # Preserve terminal history, but never serve damaged evidence as success.
                    record.update(status="failed", status_code=500, error="Stored result missing or corrupt.")
            return record

    def cancel(self, run_id):
        with self._lock:
            self._ensure_open()
            self._row(run_id)
            self._finish(run_id, "cancelled", "Cancelled by request.")
            proc = self._processes.get(run_id)
            if proc is not None:
                self._stop(proc)
            return self.get(run_id)

    def wait(self, run_id):
        with self._lock:
            self._ensure_open()
            self._row(run_id)
            thread = self._threads.get(run_id)
        if thread is not None:
            thread.join()
        return self.get(run_id)

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for run_id, proc in list(self._processes.items()):
                self._finish(run_id, "interrupted", "Application stopped before completion.")
                self._stop(proc)
        for thread in list(self._threads.values()):
            thread.join()
        with self._lock:
            self._db.close()
            self._owner.close()
