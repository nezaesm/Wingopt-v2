"""Single-fidelity constrained Bayesian optimization of the section (spec v4 section 2 and its addendum).

    python -B optimization/sfbo.py preflight         # no solver: checks inputs, files, WSL, prints the plan and time
    python -B optimization/sfbo.py smoke             # 600-iteration L1 case: checks wall-shear sampling (~3 min)
    python -B optimization/sfbo.py reference         # re-evaluate the 9 oscillating Step 4 h/c 0.1 cases (~1 h)
    python -B optimization/sfbo.py l1 1              # L1 seed 1 (~4 h; pause with results/sfbo/STOP; resumable)
    python -B optimization/sfbo.py report            # best feasible design per run + the pre-set decision rules
    python -B optimization/sfbo.py dry 1 2 3 4 5     # L0 dry run of the loop (minutes; not results)

Problem (spec v2 + v3 + v4):
- 11 variables: 5 suction + 5 pressure CST changes in [-0.02, 0.02], incidence 1.5-5.5 deg.
- Maximize E = sum w_i (downforce / Cd)_i at h/c 0.1, 0.2, 0.4 with w = 0.3, 0.4, 0.3.
- Constraints: downforce_i >= the baseline's; suction-side x_sep_i >= min(spec limit, baseline x_sep_i)
  (spec v2 s6: 0.80 at 0.1, 0.95 at 0.2 and 0.4, replaced by the baseline's value where it separates earlier;
  attached counts as 1.0); max t/c >= 0.10 and the v3 curvature rule (checked before evaluation).
  Targets and limits come from the baseline evaluated by exactly the same pipeline (`reference`), not from
  typed-in numbers.
- Method: constrained expected improvement (EI x P(all margins >= 0) x P(solver succeeds)). GPs: Matern 5/2,
  ARD, white noise (absorbs the oscillating h/c 0.1 values); GP classifier for failures.
- L1 settings (spec v4 addendum): SST, coarse mesh, cap 4000 iterations, mean-stability stop (rans.MEAN_STOP_BO),
  wall shear sampled every 100 iterations so x_sep is a window mean like the forces.
- Budget 30 designs per seed. Seed 1 starts from the 12 Step 4 designs (already L1-evaluated; the 9 that
  oscillated at h/c 0.1 are re-evaluated there by `reference`), then 18 BO steps. Seeds >= 2: baseline + 9
  scrambled-Sobol designs, then 20 BO steps. State is saved after every design; a rerun continues.

Pre-set decision rules (fixed 2026-12-09, before any L1 optimization run; printed by `report`):
- GATE after seed 1: best feasible E gain over the baseline >= 1.5 % -> run seeds 2 and 3; otherwise stop the
  campaign and report "no significant gain within the +-0.02 space" with the binding constraints.
- SEEDS: after 3 seeds, run seeds 4 and 5 only if the best feasible E differs by more than 1 % across seeds.
- CLAIMS: only from finalist verification (each seed's best + baseline at 8000 iterations, 3 mesh levels,
  URANS at h/c 0.1). Numbers from these runs steer the search; they are not the reported result.
"""
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.stats import norm, qmc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fidelity import rans  # noqa: E402
from geometry.cst import BASE_INCIDENCE_DEG, inflections  # noqa: E402
from validation import rank_checks as R  # noqa: E402

OUT = ROOT / "results" / "sfbo"
REF = OUT / "reference"
HEIGHTS = (0.1, 0.2, 0.4)
WEIGHTS = {0.1: 0.3, 0.2: 0.4, 0.4: 0.3}
D_MAX, INC = 0.02, (1.5, 5.5)
TC_MIN = 0.10
XSEP_SPEC = {0.1: 0.80, 0.2: 0.95, 0.4: 0.95}               # spec v2 s6, before the baseline rule
BUDGET, N_SOBOL = 30, 9
N_CAND, N_LOCAL = 4096, 2048
L1_ITERATIONS = 4000       # window means at 4000 match 8000 within 0.06 % on L/D (9 capped Step 4 cases)
SHEAR_EVERY = 100
GATE_GAIN, SEED_SPREAD = 0.015, 0.01
MIN_PER_DESIGN = 13        # planning figure for L1 (minutes per design, 3 heights), from Step 4 timings


# --- design space --------------------------------------------------------------------------------

def to_design(u):
    u = np.asarray(u, float)
    d = (2 * u[:10] - 1) * D_MAX
    return dict(ds=d[:5].tolist(), dp=d[5:].tolist(), inc=float(INC[0] + u[10] * (INC[1] - INC[0])))


def to_u(d):
    return np.r_[np.asarray(d["ds"] + d["dp"], float) / (2 * D_MAX) + 0.5, (d["inc"] - INC[0]) / (INC[1] - INC[0])]


def baseline_u():
    return np.r_[np.full(10, 0.5), (BASE_INCIDENCE_DEG - INC[0]) / (INC[1] - INC[0])]


def geometry_ok(d):
    if R.max_tc(d) < TC_MIN:
        return False
    s, p = inflections(d["ds"], d["dp"])
    return s == 0 and p <= 1


# --- targets, limits, outcomes -------------------------------------------------------------------

