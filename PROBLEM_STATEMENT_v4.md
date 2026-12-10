# WingOpt: problem statement v4.0 (2026-12-09)

> Amends `PROBLEM_STATEMENT_v2.md` (with v3). Only the items below change; everything else in v2 and v3,
> including thresholds and credibility safeguards, still applies. v1 to v3 stay in the repository unchanged.
> Written after the L1 validation (Step 3) and the L0–L1 ranking test (Step 4), before any optimization run.

## 1. L1 settings (fills in v2 §3, §5 and §6)
- Turbulence model: **k-ω SST**, by v2 §5 rule 1 (only SST passed v2 §4: largest error 11.1 %, rise 32.7 %,
  peak at 0.134; S-A failed with 21.7 % and 46.0 %). SST at h/c 0.134 never settled (downforce ±0.5 %);
  its 500-iteration mean was accepted for model selection (user decision 2026-12-09).
- Optimization mesh: **coarse** (MeshSpec level 1.4), within 0.2–0.7 % of the finer meshes on baseline
  downforce (user decision 2026-12-09).
- Downforce targets (v2 §3), baseline L1 on that mesh: h/c 0.1: 1.515 (did not settle, see §3);
  0.2: 1.432; 0.4: 1.169.
- Separation limits (v2 §6 rule: the baseline's L1 value replaces the limit where it separates earlier):
  h/c 0.1: x_sep/c ≥ 0.713 (baseline; v2 had 0.80); 0.2: ≥ 0.902 (baseline; v2 had 0.95);
  0.4: ≥ 0.95 (baseline attached). x_sep from RANS wall shear (`rans.separation_point`).

## 2. Optimization method (replaces the method in v2 §7)
v2 §7 required measuring the L0–L1 rank correlation first. Step 4 measured it against marks fixed before
the runs (Spearman ρ on L/D: ≥ 0.7 useful, < 0.5 drop MF-BO at that height):
h/c 0.1: +0.38, h/c 0.2: −0.24, h/c 0.4: +0.94.

- **Main method: single-fidelity Bayesian optimization on L1** (SST, coarse mesh), 30 L1 designs per seed
  (initial designs included), 5 seeds. If the measured cost exceeds the R3 timebox, reduce the seed count
  (not the design count) and report it.
- **MF-BO with L0 as the cheap source is dropped** at h/c 0.1 and 0.2 (70 % of the objective's weight).
  It is reported as a measured negative result (`docs/findings/step4_L0_vs_RANS_ranking.md`), not as a
  method that was tried and tuned. The v2 comparison "MF-BO vs single-fidelity BO" is not run.
- **Cheap baseline kept:** GA on L0 only, its best design checked in L1, as in v2.
- **Exploratory, optional, labelled post hoc:** a multi-fidelity variant that feeds L0's downforce, drag and
  separation point to the surrogate as separate inputs. Suggested by Step 4 (L0 x_sep ranks L1 L/D at
  ρ 0.84 at h/c 0.1), so it may only be reported as exploratory, never as the planned claim.

## 3. h/c 0.1 is provisional until a URANS check
9 of 12 Step 4 runs at h/c 0.1 did not settle (Cl band about 4.5–4.9 %, Cd about 17–18 % peak to peak).
Their 500-iteration means are not time averages. Before any optimization result at h/c 0.1 (or the
weighted E) is claimed, `validation/urans_checks.py` must pass: on 3 designs, |steady mean / URANS time
mean − 1| on L/D ≤ 2 % where the steady run oscillates, ≤ 1 % where it settles. If it fails, h/c 0.1 is
evaluated with URANS or the claim is reduced to h/c 0.2 and 0.4, and that is reported.
Status 2026-12-09: blocked on the mesh (URANS diverges in trailing-edge wall-layer slivers at Courant ~300).

## 4. Allowed claim (replaces v2 §7 wording)
Allowed: "improves the predicted 2D weighted L/D over the baseline under single-fidelity BO on RANS, beyond
mesh uncertainty (v2 safeguard 2)", and "a pre-registered test showed the cheap model cannot rank L/D near
the ground, so multi-fidelity BO was not used". Not allowed: any claim that MF-BO reduced the cost.
