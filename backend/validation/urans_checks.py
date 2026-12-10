"""URANS check at h/c 0.1: is the steady window mean a usable stand-in for the time average?

    python -B validation/urans_checks.py smoke    # d07: steady + 0.3 time units of URANS: setup and cost check
    python -B validation/urans_checks.py run      # the three cases below (hours; pause with results/urans/STOP)
    python -B validation/urans_checks.py report

Why (user decision 2026-12-09): in Step 4, 9 of 12 steady SST runs at h/c 0.1 hit the iteration cap with the
forces oscillating (Cl band ~4.5-4.9 %, Cd ~17-18 % peak to peak), so E at h/c 0.1 is not trusted until this
check is done.

STATUS 2026-12-09: BLOCKED on the mesh; no URANS result yet. What was tried, on d07 (coarse, SST, restart from
the steady solution):
- adjustable dt at Courant <= 1: stable, but dt ~3.4e-5 (~4 s per step) -> about 13 days for 30 time units;
- fixed dt 0.01, backward, 3 outer correctors: stable for ~12 steps, then a growing sawtooth (Cd doubling per step);
- fixed dt 0.01, Euler, 3 outer correctors: diverged by step 10;
- fixed dt 0.01, Euler, up to 20 outer correctors with residual control: diverged in the first step.
Cause: Courant mean 0.09 but max ~291, in the wall-layer slivers (~1.4e-5) on the blunt TE face and the
fans round its corners. Dropping those layers gave max non-orthogonality 170 deg (invalid mesh).
Next: build a TE topology with no slivers (e.g. a short structured block behind the blunt TE, or layers on
the TE face with a coarser first cell), re-run the steady case on it, then URANS at dt ~0.01.
The plan below stands once the mesh allows it: each case gets a steady run AND a URANS run (restarted from it)
on the same mesh; the verdict compares the two. Time unit chord / U; first third of the run is start-up.

Cases (from results/rank/designs.json), fixed before running:
- d07, 1.66 deg: Step 4 steady run settled (control: URANS should reproduce it).
- d00 baseline, 3.45 deg: steady run oscillated. The downforce target at h/c 0.1 comes from this design.
- d04, 3.38 deg: steady run oscillated, ranked last of the random designs on L1 L/D.

Acceptance, fixed before running: for each case that oscillates in steady, |steady window mean / URANS time
mean - 1| on L/D <= 2 % (about half the L1 L/D gap between neighbouring designs at h/c 0.1) => steady SST with
the window mean is accepted for optimization at h/c 0.1. Otherwise h/c 0.1 needs URANS (or a reduced claim).
A case that settles in steady must agree within 1 %, or the URANS setup itself is suspect.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fidelity import rans  # noqa: E402
from validation import rank_checks as R  # noqa: E402

OUT = ROOT / "results" / "urans"
H = 0.1
CASES = ("d07", "d00", "d04")     # control first: a broken setup shows up before the long runs
END_TIME = 20.0
DT = 0.01
TOL_LD, TOL_CONTROL = 0.02, 0.01
SPEC = rans.MeshSpec(level=R.LEVEL)   # replace with the URANS-capable TE mesh once it exists


def _design(i):
    return next(d for d in R.load_designs() if d["id"] == i)


def steady_name(i):
    return f"{i}_h{H:.3f}_SST_L{R.LEVEL:.3f}_umesh"


def urans_name(i, tag=""):
    return f"{i}_h{H:.3f}_SST_URANS_umesh{tag}"


def _load(name):
    f = OUT / name / "result.json"
    return json.loads(f.read_text()) if f.exists() else None


def _steady(i):
    """Steady SST on the no-TE-layer mesh (run if missing)."""
    r = _load(steady_name(i))
    if r is None:
        d = _design(i)
        c = OUT / steady_name(i)
        rans.write_case(c, R.geometry(d, H), R.MODEL, SPEC, meta=dict(design=i, h_target=H, test="urans-steady"))
        r = rans.run_case(c)
        print(f"  {c.name}: downforce {r.get('downforce', float('nan')):.4f} cd {r.get('cd', float('nan')):.5f} "
              f"steady {r['steady']} its {r.get('iterations')} cells {r.get('cells')} mesh_ok {r.get('mesh_ok')} "
              f"max_nonortho {r.get('max_nonortho')} {r.get('clock_s')} s", flush=True)
    return r


def _urans(i, end, tag=""):
    c = OUT / urans_name(i, tag)
    rans.write_urans_case(c, steady_name(i), R.geometry(_design(i), H), end_time=end, dt=DT,
                          meta=dict(design=i, h_target=H, test="urans"))
    t_skip = end / 3 if not tag else 0.0
    r = rans.run_case(c, timeout=16 * 3600, summary_fn=lambda d: rans.summarize_transient(d, t_skip=t_skip))
    print(f"  {c.name}: downforce {r.get('downforce', float('nan')):.4f} cd {r.get('cd', float('nan')):.5f} "
          f"ok {r.get('ok')} end {r.get('end')} St {r.get('freq')} cl_std {r.get('cl_std')} "
          f"halves cl {r.get('cl_halves')} cd {r.get('cd_halves')} {r.get('clock_s')} s", flush=True)
    return r


def smoke():
    _steady("d07")
    _urans("d07", 0.3, "_smoke")


def run():
    for i in CASES:
        if _load(urans_name(i)):
            continue
        if (OUT / "STOP").exists():
            print(f"STOP file found: paused before {i}. Delete results/urans/STOP and rerun.", flush=True)
            sys.exit(0)
        _steady(i)
        _urans(i, END_TIME)
    report()


def report():
    print(f"URANS check at h/c {H} (SST, coarse, URANS mesh). Accept steady window mean if |dL/D| <= "
          f"{100 * TOL_LD:.0f} % where steady oscillates, <= {100 * TOL_CONTROL:.0f} % where it settles.")
    verdicts = []
    for i in CASES:
        s, u = _load(steady_name(i)), _load(urans_name(i))
        old = json.loads((R.OUT / R.case_name(_design(i), H) / "result.json").read_text())
        if s:
            print(f"  {i} steady, Step 4 mesh vs URANS mesh: downforce {old['downforce']:.4f} vs "
                  f"{s['downforce']:.4f} ({100 * (s['downforce'] / old['downforce'] - 1):+.2f}%), cd {old['cd']:.5f} vs "
                  f"{s['cd']:.5f} ({100 * (s['cd'] / old['cd'] - 1):+.2f}%), steady {old['steady']} / {s['steady']}")
        if not (s and u and u.get("ok")):
            print(f"  {i}: URANS {'incomplete' if u else 'not run'}")
            continue
        ld_s, ld_u = s["downforce"] / s["cd"], u["downforce"] / u["cd"]
        e = ld_s / ld_u - 1
        tol = TOL_CONTROL if s.get("steady") else TOL_LD
        ok = abs(e) <= tol
        verdicts.append(ok)
        print(f"  {i} ({'steady settled' if s.get('steady') else 'steady oscillated'}): downforce steady "
              f"{s['downforce']:.4f} URANS {u['downforce']:.4f} ({100 * (s['downforce'] / u['downforce'] - 1):+.2f}%); "
              f"cd {s['cd']:.5f} vs {u['cd']:.5f} ({100 * (s['cd'] / u['cd'] - 1):+.2f}%); "
              f"L/D {ld_s:.2f} vs {ld_u:.2f} ({100 * e:+.2f}%) {'pass' if ok else 'FAIL'}")
        print(f"      URANS: St {u.get('freq')}, Cl std {u['cl_std']:.4f}, Cd std {u['cd_std']:.5f}, "
              f"halves Cl {[round(v, 4) for v in u['cl_halves']]} Cd {[round(v, 5) for v in u['cd_halves']]}, "
              f"window {u['window']:.1f}, clock {u.get('clock_s')} s")
    if len(verdicts) == len(CASES):
        print(f"  VERDICT: {'steady SST window mean ACCEPTED at h/c 0.1' if all(verdicts) else 'steady window mean NOT accepted at h/c 0.1'}")


if __name__ == "__main__":
    {"smoke": smoke, "run": run, "report": report}[sys.argv[1]]()