def limits_from_baseline(base):
    """Downforce targets and x_sep limits from the baseline's results (same fidelity and pipeline)."""
    target = {h: base[h]["downforce"] for h in HEIGHTS if base[h].get("ok")}
    xsep = {h: min(XSEP_SPEC[h], 1.0 if base[h].get("x_sep") is None else base[h]["x_sep"])
            for h in HEIGHTS if base[h].get("ok")}
    return target, xsep


def outcome(per_height, target, xsep_limit):
    """per_height: {h: dict(downforce, cd, x_sep, ok)} -> E, margins (>= 0 is feasible), ok."""
    if not all(per_height[h].get("ok") for h in HEIGHTS):
        return dict(ok=False, E=None, margins=None, feasible=False)
    E = sum(WEIGHTS[h] * per_height[h]["downforce"] / per_height[h]["cd"] for h in HEIGHTS)
    margins = [per_height[h]["downforce"] / target[h] - 1 for h in HEIGHTS]
    margins += [(1.0 if per_height[h]["x_sep"] is None else per_height[h]["x_sep"]) - xsep_limit[h] for h in HEIGHTS]
    return dict(ok=True, E=float(E), margins=[float(m) for m in margins], feasible=bool(min(margins) >= -1e-12))


def _from_result(r):
    return dict(downforce=r.get("downforce"), cd=r.get("cd"), x_sep=r.get("x_sep"),
                ok=bool(r.get("ok") and r.get("mesh_ok", True)), steady=bool(r.get("steady")),
                x_sep_min=r.get("x_sep_min"), x_sep_max=r.get("x_sep_max"), stopped_by=r.get("stopped_by"))


# --- L1 evaluation ---------------------------------------------------------------------------------

def l1_case(case_dir, d, h, tag, level=R.LEVEL, iterations=L1_ITERATIONS, timeout=4 * 3600, model=R.MODEL):
    """Write and run one L1 case with the optimization settings (unless already finished).
    level / iterations differ from the search settings only in finalist verification."""
    c = Path(case_dir)
    if not (c / "result.json").exists():
        if (OUT / "STOP").exists():
            raise SystemExit(f"STOP file found: paused before {c.name}. Delete results/sfbo/STOP and rerun.")
        rans.write_case(c, R.geometry(d, h), model, rans.MeshSpec(level=level), iterations=iterations,
                        mean_stop=rans.MEAN_STOP_BO, shear_every=SHEAR_EVERY,
                        meta=dict(design=tag, h_target=h, test="sfbo"))
        r = rans.run_case(c, timeout=timeout)
        print(f"    {c.name}: downforce {r.get('downforce', float('nan')):.4f} cd {r.get('cd', float('nan')):.5f} "
              f"x_sep {r.get('x_sep')} ({r.get('x_sep_min')}-{r.get('x_sep_max')}) steady {r.get('steady')} "
              f"stopped_by {r.get('stopped_by')} its {r.get('iterations')} {r.get('clock_s')} s", flush=True)
    return _from_result(json.loads((c / "result.json").read_text()))


def step4_eval(d):
    """A Step 4 design's L1 results, consistent with the optimization pipeline: a Step 4 case that settled
    (band rule) is reused as is (for steady flow the last-iteration x_sep equals the window mean); one that
    kept oscillating is re-run with the optimization settings, in results/sfbo/reference."""
    out = {}
    for h in HEIGHTS:
        old = json.loads((R.OUT / R.case_name(d, h) / "result.json").read_text())
        out[h] = _from_result(old) if old.get("steady") else l1_case(REF / f"{d['id']}_h{h:.3f}", d, h, d["id"])
    return out


def l1_reference():
    """Baseline (Step 4 design d00) through the consistent pipeline -> (results, target, x_sep limit)."""
    base = step4_eval(next(d for d in R.load_designs() if d["id"] == "d00"))
    return (base,) + limits_from_baseline(base)


def reference():
    """Re-evaluate every Step 4 case that oscillated (all at h/c 0.1) with the optimization settings."""
    for d in R.load_designs():
        step4_eval(d)
    base, target, xsep = l1_reference()
    print(f"reference done. targets {target}  x_sep limits {xsep}")


class L0:
    name = "l0"

    def __init__(self):
        from validation.coupled_checks import _ground_case

        self._case = _ground_case
        self.pool = ProcessPoolExecutor(len(HEIGHTS))

    def __call__(self, d, tag):
        rows = list(self.pool.map(self._case, [(h, d, 800, 0.5) for h in HEIGHTS]))
        return {h: dict(downforce=r["cl"], cd=r["cd"], x_sep=r["x_sep"], ok=bool(r["ok"]), steady=True)
                for h, r in zip(HEIGHTS, rows)}


def l0_limits():
    """L0 dry run only: the L0 baseline at 0.2/0.4; L0 has no baseline at 0.1, so the L1 Step 4 values stand in."""
    d0 = next(d for d in R.load_designs() if d["id"] == "d00")
    old = json.loads((R.OUT / R.case_name(d0, 0.1) / "result.json").read_text())
    base = {h: dict(d0["L0"][f"{h:.3f}"]) for h in (0.2, 0.4)}
    base[0.1] = dict(downforce=old["downforce"], x_sep=old.get("x_sep"), ok=True)
    for h in (0.2, 0.4):
        base[h]["ok"] = bool(base[h]["ok"])
    return limits_from_baseline(base)


# --- surrogate and acquisition -------------------------------------------------------------------

