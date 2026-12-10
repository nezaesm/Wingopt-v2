"""Step 4 (spec v2 s7, first bullet): does L0 rank designs like L1 at each ride height?

    python -B validation/rank_checks.py designs   # pick the 12 designs, run L0 (minutes); writes designs.json
    python -B validation/rank_checks.py run       # 36 L1 runs, SST, coarse mesh (hours; pause with results/rank/STOP)
    python -B validation/rank_checks.py report    # tables and verdict from whatever has finished

Fixed before any L1 run of this test (2026-12-09, user decisions):
- L1 = k-omega SST (selected in Step 3), coarse mesh (level 1.4, chosen for optimization in Step 2).
- Heights 0.1, 0.2, 0.4 (the objective's operating points).
- Verdict quantity: L/D = downforce / Cd at each height, because E = sum w_i (L/D)_i is what the
  optimizer ranks. Downforce and Cd are reported beside it.
- Spearman rho >= 0.7 at a height: L0 is useful there. 0.5 <= rho < 0.7: weak, reported as such.
  rho < 0.5: drop MF-BO at that height and say so.
- Unsteady L1 results (forces still oscillating at the cap) use the window mean (user decision for
  Step 3) and are flagged; rho is also reported without them.

Designs (12): the baseline; the first 8 designs of a seeded random stream (spec v3 bounds, incidence
1.5-5.5 deg) that L0 converges at all three heights with max t/c >= 0.10; and the first 3 of the same
stream that L0 fails at h/c 0.1 (to see what L1 says about designs L0 cannot evaluate). No selection by
performance. Curvature is recorded but not used to select (the test is about ranking, not feasibility).
Known before L1 (designs step, 2026-12-09): L0 does not converge at h/c 0.1 for the baseline either
(it fails above ~3.4 deg there), and the random designs differ mainly in incidence. So the report also gives
a partial Spearman with incidence removed (the shape effect alone); it is reported, not part of the verdict.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fidelity import rans  # noqa: E402
from geometry.cst import contour, inflections, section  # noqa: E402
from validation.coupled_checks import WORKERS, _ground_case  # noqa: E402

OUT = ROOT / "results" / "rank"
HEIGHTS = (0.2, 0.4, 0.1)            # run order: largest weight first, the slow low height last
WEIGHTS = {0.1: 0.3, 0.2: 0.4, 0.4: 0.3}
MODEL, LEVEL = "kOmegaSST", 1.4
N_RANDOM, N_FAIL, SEED = 8, 3, 11
L1_PTS = 300
RHO_USEFUL, RHO_DROP = 0.7, 0.5


def max_tc(d):
    x = np.linspace(0, 1, 801)
    ys, yp = section(x, d["ds"], d["dp"])
    return float(np.max(yp - ys))


def _l0(designs, heights):
    cases = [(h, d, 800, 0.5) for d in designs for h in heights]
    with ProcessPoolExecutor(WORKERS) as ex:
        rows = list(ex.map(_ground_case, cases))
    out = {}
    for (h, d, *_), r in zip(cases, rows):
        out.setdefault(d["id"], {})[f"{h:.3f}"] = dict(downforce=r["cl"], cd=r["cd"], ok=r["ok"], x_sep=r["x_sep"])
    return out


def designs():
    rng = np.random.default_rng(SEED)
    base = dict(id="d00", kind="baseline", ds=[0.0] * 5, dp=[0.0] * 5, inc=3.4536)
    picked, failing, tried = [], [], 0
    while len(picked) < N_RANDOM or len(failing) < N_FAIL:
        batch = []
        for _ in range(12):
            d = dict(ds=rng.uniform(-0.02, 0.02, 5).tolist(), dp=rng.uniform(-0.02, 0.02, 5).tolist(),
                     inc=float(rng.uniform(1.5, 5.5)))
            d["id"] = f"c{tried:03d}"
            tried += 1
            if max_tc(d) >= 0.10:
                batch.append(d)
        l0 = _l0(batch, (0.1, 0.2, 0.4))
        for d in batch:                                   # stream order, no performance selection
            r = l0[d["id"]]
            ok = {h: r[h]["ok"] for h in r}
            if all(ok.values()) and len(picked) < N_RANDOM:
                picked.append(d)
            elif not ok["0.100"] and len(failing) < N_FAIL:
                failing.append(d)
        print(f"  tried {tried}: {len(picked)} random, {len(failing)} L0-failing at 0.1", flush=True)
    chosen = [base] + [dict(d, kind="random") for d in picked] + [dict(d, kind="L0-fails-0.1") for d in failing]
    for k, d in enumerate(chosen):
        d["id"] = f"d{k:02d}"
        d["max_tc"] = max_tc(d)
        d["inflections"] = inflections(d["ds"], d["dp"])
    l0 = _l0(chosen, HEIGHTS)
    for d in chosen:
        d["L0"] = l0[d["id"]]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "designs.json").write_text(json.dumps(dict(seed=SEED, tried=tried, designs=chosen), indent=1, default=float))
    print(f"{len(chosen)} designs written to {OUT / 'designs.json'} ({tried} candidates drawn)")
    for d in chosen:
        l = " ".join(f"{h}: {v['downforce']:.3f}/{v['cd']:.4f}" if v["ok"] else f"{h}: no conv" for h, v in d["L0"].items())
        print(f"  {d['id']} {d['kind']:>13} inc {d['inc']:.2f} t/c {d['max_tc']:.3f} infl {d['inflections']}  {l}")


def load_designs():
    return json.loads((OUT / "designs.json").read_text())["designs"]


def case_name(d, h):
    return f"{d['id']}_h{h:.3f}_SST_L{LEVEL:.3f}"


def geometry(d, h):
    c = contour(L1_PTS, d["ds"], d["dp"], incidence_deg=d["inc"])
    c[:, 1] += h - c[:, 1].min()
    return c


def run():
    ds = load_designs()
    for h in HEIGHTS:
        for d in ds:
            c = OUT / case_name(d, h)
            if (c / "result.json").exists():
                continue
            if (OUT / "STOP").exists():
                print(f"STOP file found: paused before {c.name}. Delete results/rank/STOP and rerun to continue.",
                      flush=True)
                sys.exit(0)
            rans.write_case(c, geometry(d, h), MODEL, rans.MeshSpec(level=LEVEL),
                            meta=dict(design=d["id"], h_target=h, test="rank"))
            r = rans.run_case(c)
            print(f"  {c.name}: downforce {r.get('downforce', float('nan')):.4f} cd {r.get('cd', float('nan')):.5f} "
                  f"steady {r['steady']} x_sep {r.get('x_sep')} its {r.get('iterations')} cells {r.get('cells')} "
                  f"{r.get('clock_s')} s", flush=True)
    report()


def _l1(d, h):
    f = OUT / case_name(d, h) / "result.json"
    return json.loads(f.read_text()) if f.exists() else None


def _rho(a, b):
    from scipy.stats import spearmanr

    if len(a) < 4:
        return float("nan"), float("nan")
    r = spearmanr(a, b)
    return float(r[0]), float(r[1])


def _partial(a, b, z):
    """Spearman correlation of a and b after removing a linear trend in rank(z) from both ranks."""
    from scipy.stats import pearsonr, rankdata

    if len(a) < 5:
        return float("nan")
    ra, rb, rz = rankdata(a), rankdata(b), rankdata(z)
    Z = np.c_[np.ones_like(rz), rz]
    res = lambda r: r - Z @ np.linalg.lstsq(Z, r, rcond=None)[0]
    ea, eb = res(ra), res(rb)
    if ea.std() == 0 or eb.std() == 0:
        return float("nan")
    return float(pearsonr(ea, eb)[0])


def _verdict(rho):
    if not np.isfinite(rho):
        return "too few designs"
    return "USEFUL" if rho >= RHO_USEFUL else ("weak" if rho >= RHO_DROP else "DROP MF-BO here")


def report():
    ds = load_designs()
    print(f"Step 4: L0 vs L1 ({MODEL}, mesh level {LEVEL}) ranking. Verdict on L/D: rho >= {RHO_USEFUL} useful, "
          f"< {RHO_DROP} drop MF-BO.")
    E0, E1 = {}, {}
    for h in sorted(HEIGHTS):
        print(f"\n h/c {h}")
        print(f"  {'id':>4} {'kind':>13} {'L0 DF':>7} {'L1 DF':>7} {'L0 Cd':>7} {'L1 Cd':>7} {'L0 L/D':>7} {'L1 L/D':>7}"
              f" {'L0 xsep':>7} {'L1 xsep':>7}")
        pairs = []
        for d in ds:
            l0, l1 = d["L0"][f"{h:.3f}"], _l1(d, h)
            f = lambda v, p=3: "   -   " if v is None or not np.isfinite(v) else f"{v:7.{p}f}"
            l0ld = l0["downforce"] / l0["cd"] if l0["ok"] else None
            l1ld = l1["downforce"] / l1["cd"] if l1 and l1.get("ok") else None
            flag = "" if l1 is None or l1.get("steady") else "  unsteady"
            if l1 is None:
                flag = "  not run"
            print(f"  {d['id']:>4} {d['kind']:>13} {f(l0['downforce'] if l0['ok'] else None)} "
                  f"{f(l1 and l1.get('downforce'))} {f(l0['cd'] if l0['ok'] else None, 4)} {f(l1 and l1.get('cd'), 4)} "
                  f"{f(l0ld, 1)} {f(l1ld, 1)} {f(l0['x_sep'] if l0['ok'] else None)} {f(l1 and l1.get('x_sep'))}{flag}")
            if l0ld is not None and l1ld is not None:
                pairs.append((d["id"], l0["downforce"], l1["downforce"], l0["cd"], l1["cd"], l0ld, l1ld,
                              bool(l1.get("steady"))))
                E0[d["id"]] = E0.get(d["id"], 0) + WEIGHTS[h] * l0ld
                E1[d["id"]] = E1.get(d["id"], 0) + WEIGHTS[h] * l1ld
        if not pairs:
            continue
        a = np.array([p[1:7] for p in pairs], float)
        steady = np.array([p[7] for p in pairs])
        for name, i in (("downforce", 0), ("Cd", 2), ("L/D", 4)):
            rho, pv = _rho(a[:, i], a[:, i + 1])
            line = f"  Spearman {name:>9}: {rho:+.3f} (p {pv:.3f}, n {len(a)})"
            if name == "L/D":
                rs, _ = _rho(a[steady, i], a[steady, i + 1])
                line += f"  steady only {rs:+.3f} (n {steady.sum()})  -> {_verdict(rho)}"
            print(line)
        inc = np.array([next(d for d in ds if d["id"] == p[0])["inc"] for p in pairs])
        print(f"  L/D rank agreement with incidence removed (partial Spearman): {_partial(a[:, 4], a[:, 5], inc):+.3f}"
              f"  (shape effect only; reported, not part of the verdict)")
    full = [k for k in E0 if sum(1 for h in HEIGHTS if _l1(next(d for d in ds if d["id"] == k), h)) == 3
            and all(next(d for d in ds if d["id"] == k)["L0"][f"{h:.3f}"]["ok"] for h in HEIGHTS)]
    if len(full) >= 4:
        rho, pv = _rho([E0[k] for k in full], [E1[k] for k in full])
        best0, best1 = max(full, key=E0.get), max(full, key=E1.get)
        print(f"\n Weighted E (designs complete at all heights, n {len(full)}): Spearman {rho:+.3f} (p {pv:.3f}); "
              f"best by L0 {best0}, best by L1 {best1}")
    failing = [d for d in ds if d["kind"] == "L0-fails-0.1"]
    if failing:
        print("\n Designs L0 cannot evaluate at h/c 0.1: what L1 says there")
        for d in failing:
            r = _l1(d, 0.1)
            if r:
                print(f"  {d['id']} inc {d['inc']:.2f}: L1 downforce {r.get('downforce', float('nan')):.3f} "
                      f"cd {r.get('cd', float('nan')):.4f} x_sep {r.get('x_sep')} steady {r.get('steady')}")




# --- tracked copy for the write-up (results/ is git-ignored) ------------------------------------
DOCS = ROOT.parent / "docs" / "findings"


def export():
    """docs/findings/step4_rank_results.csv (one row per design and height) and the figure."""
    import csv

    DOCS.mkdir(parents=True, exist_ok=True)
    rows = []
    for d in load_designs():
        for h in sorted(HEIGHTS):
            l0, l1 = d["L0"][f"{h:.3f}"], _l1(d, h) or {}
            rows.append(dict(design=d["id"], kind=d["kind"], incidence_deg=round(d["inc"], 3), h_c=h,
                             L0_ok=l0["ok"], L0_downforce=l0["downforce"] if l0["ok"] else "",
                             L0_cd=l0["cd"] if l0["ok"] else "", L0_x_sep=l0["x_sep"] if l0["ok"] else "",
                             L1_downforce=l1.get("downforce", ""), L1_cd=l1.get("cd", ""),
                             L1_x_sep=l1.get("x_sep") if l1.get("x_sep") is not None else "",
                             L1_steady=l1.get("steady", ""), L1_cl_band=l1.get("cl_band", ""),
                             L1_cd_band=l1.get("cd_band", "")))
    with open(DOCS / "step4_rank_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    figure(rows)
    print(f"wrote {DOCS / 'step4_rank_results.csv'} and {DOCS / 'step4_ranking.png'}")


def figure(rows):
    """2 x 3 small multiples: downforce (top) and L/D (bottom), L0 vs L1, one column per ride height."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # validated categorical slots 1-3 (dataviz reference palette, light); shape is the second channel
    style = {"baseline": ("#257de0", "s", "baseline"), "random": ("#f47230", "o", "random design"),
             "L0-fails-0.1": ("#00b894", "^", "L0 fails at h/c 0.1")}
    ink, ink2, grid = "#1f1f1f", "#6b6b6b", "#e6e6e6"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": ink2, "axes.labelcolor": ink, "xtick.color": ink2,
                         "ytick.color": ink2, "axes.titlesize": 10})
    fig, axes = plt.subplots(2, 3, figsize=(11, 6.6), constrained_layout=True)
    for j, h in enumerate(sorted(HEIGHTS)):
        sub = [r for r in rows if r["h_c"] == h and r["L0_ok"] and r["L1_downforce"] != ""]
        for i, (q, lab) in enumerate((("downforce", "downforce  -C_L"), ("ld", "L/D  (-C_L / C_D)"))):
            ax = axes[i, j]
            val = (lambda r, s: r[f"{s}_downforce"]) if q == "downforce" else \
                  (lambda r, s: r[f"{s}_downforce"] / r[f"{s}_cd"])
            x, y = [val(r, "L0") for r in sub], [val(r, "L1") for r in sub]
            from scipy.stats import spearmanr

            rho = spearmanr(x, y)[0]
            for r, xv, yv in zip(sub, x, y):
                c, m, _ = style[r["kind"]]
                face = c if r["L1_steady"] else "white"     # hollow: L1 run never settled (window mean)
                ax.scatter(xv, yv, s=46, marker=m, facecolors=face, edgecolors=c, linewidths=2, zorder=3)
                ax.annotate(r["design"], (xv, yv), xytext=(4, 3), textcoords="offset points", fontsize=7, color=ink2)
            ax.grid(color=grid, linewidth=0.8)
            ax.set_axisbelow(True)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            verdict = "" if q == "downforce" else (" -> useful" if rho >= RHO_USEFUL else
                                                   (" -> weak" if rho >= RHO_DROP else " -> drop MF-BO"))
            ax.set_title(f"h/c {h}, {lab.split('  ')[0]}\nSpearman ρ = {rho:+.2f} (n {len(sub)}){verdict}",
                         color=ink, loc="left")
            ax.set_xlabel(f"L0 (panel + boundary layer)  {lab}")
            ax.set_ylabel(f"L1 (RANS, SST)  {lab}")
    handles = [plt.Line2D([], [], marker=m, linestyle="", markerfacecolor=c, markeredgecolor=c, markersize=7,
                          markeredgewidth=2, label=l) for c, m, l in style.values()]
    handles.append(plt.Line2D([], [], marker="o", linestyle="", markerfacecolor="white", markeredgecolor=ink2,
                              markersize=7, markeredgewidth=2, label="hollow: L1 never settled (500-it mean)"))
    fig.legend(handles=handles, loc="outside upper center", ncol=4, frameon=False)
    fig.savefig(DOCS / "step4_ranking.png", dpi=160)


if __name__ == "__main__":
    {"designs": designs, "run": run, "report": report, "export": export}[sys.argv[1]]()
