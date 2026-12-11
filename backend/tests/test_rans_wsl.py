"""WSL launcher failures (wsl.exe itself, not the solver) are retried; solver failures are not.
Offline: subprocess.run is faked. Regression for the 2026-12-10 R3 seed-1 crash (UTF-16 NUL in a path)."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from fidelity import rans


def _proc(code, out="", err=""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


@pytest.fixture
def fake(monkeypatch):
    """Scripted subprocess.run: wslpath and bash calls pop from separate queues; records bash calls."""
    state = SimpleNamespace(paths=[], runs=[], bash_calls=0, on_success=None)

    def run(args, **kw):
        assert kw.get("env", {}).get("WSL_UTF8") == "1"
        if "wslpath" in args:
            return state.paths.pop(0)
        state.bash_calls += 1
        r = state.runs.pop(0)
        if r.returncode == 0 and state.on_success:
            state.on_success()
        return r

    monkeypatch.setattr(rans.subprocess, "run", run)
    monkeypatch.setattr(rans, "WSL_RETRY_WAIT", 0)
    monkeypatch.setattr(rans.time, "sleep", lambda s: None)
    monkeypatch.setattr(rans, "summarize", lambda d: dict(ok=(d / "forceCoeffs.dat").exists()))
    return state


def test_wslpath_rejects_error_text_and_retries(fake):
    fake.paths = [_proc(4294967295, "E\0r\0r\0o\0r\0"), _proc(0, "/mnt/c/case\n")]
    assert rans._wslpath("C:/case", wait=0) == "/mnt/c/case"


def test_wslpath_gives_up_with_clear_error(fake):
    fake.paths = [_proc(4294967295, "E\0r\0r\0")] * 3
    with pytest.raises(RuntimeError, match="wslpath failed 3 times"):
        rans._wslpath("C:/case", wait=0)


def test_launcher_failure_is_retried_and_recorded(fake, tmp_path):
    (tmp_path / "forceCoeffs.dat").write_text("stale")          # left by a failed attempt: must be cleared
    fake.paths = [_proc(0, "/mnt/c/x")] * 2
    fake.runs = [_proc(4294967295, "", "Catastrophic failure"), _proc(0)]
    fake.on_success = lambda: (tmp_path / "forceCoeffs.dat").write_text("fresh")
    s = rans.run_case(tmp_path)
    assert fake.bash_calls == 2 and s["exit"] == 0 and s["ok"]
    assert (tmp_path / "forceCoeffs.dat").read_text() == "fresh"
    assert "Catastrophic failure" in s["launch_errors"][0]
    assert json.loads((tmp_path / "result.json").read_text())["launch_errors"]


def test_solver_failure_is_not_retried(fake, tmp_path):
    fake.paths = [_proc(0, "/mnt/c/x")]
    fake.runs = [_proc(1, "", "FOAM FATAL ERROR")]
    s = rans.run_case(tmp_path)
    assert fake.bash_calls == 1 and s["exit"] == 1 and "launch_errors" not in s


def test_persistent_launcher_failure_ends_as_failure(fake, tmp_path):
    fake.paths = [_proc(0, "/mnt/c/x")] * 3
    fake.runs = [_proc(-1)] * 3
    s = rans.run_case(tmp_path)
    assert fake.bash_calls == 3 and not s["ok"] and len(s["launch_errors"]) == 3