def _gp(X, y):
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

    k = ConstantKernel(1.0, (1e-2, 1e2)) * Matern(np.full(X.shape[1], 0.5), (1e-2, 1e1), nu=2.5) \
        + WhiteKernel(1e-3, (1e-8, 1e-1))
    return GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=2, random_state=0).fit(X, y)


def acquisition(X, ok, E, M, feasible, C):
    """Constrained EI on candidates C (all in [0,1]^11). X, ok: all designs; E, M, feasible: solved ones."""
    import warnings

    warnings.filterwarnings("ignore")
    Xo = X[ok]
    pof = np.ones(len(C))
    for j in range(M.shape[1]):
        mu, sd = _gp(Xo, M[:, j]).predict(C, return_std=True)
        pof *= norm.cdf(mu / np.maximum(sd, 1e-9))
    if (~ok).any():
        from sklearn.gaussian_process import GaussianProcessClassifier
        from sklearn.gaussian_process.kernels import Matern as M52

        pof *= GaussianProcessClassifier(1.0 * M52(0.5, nu=2.5), random_state=0).fit(X, ok).predict_proba(C)[:, 1]
    if not feasible.any():
        return pof                                    # no feasible design yet: look for feasibility
    mu, sd = _gp(Xo, E).predict(C, return_std=True)
    best = E[feasible].max()
    z = (mu - best) / np.maximum(sd, 1e-9)
    ei = (mu - best) * norm.cdf(z) + sd * norm.pdf(z)
    return np.maximum(ei, 0) * pof


def candidates(rng, X_best, n_global=N_CAND, n_local=N_LOCAL):
    C = qmc.Sobol(11, scramble=True, seed=rng).random(n_global)
    if X_best is not None:
        C = np.vstack([C, np.clip(X_best + rng.normal(0, 0.05, (n_local, 11)), 0, 1)])
    return C


def _geo_filter(C, limit):
    keep = []
    for u in C:
        if geometry_ok(to_design(u)):
            keep.append(u)
            if len(keep) >= limit:
                break
    return np.array(keep)


# --- the loop ------------------------------------------------------------------------------------

def initial_designs(fidelity, seed):
    """[(u, how, design_or_None)]: seed 1 on L1 starts from the Step 4 designs; otherwise baseline + Sobol."""
    if fidelity == "l1" and seed == 1:
        return [(to_u(d), "step4", d) for d in R.load_designs()]
    init = [(baseline_u(), "baseline", None)]
    sob = qmc.Sobol(11, scramble=True, seed=seed)
    while len(init) < 1 + N_SOBOL:                    # the same Sobol designs every time for this seed
        u = sob.random(1)[0]
        if geometry_ok(to_design(u)):
            init.append((u, "sobol", None))
    return init


def run(fidelity, seed, budget=BUDGET, log=print):
    rd = OUT / f"{fidelity}_seed{seed}"
    rd.mkdir(parents=True, exist_ok=True)
    hf = rd / "history.json"
    hist = json.loads(hf.read_text()) if hf.exists() else []
    if fidelity == "l1":
        base, target, xsep = l1_reference()
        ev = None
    else:
        target, xsep = l0_limits()
        ev = L0()
    (rd / "limits.json").write_text(json.dumps(dict(target=target, x_sep_limit=xsep), indent=1))
    init = initial_designs(fidelity, seed)
    while len(hist) < budget:
        k = len(hist)
        t0 = time.time()
        if k < len(init):
            u, how, d = init[k]
            d = d or to_design(u)
        else:
            X = np.array([h["u"] for h in hist])
            ok = np.array([h["ok"] for h in hist])
            E = np.array([h["E"] for h in hist if h["ok"]])
            M = np.array([h["margins"] for h in hist if h["ok"]])
            feas = np.array([h["feasible"] for h in hist if h["ok"]])
            rng = np.random.default_rng([seed, k])        # reproducible on resume
            best = X[ok][np.argmax(np.where(feas, E, -np.inf))] if feas.any() else None
            C = _geo_filter(candidates(rng, best), 3000)
            u, how = C[int(np.argmax(acquisition(X, ok, E, M, feas, C)))], "bo"
            d = to_design(u)
        tag = f"s{seed}e{k:02d}"   # unique across seeds: the WSL solver folder is named after the case
        if fidelity == "l1":
            if how == "step4":
                per = step4_eval(d)
            elif how == "baseline":
                per = base
            else:
                per = {h: l1_case(rd / f"{tag}_h{h:.3f}", d, h, tag) for h in HEIGHTS}
        else:
            per = ev(d, tag)
        o = outcome(per, target, xsep)
        hist.append(dict(k=k, how=how, u=[float(v) for v in u], design={k_: d[k_] for k_ in ("ds", "dp", "inc")},
                         source=d.get("id"), **o, per_height={str(h): v for h, v in per.items()},
                         sec=round(time.time() - t0, 1)))
        hf.write_text(json.dumps(hist, indent=1))
        bestE = max([h["E"] for h in hist if h["feasible"]], default=None)
        log(f"  {fidelity} seed {seed} {tag} {how:>8}: E {o['E'] if o['E'] is None else round(o['E'], 2)} "
            f"feasible {o['feasible']} ok {o['ok']} inc {d['inc']:.2f}  best feasible E "
            f"{None if bestE is None else round(bestE, 2)}  ({hist[-1]['sec']} s)", flush=True)
    if ev is not None:
        ev.pool.shutdown()
    return hist


