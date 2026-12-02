"""Isolated L0 request worker. Never starts a web server or accepts arbitrary paths."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time


def main():
    root, run_id = Path(sys.argv[1]), sys.argv[2]
    directory = root / run_id

    def watch():
        while True:
            try:
                with sqlite3.connect(root / "jobs.sqlite3", timeout=2) as connection:
                    row = connection.execute("SELECT status, deadline FROM jobs WHERE run_id=?", (run_id,)).fetchone()
                if row is None or row[0] != "running" or time.time() >= row[1]:
                    os._exit(2)
            except Exception:
                os._exit(3)
            time.sleep(0.25)

    threading.Thread(target=watch, daemon=True).start()
    from main import app
    from app_hardening import OPERATIONS
    app.config["WINGOPT_INLINE_WORKER"] = True
    app.config["RATELIMIT_ENABLED"] = False
    spec = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    if (spec.get("path"), spec.get("method")) not in {(p, m) for _, p, m in OPERATIONS.values()}:
        raise ValueError("Unsupported worker request")
    with app.test_client() as client:
        response = client.open(spec["path"], method=spec["method"], json=spec["json"], query_string=spec["query"])
        body = response.get_json()
        if not isinstance(body, dict):
            raise ValueError("Worker response must be a JSON object")
        encoded = json.dumps({"status_code": response.status_code, "body": body}, allow_nan=False)
        if len(encoded.encode()) > 2 * 1024 * 1024:
            raise ValueError("Worker response too large")
        temporary = directory / "response.tmp"
        temporary.write_text(encoded, encoding="utf-8")
        temporary.replace(directory / "response.json")


if __name__ == "__main__":
    main()
