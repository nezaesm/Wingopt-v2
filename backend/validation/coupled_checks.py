"""Validation runs for the coupled L0 solver (fidelity/coupled.py).

    python -B validation/coupled_checks.py heights    # baseline at every thesis height vs S-A
    python -B validation/coupled_checks.py stability  # 200 random designs at h/c 0.1
    python -B validation/coupled_checks.py starts     # same answer from different initial guesses
    python -B validation/coupled_checks.py xfoil      # 40 random shapes vs XFOIL 6.99 (free air, WSL)

Outputs go to backend/results/coupled_checks/ (git-ignored). Nothing here is calibrated.
"""
import csv
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fidelity.coupled import solve_coupled  # noqa: E402
from geometry.cst import contour  # noqa: E402

RE = 462000
N_PTS = 140
OUT = ROOT / "results" / "coupled_checks"
# Zerihan thesis, 2D Spalart-Allmaras downforce coefficient, baseline section
SA = {0.671: 1.052, 0.448: 1.174, 0.313: 1.320, 0.224: 1.475, 0.179: 1.565, 0.134: 1.604, 0.09: 1.539}
WORKERS = 6


def random_designs(n, seed):
    """Spec v3 ranges: CST changes +-0.02 on both sides, incidence 1.5-5.5 deg."""
    rng = np.random.default_rng(seed)
    return [dict(ds=rng.uniform(-0.02, 0.02, 5).tolist(), dp=rng.uniform(-0.02, 0.02, 5).tolist(),
                 inc=float(rng.uniform(1.5, 5.5))) for _ in range(n)]


def in_ground(h, ds=(0,) * 5, dp=(0,) * 5, inc=None):
    kw = {} if inc is None else {"incidence_deg": inc}
    c = contour(N_PTS, ds, dp, **kw)
    c[:, 1] += h - c[:, 1].min()
    return c


def free_air_upright(ds, dp):
    """Chord-aligned, suction side up, counter-clockwise from the TE (XFOIL's convention)."""
    c = contour(N_PTS, ds, dp, incidence_deg=0.0) * [1, -1]
    return c[::-1].copy()


def _ground_case(args):
    h, d, n_bl, start = args
    t = time.time()
    r = solve_coupled(in_ground(h, d["ds"], d["dp"], d.get("inc")), RE, ground=True, n_bl=n_bl, start=start)
    return dict(h=h, n_bl=n_bl, start=start, cl=-r.cl, cd=r.cd, ok=bool(r.converged), it=r.iterations,
                x_sep=r.x_sep, sec=round(time.time() - t, 1), **d)


def _pool(cases):
    with ProcessPoolExecutor(WORKERS) as ex:
        return list(ex.map(_ground_case, cases))


def _save(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(rows, indent=1, default=float))


def heights():
    """Baseline section at every thesis height, 800 BL stations (the resolution used for the pass marks)."""
    base = dict(ds=[0] * 5, dp=[0] * 5)
    rows = _pool([(h, base, 800, 0.5) for h in SA])
    _save("heights", rows)
    print(f"{'h/c':>6} {'S-A':>6} {'L0':>7} {'error':>7}")
    for r in rows:
        v = SA[r["h"]]
        res = f"{r['cl']:7.3f} {100 * (r['cl'] / v - 1):+6.1f}%" if r["ok"] else f"{'no conv':>7}"
        print(f"{r['h']:6.3f} {v:6.3f} {res}")


def stability():
    """The 200 random designs used for pass mark 4, at h/c 0.1 (0.2 and 0.4 already passed 200/200)."""
    ds = random_designs(200, seed=1)
    rows = _pool([(0.1, d, 800, 0.5) for d in ds])
    _save("stability_h0.1", rows)
    bad = [r for r in rows if not r["ok"]]
    print(f"h/c 0.1: {len(rows) - len(bad)}/{len(rows)} converged")
    if bad:
        print(f"   failed: incidence median {np.median([r['inc'] for r in bad]):.2f} deg "
              f"(all designs {np.median([r['inc'] for r in rows]):.2f}); "
              f"separated {sum(r['x_sep'] is not None for r in bad)}/{len(bad)}")


def starts():
    """Same converged answer from four initial guesses (0, 0.5, 1, 1.5 x uncoupled mass defect)."""
    ds = [dict(ds=[0] * 5, dp=[0] * 5)] + random_designs(10, seed=2)
    guesses = (0.0, 0.5, 1.0, 1.5)
    cases = [(h, d, 800, s) for h in (0.448, 0.224, 0.134) for d in ds for s in guesses]
    rows = _pool(cases)
    _save("starts", rows)
    worst, failed = 0.0, 0
    for k in range(0, len(rows), len(guesses)):
        cls = [r["cl"] for r in rows[k:k + len(guesses)] if r["ok"]]
        failed += len(guesses) - len(cls)
        if len(cls) > 1:
            worst = max(worst, (max(cls) - min(cls)) / np.mean(cls))
    print(f"largest Cl spread across starting guesses: {100 * worst:.3f}%; non-converged runs {failed}/{len(rows)}")