def report():
    runs = {}
    for hf in sorted(OUT.glob("*_seed*/history.json")):
        hist = json.loads(hf.read_text())
        feas = [h for h in hist if h["feasible"]]
        base = next((h for h in hist if h["how"] == "baseline" or h.get("source") == "d00"), None)
        print(f"{hf.parent.name}: {len(hist)} designs, {sum(h['ok'] for h in hist)} solved, {len(feas)} feasible; "
              f"baseline E {None if not base or base['E'] is None else round(base['E'], 2)}"
              f"{'' if not base else ' (not solved)' if base['E'] is None else ' (feasible)' if base['feasible'] else ' (NOT feasible: check limits)'}")
        if feas:
            b = max(feas, key=lambda h: h["E"])
            at = [b["u"][i] for i in range(10)]
            gain = None if not base or base["E"] is None else b["E"] / base["E"] - 1
            runs[hf.parent.name] = (b["E"], gain)
            names = ["DF0.1", "DF0.2", "DF0.4", "xs0.1", "xs0.2", "xs0.4"]
            print(f"   best {b['k']:>2} ({b['how']}): E {b['E']:.2f}"
                  f"{'' if gain is None else f' ({100 * gain:+.2f}% vs baseline)'}, inc {b['design']['inc']:.2f}, "
                  f"binding: {', '.join(n for n, m in zip(names, b['margins']) if m < 0.01) or 'none'}; "
                  f"CST changes at a bound: {sum(1 for v in at if v < 0.02 or v > 0.98)}/10")
    l1 = {k: v for k, v in runs.items() if k.startswith("l1_")}
    if "l1_seed1" in l1 and l1["l1_seed1"][1] is not None:
        g = l1["l1_seed1"][1]
        print(f"GATE (pre-set): seed 1 gain {100 * g:+.2f}% {'>=' if g >= GATE_GAIN else '<'} {100 * GATE_GAIN:.1f}% -> "
              f"{'run seeds 2 and 3' if g >= GATE_GAIN else 'stop the campaign; report no significant gain'}")
    if len(l1) >= 3:
        Es = [v[0] for v in l1.values()]
        spread = max(Es) / min(Es) - 1
        print(f"SEEDS (pre-set): best-E spread {100 * spread:.2f}% over {len(l1)} seeds -> "
              f"{'run seeds 4 and 5' if spread > SEED_SPREAD and len(l1) < 5 else 'enough seeds'}")
    print("CLAIMS: only from finalist verification (8000 iterations, 3 mesh levels, URANS at h/c 0.1).")


# --- checks before the L1 campaign ---------------------------------------------------------------

def preflight():
    """No solver. Everything the L1 campaign depends on, plus the plan and time estimate."""
    ok = True

    def check(cond, msg):
        nonlocal ok
        ok &= bool(cond)
        print(f"  [{'ok' if cond else 'FAIL'}] {msg}")

    ds = R.load_designs()
    check(len(ds) == 12, "Step 4 designs.json has 12 designs")
    redo = []
    for d in ds:
        check(np.all((to_u(d) >= -1e-9) & (to_u(d) <= 1 + 1e-9)), f"{d['id']} inside the design bounds")
        check(geometry_ok(d), f"{d['id']} passes t/c and curvature")
        for h in HEIGHTS:
            f = R.OUT / R.case_name(d, h) / "result.json"
            check(f.exists(), f"{d['id']} h/c {h} Step 4 result present")
            if f.exists() and not json.loads(f.read_text()).get("steady"):
                if not (REF / f"{d['id']}_h{h:.3f}" / "result.json").exists():
                    redo.append(f"{d['id']} h/c {h}")
    check(rans.mean_stable([1.0] * 1500, [1.0] * 1500, 500, 2e-4), "mean-stability rule (unit level)")
    compile(rans.settle_script(rans.MEAN_STOP_BO), "settle.py", "exec")
    check("wingShear" in rans._system(R.MODEL, L1_ITERATIONS, rans.PROCS, SHEAR_EVERY)["controlDict"],
          "controlDict samples wall shear every 100 iterations")
    w = subprocess.run(["wsl", "-e", "bash", "-lc", "source /opt/openfoam14/etc/bashrc >/dev/null 2>&1; "
                        "command -v foamRun gmsh >/dev/null && echo yes; df -BG ~ | tail -1 | awk '{print $4}'"],
                       capture_output=True, text=True, timeout=120)
    lines = w.stdout.replace("\0", "").split()
    check("yes" in lines, "WSL: OpenFOAM 14 (foamRun) and gmsh found")
    free = next((int(v.rstrip("G")) for v in lines if v.endswith("G")), 0)
    check(free >= 20, f"WSL free disk {free} GB (>= 20 GB)")
    check(shutil.disk_usage(ROOT).free / 1e9 >= 5, "Windows free disk >= 5 GB")
    smoke = OUT / "smoke" / "result.json"
    check(smoke.exists() and json.loads(smoke.read_text()).get("x_sep_n", 0) >= 1,
          "solver smoke test done and wall-shear snapshots read (run: sfbo.py smoke)")
    check(not (OUT / "STOP").exists(), "no STOP file")
    print(f"\n  Step 4 cases to re-run in `reference`: {len(redo)} ({', '.join(redo) or 'none'})")
    print(f"  Time: reference ~{len(redo) * 7} min; seed 1 = 18 new designs ~{18 * MIN_PER_DESIGN / 60:.1f} h; "
          f"seeds 2-3 = 29 new designs each ~{29 * MIN_PER_DESIGN / 60:.1f} h (only if the gate passes)")
    print(f"\n  PREFLIGHT {'PASSED' if ok else 'FAILED'}")
    return ok


