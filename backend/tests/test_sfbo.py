"""optimization/sfbo.py and its L1 settings in fidelity/rans.py (no solver needed)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity import rans
from geometry.cst import BASE_INCIDENCE_DEG, contour
from optimization import sfbo

BASE = {0.1: dict(downforce=1.51477, cd=0.0567, x_sep=0.71336, ok=True),
        0.2: dict(downforce=1.43179, cd=0.0321, x_sep=0.90229, ok=True),
        0.4: dict(downforce=1.16933, cd=0.0218, x_sep=None, ok=True)}


def test_design_mapping_round_trip_and_baseline():
    lo, hi = sfbo.to_design(np.zeros(11)), sfbo.to_design(np.ones(11))
    assert lo["ds"][0] == pytest.approx(-0.02) and hi["dp"][4] == pytest.approx(0.02)
    assert (lo["inc"], hi["inc"]) == pytest.approx((1.5, 5.5))
    u = np.random.default_rng(1).random(11)
    assert sfbo.to_u(sfbo.to_design(u)) == pytest.approx(u)
    b = sfbo.to_design(sfbo.baseline_u())
    assert b["inc"] == pytest.approx(BASE_INCIDENCE_DEG) and max(map(abs, b["ds"] + b["dp"])) < 1e-12
    assert sfbo.geometry_ok(b)


def test_limits_make_the_baseline_exactly_feasible():
    """The bug found on 2026-12-09: rounded targets made the baseline itself infeasible."""
    target, xsep = sfbo.limits_from_baseline(BASE)
    assert xsep == {0.1: 0.71336, 0.2: 0.90229, 0.4: 0.95}          # min(spec v2 s6, baseline)
    o = sfbo.outcome(BASE, target, xsep)
    assert o["feasible"] and min(o["margins"]) == pytest.approx(0.0, abs=1e-12)


def test_outcome_margins():
    target, xsep = sfbo.limits_from_baseline(BASE)
    per = {h: dict(v) for h, v in BASE.items()}
    per[0.2]["x_sep"] = 0.90                                        # separates 0.0023 too early at 0.2
    o = sfbo.outcome(per, target, xsep)
    assert o["margins"][4] == pytest.approx(0.90 - 0.90229) and not o["feasible"]
    assert o["margins"][5] == pytest.approx(1.0 - 0.95)             # attached at 0.4
    assert o["E"] == pytest.approx(sum(sfbo.WEIGHTS[h] * BASE[h]["downforce"] / BASE[h]["cd"] for h in sfbo.HEIGHTS))
    per[0.2]["ok"] = False
    assert sfbo.outcome(per, target, xsep)["ok"] is False


def test_initial_designs():
    l1 = sfbo.initial_designs("l1", 1)
    assert len(l1) == 12 and all(how == "step4" for _, how, _ in l1)
    s2 = sfbo.initial_designs("l1", 2)
    assert s2[0][1] == "baseline" and len(s2) == 1 + sfbo.N_SOBOL
    assert all(sfbo.geometry_ok(sfbo.to_design(u)) for u, _, _ in s2)
    assert np.allclose(s2[1][0], sfbo.initial_designs("l1", 2)[1][0])   # reproducible on resume


def test_acquisition_moves_towards_optimum():
    rng = np.random.default_rng(0)
    X = rng.random((16, 11))
    f = lambda Z: -((Z[:, 10] - 0.8) ** 2) - 0.2 * ((Z[:, 0] - 0.3) ** 2)
    g = lambda Z: Z[:, 10] - 0.2
    E, M = f(X), np.c_[g(X)]
    C = rng.random((3000, 11))
    a = sfbo.acquisition(X, np.ones(len(X), bool), E, M, M[:, 0] >= 0, C)
    top = C[np.argsort(a)[-20:]]
    assert abs(np.median(top[:, 10]) - 0.8) < 0.2 and (top[:, 10] >= 0.2).all()


def test_mean_stable():
    t = np.arange(3000)
    osc = list(-1.5 + 0.03 * np.sin(2 * np.pi * t / 50))           # steady limit cycle: means settle
    odd = list(-1.5 + 0.03 * np.sin(2 * np.pi * t / 37))           # partial cycle per window: means jitter
    drift = list(-1.5 + 1e-5 * t)                                  # still drifting: must not stop
    flat = [0.05] * 3000
    assert rans.mean_stable(osc, flat, 500, 2e-4)
    assert not rans.mean_stable(odd, flat, 500, 2e-4)              # conservative: keeps running to the cap
    assert not rans.mean_stable(drift, flat, 500, 2e-4)
    assert not rans.mean_stable(osc[:1400], flat[:1400], 500, 2e-4)  # fewer than 3 windows


def test_settle_script_and_controldict():
    s = rans.settle_script(rans.MEAN_STOP_BO)
    compile(s, "settle.py", "exec")
    assert "def mean_stable" in s and "MEAN_MIN, MEAN_TOL = 2000, 0.0002" in s
    assert "MEAN_MIN, MEAN_TOL = 0, 0" in rans.settle_script()     # off by default (Steps 3-4 behaviour)
    c = rans._system("kOmegaSST", 4000, 4, 100)["controlDict"]
    assert "wingShear" in c and "executeInterval 100;" in c and "endTime 4000;" in c
    assert "wingShear" not in rans._system("kOmegaSST", 8000, 4)["controlDict"]


def test_window_separation(tmp_path):
    xy = contour(300)
    xy[:, 1] += 0.1 - xy[:, 1].min()
    faces = (xy[1:] + xy[:-1]) / 2
    i_le = int(np.argmin(xy[:, 0]))
    le, te = xy[i_le], (xy[0] + xy[-1]) / 2
    e = (te - le) / np.hypot(*(te - le))
    x = (faces - le) @ e / np.hypot(*(te - le))
    suction = np.arange(len(faces)) >= i_le
    for it, xs in ((3400, 0.60), (3600, 0.70), (3800, 0.72), (4000, 0.74)):   # 3400 is outside the window
        sign = np.where(suction & (x > xs), -1.0, 1.0)
        rows = np.c_[faces, np.full(len(faces), 0.05), sign[:, None] * e[None, :] * 1e-3, np.zeros(len(faces))]
        (tmp_path / str(it)).mkdir()
        np.savetxt(tmp_path / str(it) / "wing.xy", rows)
    v = rans.window_separation(xy, tmp_path, 4000)
    assert len(v) == 3 and np.mean(v) == pytest.approx(0.72, abs=0.01)


def test_mesh_uncertainty_monotone_matches_celik():
    from validation.rans_checks import gci_table

    cells = [270000, 138000, 70000]                    # fine -> coarse, ratio ~1.4
    phi = [1.000, 1.004, 1.012]                        # monotone, observed order ~2
    U, how = sfbo.mesh_uncertainty(phi, cells)
    g = gci_table(phi, cells)
    assert how.startswith("gci")
    if sfbo.P_CLIP[0] <= g["p"] <= sfbo.P_CLIP[1]:
        assert U == pytest.approx(g["gci_fine"] * phi[0], rel=1e-9)


def test_mesh_uncertainty_oscillatory_and_flat_fall_back_to_spread():
    cells = [270000, 138000, 70000]
    U, how = sfbo.mesh_uncertainty([1.000, 1.010, 0.995], cells)
    assert how == "spread" and U == pytest.approx(1.25 * 0.015)
    U, how = sfbo.mesh_uncertainty([1.0, 1.0, 1.0], cells)
    assert how == "spread" and U == 0


def test_mesh_uncertainty_clips_a_high_order():
    cells = [270000, 138000, 70000]
    phi = [1.0, 1.0001, 1.02]                          # observed order far above 2 -> clipped to 2 (larger U)
    U, how = sfbo.mesh_uncertainty(phi, cells)
    r21 = (cells[0] / cells[1]) ** 0.5
    assert U == pytest.approx(1.25 * 1e-4 / (r21 ** 2 - 1), rel=1e-6)


def test_finalists_baseline_first_and_best_feasible_per_finished_seed(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(sfbo, "OUT", tmp_path)
    monkeypatch.setattr(sfbo, "VERIFY", tmp_path / "verify")
    d = dict(ds=[0.0] * 5, dp=[0.0] * 5, inc=3.0)

    def hist(n, best_k):
        return [dict(k=k, E=40.0 + (5 if k == best_k else 0) + (9 if k == 1 else 0), feasible=k != 1,
                     design=d) for k in range(n)]

    for seed, n in ((1, sfbo.BUDGET), (2, sfbo.BUDGET), (3, 5)):     # seed 3 unfinished: left out
        (tmp_path / f"l1_seed{seed}").mkdir()
        (tmp_path / f"l1_seed{seed}" / "history.json").write_text(json.dumps(hist(n, 7 if seed == 1 else 4)))
    fs = sfbo.finalists()
    assert [f["id"] for f in fs] == ["d00", "s1e07", "s2e04"]      # infeasible k=1 (E 49) never picked
    assert sfbo.verify_case_dir("s1e07", 0.1, 1.4 ** -1).name == "v_s1e07_h0.100_L0.714"


def test_verify_report_end_to_end_on_synthetic_results(tmp_path, monkeypatch):
    """Monotone mesh convergence; the optimized design beats the baseline by 5 % at every level -> claim."""
    import json

    monkeypatch.setattr(sfbo, "OUT", tmp_path)
    monkeypatch.setattr(sfbo, "VERIFY", tmp_path / "verify")
    z = dict(ds=[0.0] * 5, dp=[0.0] * 5, inc=3.45)
    fs = [dict(z, id="d00", source="b"), dict(z, id="s1e25", source="o")]
    (tmp_path / "verify").mkdir()
    (tmp_path / "verify" / "finalists.json").write_text(json.dumps(fs))
    cells = {1.4: 70000, 1.0: 137000, 1.4 ** -1: 269000}
    err = {1.4: 0.012, 1.0: 0.004, 1.4 ** -1: 0.0}                  # discretisation error shrinks with the mesh
    for f, gain in (("d00", 1.0), ("s1e25", 1.05)):
        for l in sfbo.VERIFY_LEVELS:
            for h in sfbo.HEIGHTS:
                c = sfbo.verify_case_dir(f, h, l)
                c.mkdir(parents=True)
                df = {0.1: 1.55, 0.2: 1.45, 0.4: 1.18}[h] * (1 + err[l]) * (1.01 if gain > 1 else 1)
                cd = df / (1 + err[l]) / ({0.1: 27, 0.2: 45, 0.4: 54}[h] * gain)   # L/D converges too
                c.joinpath("result.json").write_text(json.dumps(dict(
                    ok=True, steady=True, downforce=df, cd=cd, x_sep=None, stopped_by="band", cells=cells[l],
                    iterations=1500)))
    out = sfbo.verify_report()
    d = out["designs"]["s1e25"]
    assert d["feasible_fine"] and d["claim"]
    assert d["gain_fine"] == pytest.approx(0.05, rel=1e-6)
    assert all(v == pytest.approx(0.05, rel=1e-6) for v in d["LD_gain_fine"].values())
    assert d["U_E_how"].startswith("gci") and 0 < d["U_E"] < d["dE_fine"]
    assert (tmp_path / "verify" / "report.json").exists()


def test_verify_sa_report_sign_rule(tmp_path, monkeypatch):
    """S-A gain positive -> 'positive'; a negative S-A gain -> not positive (model-dependent)."""
    import json

    monkeypatch.setattr(sfbo, "OUT", tmp_path)
    monkeypatch.setattr(sfbo, "VERIFY", tmp_path / "verify")
    z = dict(ds=[0.0] * 5, dp=[0.0] * 5, inc=3.45)
    (tmp_path / "verify").mkdir()
    (tmp_path / "verify" / "finalists.json").write_text(json.dumps([dict(z, id="d00"), dict(z, id="s1e25")]))
    ld0 = {0.1: 27.0, 0.2: 45.0, 0.4: 54.0}

    def write(c, df, ld):
        c.mkdir(parents=True, exist_ok=True)
        c.joinpath("result.json").write_text(json.dumps(dict(ok=True, steady=True, downforce=df, cd=df / ld,
                                                            x_sep=None, stopped_by="band", cells=1)))

    for sa_factor, expect in ((1.03, True), (0.98, False)):
        for h in sfbo.HEIGHTS:
            for fid, f in (("d00", 1.0), ("s1e25", 1.06)):
                write(sfbo.verify_case_dir(fid, h, sfbo.SA_LEVEL), 1.5 * (1.02 if f > 1 else 1), ld0[h] * f)
            write(sfbo.sa_case_dir("d00", h), 1.6, ld0[h])
            write(sfbo.sa_case_dir("s1e25", h), 1.6 * 1.02, ld0[h] * sa_factor)
        out = sfbo.verify_sa_report()
        assert out["positive"] is expect
        assert out["LD_gain_sst"]["0.2"] == pytest.approx(0.06)
        assert out["LD_gain_sa"]["0.2"] == pytest.approx(sa_factor - 1)
        assert out["feasible_vs_sa_baseline"]