# --- XFOIL ---------------------------------------------------------------------------------------

def _wsl_path(p):
    return subprocess.run(["wsl", "-e", "wslpath", "-a", str(p)], capture_output=True, text=True).stdout.strip()


def _xfoil(work, name, xy, alpha):
    np.savetxt(work / f"{name}.dat", xy, fmt="%.7f", header=name, comments="")
    (work / f"{name}.pol").unlink(missing_ok=True)
    cmd = "\n".join(["PLOP", "G F", "", f"LOAD {name}.dat", "PANE", "OPER", f"VISC {RE}", "ITER 300", "VPAR", "XTR 0.1 0.1", "",
                     "PACC", f"{name}.pol", "", f"ALFA {alpha:.4f}", "", "QUIT", ""])
    (work / f"{name}.in").write_text(cmd, newline="\n")
    script = f'cd "{_wsl_path(work)}" && LD_PRELOAD=$HOME/nofpe.so timeout 120 xfoil < {name}.in > {name}.log 2>&1'
    subprocess.run(["wsl", "-e", "bash", "-c", script], capture_output=True)
    pol = work / f"{name}.pol"
    lines = pol.read_text().splitlines() if pol.exists() else []
    dash = next((i for i, l in enumerate(lines) if l.strip().startswith("---")), len(lines))
    rows = [l.split() for l in lines[dash + 1:] if l.strip()]
    return (float(rows[-1][1]), float(rows[-1][2])) if rows else (np.nan, np.nan)


def _free_case(args):
    k, d = args
    t = time.time()
    r = solve_coupled(free_air_upright(d["ds"], d["dp"]), RE, alpha=d["inc"])
    return dict(k=k, cl=r.cl, cd=r.cd, ok=bool(r.converged), x_sep=r.x_sep, sec=round(time.time() - t, 1), **d)


def xfoil():
    from scipy.stats import spearmanr

    work = OUT / "xfoil"
    work.mkdir(parents=True, exist_ok=True)
    base = dict(ds=[0] * 5, dp=[0] * 5, inc=3.4536)
    ds = [base] + random_designs(40, seed=3)
    with ProcessPoolExecutor(WORKERS) as ex:
        l0 = list(ex.map(_free_case, enumerate(ds)))
    rows = []
    for r, d in zip(l0, ds):
        xcl, xcd = _xfoil(work, f"d{r['k']:02d}", free_air_upright(d["ds"], d["dp"]), d["inc"])
        rows.append({**r, "xf_cl": xcl, "xf_cd": xcd})
    _save("xfoil", rows)
    with open(OUT / "xfoil.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["k", "inc", "cl", "xf_cl", "cd", "xf_cd", "ok", "x_sep"], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    b = rows[0]
    print(f"baseline: L0 cl {b['cl']:.4f} XFOIL {b['xf_cl']:.4f} ({100 * (b['cl'] / b['xf_cl'] - 1):+.1f}%), "
          f"cd {b['cd']:.5f} vs {b['xf_cd']:.5f} ({100 * (b['cd'] / b['xf_cd'] - 1):+.1f}%)")
    rnd = rows[1:]
    both = [r for r in rnd if r["ok"] and np.isfinite(r["xf_cl"])]
    print(f"random: {len(both)}/{len(rnd)} usable (L0 converged {sum(r['ok'] for r in rnd)}, "
          f"XFOIL converged {sum(np.isfinite(r['xf_cl']) for r in rnd)})")
    if len(both) < 3:
        return
    cl = np.array([[r["cl"], r["xf_cl"]] for r in both])
    cd = np.array([[r["cd"], r["xf_cd"]] for r in both])
    ld = cl / cd
    for name, a in (("Cl", cl), ("Cd", cd), ("L/D", ld)):
        e = 100 * (a[:, 0] / a[:, 1] - 1)
        print(f"{name:>4}: error median {np.median(e):+.1f}%, mean |err| {np.abs(e).mean():.1f}%, "
              f"worst {e[np.argmax(np.abs(e))]:+.1f}%, Spearman {spearmanr(a[:, 0], a[:, 1])[0]:.3f}")
    top = lambda v: set(np.argsort(-v)[:10])
    print(f"top-10 L/D overlap: {len(top(ld[:, 0]) & top(ld[:, 1]))}/10")


if __name__ == "__main__":
    {"heights": heights, "stability": stability, "starts": starts, "xfoil": xfoil}[sys.argv[1]]()