def smoke():
    """Short L1 run (600 iterations, baseline at h/c 0.1) to check the wall-shear sampling end to end."""
    d0 = next(d for d in R.load_designs() if d["id"] == "d00")
    c = OUT / "smoke"
    rans.write_case(c, R.geometry(d0, 0.1), R.MODEL, rans.MeshSpec(level=R.LEVEL), iterations=600,
                    mean_stop=rans.MEAN_STOP_BO, shear_every=SHEAR_EVERY, meta=dict(design="d00", test="smoke"))
    r = rans.run_case(c)
    print(f"  smoke: ok {r.get('ok')} its {r.get('iterations')} x_sep {r.get('x_sep')} from {r.get('x_sep_from')} "
          f"n {r.get('x_sep_n')} range {r.get('x_sep_min')}-{r.get('x_sep_max')} {r.get('clock_s')} s")


def repair(seed, k):
    """Re-run the heights of design k whose L1 case failed in the launcher (wsl.exe exit outside 0-255, no
    solver run), then recompute its outcome in place. Refuses solver failures: those are results.
    Added 2026-12-10 after s1e20 h/c 0.4 was recorded as a failure by a transient WSL fault."""
    rd = OUT / f"l1_seed{seed}"
    hf = rd / "history.json"
    hist = json.loads(hf.read_text())
    e = hist[k]
    tag = f"s{seed}e{k:02d}"
    d = to_design(e["u"])
    assert all(abs(d[q] - e["design"][q]) < 1e-12 if np.isscalar(d[q]) else np.allclose(d[q], e["design"][q])
               for q in ("ds", "dp", "inc")), "design does not rebuild from u"
    bad = []
    for h in HEIGHTS:
        f = rd / f"{tag}_h{h:.3f}" / "result.json"
        r = json.loads(f.read_text())
        if not r.get("ok"):
            if not rans._launcher_failed(r.get("exit", 0)):
                raise SystemExit(f"{tag} h/c {h}: solver failure (exit {r.get('exit')}), not repairable")
            bad.append(h)
    if not bad:
        raise SystemExit(f"{tag}: nothing to repair")
    _, target, xsep = l1_reference()
    for h in bad:
        (rd / f"{tag}_h{h:.3f}" / "result.json").rename(rd / f"{tag}_h{h:.3f}" / "result_launcher_failure.json")
    per = {h: l1_case(rd / f"{tag}_h{h:.3f}", d, h, tag) for h in HEIGHTS}
    o = outcome(per, target, xsep)
    e.update(o, per_height={str(h): v for h, v in per.items()},
             repaired=f"h/c {', '.join(str(h) for h in bad)} re-run {time.strftime('%Y-%m-%d %H:%M')} after a "
                      f"wsl.exe launcher failure (no solver run); first record kept as result_launcher_failure.json")
    hf.write_text(json.dumps(hist, indent=1))
    print(f"  repaired {tag}: E {o['E'] if o['E'] is None else round(o['E'], 2)} feasible {o['feasible']} "
          f"ok {o['ok']}", flush=True)


# --- finalist verification (spec v4 Addendum A item 9; v2 safeguard 2): the only numbers claimed -----
#
#   python -B optimization/sfbo.py verify plan     # no solver: finalists, cases, time estimate
#   python -B optimization/sfbo.py verify run      # all cases (resumable; pause with results/sfbo/STOP)
#   python -B optimization/sfbo.py verify report   # E, GCI, gain vs baseline, claim test -> verify/report.json
#
# Rules fixed 2026-12-11, before any verification case was run:
# - Finalists: the baseline (d00) and the best feasible design of each finished L1 seed, as the search picked
#   it. The list is frozen in verify/finalists.json at the first `run`; a later seed does not change it.
# - Each finalist at h/c 0.1, 0.2, 0.4 on mesh levels 1.4 (the search mesh), 1.0, 0.714 (ratio 1.4, as the
#   2026-12 mesh study). SST, cap 8000 (search: 4000), same band and mean-stability stops, wall shear every
#   100 iterations. Order coarse -> medium -> fine, so an interrupted run leaves complete coarser levels.
# - Targets and x_sep limits on each level come from the baseline on that level (as in the search).
# - Mesh uncertainty U of a quantity (absolute, on the fine value): Celik et al. (2008) GCI_fine with safety
#   factor 1.25 and the observed order clipped to [0.5, 2]; if the three values converge oscillatorily or the
#   order cannot be computed, U = 1.25 x (max - min) of the three values.
# - CLAIM (v2 safeguard 2): gain dE = E_opt - E_base on the fine mesh > sqrt(U_E,base^2 + U_E,opt^2), and the
#   design meets every constraint on the fine mesh. Also reported, not part of the rule: U of dE itself,
#   per-height L/D gains, and how each case stopped. h/c 0.1 values are window means of an oscillating flow;
#   the URANS check there (spec v4 s3) is still blocked, so a claim carries that caveat. The model
#   cross-check with S-A (v2 safeguard 3) is not part of this command.

