"""L1 (RANS) verification and validation, in the order the spec requires (v2 sections 4-5, roadmap R2).

    python -B validation/rans_checks.py gci        # 3-level mesh study, baseline, S-A, h/c 0.224 and 0.134
    python -B validation/rans_checks.py validate   # baseline at the 7 thesis heights, S-A and SST
    python -B validation/rans_checks.py report     # tables from whatever has finished

Runs are serial (each uses all WSL cores). A finished case (result.json, steady or not) is not rerun.
To pause cleanly: create results/rans/STOP (any content). The case in progress finishes, then the run
exits; delete STOP and start the same command again to continue.
Results: backend/results/rans/<case>/result.json (git-ignored).
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fidelity import rans  # noqa: E402
from geometry.cst import contour  # noqa: E402

OUT = ROOT / "results" / "rans"
N_PTS = 300
# Zerihan thesis Table 15, p. 179: midspan sectional Cl (downforce) — experiment, S-A, k-omega
REF = {0.671: (0.902, 1.052, 1.030), 0.448: (1.009, 1.174, 1.136), 0.313: (1.145, 1.320, 1.253),
       0.224: (1.286, 1.475, 1.352), 0.179: (1.362, 1.565, 1.393), 0.134: (1.385, 1.604, 1.386),
       0.090: (1.371, 1.539, 1.297)}
MODELS = {"SA": "SpalartAllmaras", "SST": "kOmegaSST"}
GCI_LEVELS = (1.4, 1.0, 1.4 ** -1)   # coarse, medium, fine; refinement ratio 1.4 (Celik et al. 2008: > 1.3)
GCI_HEIGHTS = (0.224, 0.134)          # attached, and separated near the force peak


def baseline(h):
    c = contour(N_PTS)
    c[:, 1] += h - c[:, 1].min()
    return c


def case_name(h, model, level):
    return f"base_h{h:.3f}_{model}_L{level:.3f}"


def run(h, model="SA", level=1.0):
    d = OUT / case_name(h, model, level)
    if (d / "result.json").exists():
        return json.loads((d / "result.json").read_text())
    if (OUT / "STOP").exists():
        print(f"STOP file found: paused before {d.name}. Delete results/rans/STOP and rerun to continue.", flush=True)
        sys.exit(0)
    rans.write_case(d, baseline(h), MODELS[model], rans.MeshSpec(level=level),
                    meta=dict(design="baseline", h_target=h))
    r = rans.run_case(d)
    print(f"  {d.name}: downforce {r.get('downforce', float('nan')):.4f} cd {r.get('cd', float('nan')):.5f} "
          f"steady {r['steady']} its {r.get('iterations')} cells {r.get('cells')} {r.get('clock_s')} s", flush=True)
    return r


def gci_table(phi, cells):
    """Celik et al. (2008) procedure. phi, cells ordered fine -> coarse. Returns dict or None."""
    h = [(1.0 / n) ** 0.5 for n in cells]             # 2D representative cell size
    r21, r32 = h[1] / h[0], h[2] / h[1]
    e21, e32 = phi[1] - phi[0], phi[2] - phi[1]
    if e21 == 0 or e32 == 0:
        return None
    s = np.sign(e32 / e21)
    p = 2.0
    for _ in range(100):
        q = np.log((r21 ** p - s) / (r32 ** p - s))
        p = abs(np.log(abs(e32 / e21)) + q) / np.log(r21)
    ext = (r21 ** p * phi[0] - phi[1]) / (r21 ** p - 1)
    ea21 = abs((phi[0] - phi[1]) / phi[0])
    return dict(p=float(p), oscillatory=bool(s < 0), extrapolated=float(ext),
                gci_fine=float(1.25 * ea21 / (r21 ** p - 1)), r21=r21, r32=r32)


def gci():
    for h in GCI_HEIGHTS:
        for level in GCI_LEVELS:
            run(h, "SA", level)
    report_gci()


def report_gci():
    print("Mesh study (S-A, baseline). GCI_fine per Celik et al. 2008.")
    for h in GCI_HEIGHTS:
        rs = [json.loads((OUT / case_name(h, "SA", l) / "result.json").read_text())
              if (OUT / case_name(h, "SA", l) / "result.json").exists() else None for l in GCI_LEVELS[::-1]]
        if any(r is None or not r.get("steady") for r in rs):
            print(f" h/c {h}: incomplete or unsteady: {[None if r is None else r.get('steady') for r in rs]}")
            continue
        cells = [r["cells"] for r in rs]
        for q in ("downforce", "cd"):
            phi = [r[q] for r in rs]
            g = gci_table(phi, cells)
            vals = " / ".join(f"{v:.4f}" for v in phi)
            if g:
                print(f" h/c {h} {q:>9}: fine/med/coarse {vals}; p {g['p']:.2f}"
                      f"{' (oscillatory)' if g['oscillatory'] else ''}; extrapolated {g['extrapolated']:.4f}; "
                      f"GCI_fine {100 * g['gci_fine']:.2f}%")
            else:
                print(f" h/c {h} {q:>9}: {vals}; no change between levels")
        print(f"   cells {cells}, y+ max fine {rs[0].get('yplus_max')}, clock {[r.get('clock_s') for r in rs]} s")


def validate():
    for model in ("SA", "SST"):
        for h in REF:
            run(h, model, 1.0)
    report_validation()


def report_validation():
    print("Validation vs Zerihan Table 15 (medium mesh). Pass (spec v2 s4, heights 0.448-0.090): |err| <= 20 % "
          "at each height; rise 0.448->0.134 within 32-42 %; peak at 0.134.")
    for model in ("SA", "SST"):
        rows = {}
        for h in REF:
            f = OUT / case_name(h, model, 1.0) / "result.json"
            rows[h] = json.loads(f.read_text()) if f.exists() else None
        print(f" {model}")
        for h, r in rows.items():
            exp, sa, kw = REF[h]
            if r is None:
                print(f"  {h:.3f}: not run")
                continue
            tag = "" if r.get("steady") else "  ** NOT STEADY: not a result **"
            print(f"  {h:.3f}: {r['downforce']:.3f}  vs exp {exp:.3f} ({100 * (r['downforce'] / exp - 1):+5.1f}%)  "
                  f"thesis S-A {sa:.3f} ({100 * (r['downforce'] / sa - 1):+5.1f}%)  k-w {kw:.3f}  "
                  f"cd {r['cd']:.4f}{tag}")
        val = {h: r["downforce"] for h, r in rows.items() if r and r.get("steady") and h <= 0.448}
        if len(val) == 6:
            errs = [abs(v / REF[h][0] - 1) for h, v in val.items()]
            rise = val[0.134] / val[0.448] - 1
            peak = max(val, key=val.get)
            rms = float(np.sqrt(np.mean(np.square(errs))))
            print(f"  max |err| {100 * max(errs):.1f}% ({'pass' if max(errs) <= 0.20 else 'FAIL'}); "
                  f"rise {100 * rise:.1f}% ({'pass' if 0.32 <= rise <= 0.42 else 'FAIL'}); "
                  f"peak at {peak} ({'pass' if peak == 0.134 else 'FAIL'}); RMS err {100 * rms:.1f}%")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "report":
        report_gci()
        report_validation()
    else:
        {"gci": gci, "validate": validate}[cmd]()