VERIFY = OUT / "verify"
VERIFY_LEVELS = (1.4, 1.0, 1.4 ** -1)        # coarse (search mesh), medium, fine
VERIFY_ITERATIONS = 8000
P_CLIP = (0.5, 2.0)
VERIFY_TIMEOUT = 10 * 3600       # fine mesh: up to ~2 s/it seen in the mesh study -> 8000 its ~4.5 h
SEC_PER_IT = {1.4: 0.14, 1.0: 0.37, 1.4 ** -1: 0.9}   # measured: seed runs, mesh study (2026-12-05..10)


def finalists():
    """[baseline, best feasible of each finished L1 seed], frozen at the first verification run."""
    f = VERIFY / "finalists.json"
    if f.exists():
        return json.loads(f.read_text())
    d0 = next(d for d in R.load_designs() if d["id"] == "d00")
    out = [dict(id="d00", ds=d0["ds"], dp=d0["dp"], inc=d0["inc"], source="baseline (Step 4 d00)")]
    for hf in sorted(OUT.glob("l1_seed*/history.json")):
        hist = json.loads(hf.read_text())
        if len(hist) < BUDGET:
            continue                                   # seed not finished
        b = max((h for h in hist if h["feasible"]), key=lambda h: h["E"], default=None)
        if b:
            seed = int(hf.parent.name.removeprefix("l1_seed"))
            out.append(dict(id=f"s{seed}e{b['k']:02d}", **b["design"],
                            source=f"{hf.parent.name} best feasible, search E {b['E']:.4f}"))
    return out


def verify_case_dir(fid, h, level):
    return VERIFY / f"v_{fid}_h{h:.3f}_L{level:.3f}"   # v_ prefix: WSL run folders stay distinct from search runs


def verify_plan():
    fs = finalists()
    print(f"Finalists ({len(fs)}): " + "; ".join(f"{f['id']} inc {f['inc']:.2f} ({f['source']})" for f in fs))
    todo = [(f["id"], h, l) for l in VERIFY_LEVELS for f in fs for h in HEIGHTS
            if not (verify_case_dir(f["id"], h, l) / "result.json").exists()]
    n = len(fs) * len(HEIGHTS) * len(VERIFY_LEVELS)
    print(f"Cases: {n} ({len(todo)} to run). Levels {[round(l, 3) for l in VERIFY_LEVELS]}, cap {VERIFY_ITERATIONS}.")
    for label, it01 in (("typical", 3000), ("worst", VERIFY_ITERATIONS)):
        # h/c 0.2 and 0.4 settle by ~1500 iterations; h/c 0.1 oscillates: mean stop ~2000-3000, or the cap
        sec = sum(SEC_PER_IT[l] * (it01 if h == 0.1 else 1500) for _, h, l in todo)
        print(f"  time, {label} (h/c 0.1 at {it01} its): ~{sec / 3600:.1f} h")
    return todo


def verify_run():
    VERIFY.mkdir(parents=True, exist_ok=True)
    fs = finalists()
    (VERIFY / "finalists.json").write_text(json.dumps(fs, indent=1))
    verify_plan()
    for level in VERIFY_LEVELS:
        for f in fs:
            for h in HEIGHTS:
                l1_case(verify_case_dir(f["id"], h, level), f, h, f"v_{f['id']}", level=level,
                        iterations=VERIFY_ITERATIONS, timeout=VERIFY_TIMEOUT)
        print(f"  level {level:.3f} done {time.strftime('%Y-%m-%d %H:%M')}", flush=True)
    verify_report()


def mesh_uncertainty(phi, cells):
    """phi, cells ordered fine -> coarse. Returns (U absolute on phi[0], how) per the rule above."""
    from validation.rans_checks import gci_table

    spread = 1.25 * (max(phi) - min(phi))
    try:
        with np.errstate(divide="ignore", invalid="ignore"):
            g = gci_table(list(phi), list(cells))
    except (ValueError, FloatingPointError, ZeroDivisionError):
        g = None
    if g is None or g["oscillatory"] or not np.isfinite(g["p"]):
        return float(spread), "spread"
    p = min(max(g["p"], P_CLIP[0]), P_CLIP[1])
    return float(1.25 * abs(phi[0] - phi[1]) / (g["r21"] ** p - 1)), f"gci p {g['p']:.2f}"


def verify_report():
    VERIFY.mkdir(parents=True, exist_ok=True)
    fs = finalists()
    res, cells = {}, {}
    for f in fs:
        for l in VERIFY_LEVELS:
            for h in HEIGHTS:
                p = verify_case_dir(f["id"], h, l) / "result.json"
                if p.exists():
                    r = json.loads(p.read_text())
                    res[f["id"], l, h] = dict(_from_result(r), iterations=r.get("iterations"))
                    cells[f["id"], l, h] = r.get("cells")
    base = fs[0]["id"]
    levels = [l for l in VERIFY_LEVELS if all((f["id"], l, h) in res for f in fs for h in HEIGHTS)]
    print(f"Finalist verification: {len(res)}/{len(fs) * 9} cases; complete levels {[round(l, 3) for l in levels]}")
    out = dict(finalists=fs, levels={}, designs={})
    for l in levels:
        target, xsep = limits_from_baseline({h: res[base, l, h] for h in HEIGHTS})
        out["levels"][f"{l:.3f}"] = lv = {}
        for f in fs:
            per = {h: res[f["id"], l, h] for h in HEIGHTS}
            o = outcome(per, target, xsep)
            lv[f["id"]] = dict(o, LD={str(h): per[h]["downforce"] / per[h]["cd"] for h in HEIGHTS if per[h]["ok"]},
                               stopped_by={str(h): per[h]["stopped_by"] for h in HEIGHTS},
                               cells=sum(cells[f["id"], l, h] or 0 for h in HEIGHTS))
            print(f"  L{l:.3f} {f['id']:>6}: E {o['E'] if o['E'] is None else round(o['E'], 3)} feasible {o['feasible']} "
                  f"margins {None if o['margins'] is None else [round(m, 4) for m in o['margins']]} "
                  f"stops {[per[h]['stopped_by'] for h in HEIGHTS]}")
    if len(levels) < 3:
        print("  Mesh uncertainty and the claim test need all 3 levels.")
        (VERIFY / "report.json").write_text(json.dumps(out, indent=1))
        return out
    fine = f"{VERIFY_LEVELS[-1]:.3f}"
    lv = [out["levels"][f"{l:.3f}"] for l in VERIFY_LEVELS[::-1]]          # fine -> coarse

    def unc(fid, key):
        phi = [x[fid][key] for x in lv]
        if any(v is None for v in phi):
            return None, "failed case"
        n = [x[fid]["cells"] for x in lv]
        return mesh_uncertainty(phi, n)

    UEb, howb = unc(base, "E")
    for f in fs:
        fid = f["id"]
        UE, how = unc(fid, "E")
        d = out["designs"][fid] = dict(E_fine=lv[0][fid]["E"], U_E=UE, U_E_how=how,
                                       feasible_fine=lv[0][fid]["feasible"])
        LDgain = {}
        for h in HEIGHTS:
            k = str(h)
            if all(k in x[fid]["LD"] and k in x[base]["LD"] for x in lv):
                LDgain[k] = lv[0][fid]["LD"][k] / lv[0][base]["LD"][k] - 1
        d["LD_gain_fine"] = LDgain
        print(f"  {fid:>6} fine: E {d['E_fine']} U_E {UE} ({how}); L/D gain by h/c "
              f"{ {k: f'{100 * v:+.2f}%' for k, v in LDgain.items()} }")
        if fid == base or d["E_fine"] is None or lv[0][base]["E"] is None or UE is None or UEb is None:
            continue
        dE = [x[fid]["E"] - x[base]["E"] for x in lv]
        n = [x[fid]["cells"] for x in lv]
        UdE, howdE = mesh_uncertainty(dE, n)
        bar = float(np.hypot(UE, UEb))
        claim = dE[0] > bar and d["feasible_fine"]
        d.update(dE_fine=dE[0], dE_by_level=dE[::-1], gain_fine=dE[0] / lv[0][base]["E"], bar_rss=bar,
                 U_dE=UdE, U_dE_how=howdE, claim=bool(claim))
        per_h = {}
        for h in HEIGHTS:                               # v2 safeguard 2: "report it at each ride height"
            k = str(h)
            if not all(k in x[fid]["LD"] and k in x[base]["LD"] for x in lv):
                continue
            lo, lb = [x[fid]["LD"][k] for x in lv], [x[base]["LD"][k] for x in lv]
            co = [cells[fid, l, h] for l in VERIFY_LEVELS[::-1]]
            cb = [cells[base, l, h] for l in VERIFY_LEVELS[::-1]]
            Uo, Ub = mesh_uncertainty(lo, co)[0], mesh_uncertainty(lb, cb)[0]
            dl = [a - b for a, b in zip(lo, lb)]
            per_h[k] = dict(dLD_fine=dl[0], gain_fine=dl[0] / lb[0], bar_rss=float(np.hypot(Uo, Ub)),
                            U_dLD=mesh_uncertainty(dl, co)[0], passes=bool(dl[0] > np.hypot(Uo, Ub)))
            print(f"  {fid:>6} h/c {h}: dL/D fine {dl[0]:+.3f} ({100 * dl[0] / lb[0]:+.2f}%) vs RSS bar "
                  f"{per_h[k]['bar_rss']:.3f} -> {'PASS' if per_h[k]['passes'] else 'FAIL'} "
                  f"(U of dL/D {per_h[k]['U_dLD']:.3f})")
        d["per_height_test"] = per_h
        print(f"  {fid:>6} CLAIM TEST: dE fine {dE[0]:+.3f} ({100 * d['gain_fine']:+.2f}%) vs RSS bar {bar:.3f}; "
              f"feasible on fine mesh {d['feasible_fine']} -> {'CLAIM HOLDS' if claim else 'NO CLAIM'} "
              f"(U of dE itself {UdE:.3f}, {howdE}; dE coarse->fine {[round(v, 3) for v in dE[::-1]]})")
    fine01 = {f["id"]: res[f["id"], VERIFY_LEVELS[-1], 0.1]["stopped_by"] for f in fs}
    print(f"  Caveats: URANS check at h/c 0.1 not done, so per spec v4 s3 the claim covers h/c 0.2 and 0.4 only "
          f"(per-height L/D gains above; E is provisional). h/c 0.1 fine-mesh stops: {fine01} (band = settled). "
          f"S-A cross-check (v2 safeguard 3): "
          f"{'verify/sa_report.json' if (VERIFY / 'sa_report.json').exists() else 'not run (sfbo.py verify sa)'}.")
    (VERIFY / "report.json").write_text(json.dumps(out, indent=1))
    return out


# --- model cross-check (v2 safeguard 3) -------------------------------------------------------------
#
#   python -B optimization/sfbo.py verify sa          # 6 cases (~1.5 h), then the report below
#   python -B optimization/sfbo.py verify sa_report
#
# Rules fixed 2026-12-11 20:40, after the SST verification and before any S-A case was run:
# - Baseline (d00) and the claimed design (s1e25, the only finalist passing the SST claim test) with
#   Spalart-Allmaras, the other model of the Step 3 validation; same geometry, medium mesh (level 1.0, the
#   Step 3 validation mesh), cap 8000, same band and mean-stability stops, wall shear every 100 iterations.
# - v2 safeguard 3: the gain in E must stay positive with S-A; otherwise the result is reported as
#   model-dependent. Reported alongside (not part of the rule): per-height L/D gains, S-A vs SST gain, and
#   whether s1e25 meets the downforce targets against the S-A baseline. One mesh level only: no S-A GCI.
SA_MODEL, SA_LEVEL, SA_DESIGNS = "SpalartAllmaras", 1.0, ("d00", "s1e25")


def sa_case_dir(fid, h):
    return VERIFY / f"v_sa_{fid}_h{h:.3f}_L{SA_LEVEL:.3f}"


def verify_sa():
    fs = {f["id"]: f for f in finalists()}
    for fid in SA_DESIGNS:
        for h in HEIGHTS:
            l1_case(sa_case_dir(fid, h), fs[fid], h, f"v_sa_{fid}", level=SA_LEVEL, iterations=VERIFY_ITERATIONS,
                    timeout=VERIFY_TIMEOUT, model=SA_MODEL)
    verify_sa_report()


def verify_sa_report():
    res = {}
    for fid in SA_DESIGNS:
        for h in HEIGHTS:
            p = sa_case_dir(fid, h) / "result.json"
            if p.exists():
                res[fid, h] = _from_result(json.loads(p.read_text()))
    print(f"S-A cross-check: {len(res)}/{len(SA_DESIGNS) * len(HEIGHTS)} cases")
    if len(res) < len(SA_DESIGNS) * len(HEIGHTS):
        return None
    base, opt = SA_DESIGNS
    target, xsep = limits_from_baseline({h: res[base, h] for h in HEIGHTS})
    o = {fid: outcome({h: res[fid, h] for h in HEIGHTS}, target, xsep) for fid in SA_DESIGNS}
    out = dict(model=SA_MODEL, level=SA_LEVEL, E={fid: o[fid]["E"] for fid in SA_DESIGNS})
    if o[base]["E"] is None or o[opt]["E"] is None:
        print("  a case failed: no verdict")
        return out
    dE = o[opt]["E"] - o[base]["E"]
    ld = lambda fid, h: res[fid, h]["downforce"] / res[fid, h]["cd"]
    sst_ld = lambda fid, h: (lambda r: r["downforce"] / r["cd"])(
        json.loads((verify_case_dir(fid, h, SA_LEVEL) / "result.json").read_text()))
    out.update(dE=dE, gain=dE / o[base]["E"], positive=bool(dE > 0), feasible_vs_sa_baseline=o[opt]["feasible"],
               margins=o[opt]["margins"],
               LD_gain_sa={str(h): ld(opt, h) / ld(base, h) - 1 for h in HEIGHTS},
               LD_gain_sst={str(h): sst_ld(opt, h) / sst_ld(base, h) - 1 for h in HEIGHTS},
               stopped_by={f"{fid} {h}": res[fid, h]["stopped_by"] for fid in SA_DESIGNS for h in HEIGHTS})
    print(f"  S-A E: {base} {o[base]['E']:.3f}, {opt} {o[opt]['E']:.3f}; gain {dE:+.3f} ({100 * out['gain']:+.2f}%) "
          f"-> {'GAIN POSITIVE WITH BOTH MODELS' if dE > 0 else 'MODEL-DEPENDENT (gain not positive with S-A)'}")
    for h in HEIGHTS:
        print(f"   h/c {h}: L/D gain S-A {100 * out['LD_gain_sa'][str(h)]:+.2f}% vs SST {100 * out['LD_gain_sst'][str(h)]:+.2f}%"
              f" (same mesh level); stops {res[base, h]['stopped_by']}/{res[opt, h]['stopped_by']}")
    print(f"  {opt} vs the S-A baseline's downforce and x_sep: feasible {o[opt]['feasible']}, margins "
          f"{[round(m, 4) for m in o[opt]['margins']]}")
    (VERIFY / "sa_report.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "verify":
        {"plan": verify_plan, "run": verify_run, "report": verify_report, "sa": verify_sa,
         "sa_report": verify_sa_report}[sys.argv[2] if len(sys.argv) > 2 else "plan"]()
        sys.exit(0)
    if cmd == "dry":
        for s in [int(v) for v in sys.argv[2:]] or [1]:
            run("l0", s)
        report()
    elif cmd == "l1":
        run("l1", int(sys.argv[2]))
        report()
    elif cmd == "repair":
        repair(int(sys.argv[2]), int(sys.argv[3]))
    else:
        {"report": report, "preflight": preflight, "reference": reference, "smoke": smoke}[cmd]()
