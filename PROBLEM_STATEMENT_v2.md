# WingOpt: problem statement v2.0 (2026-12-02)

> Replaces v1.0 as the active specification. `PROBLEM_STATEMENT.md` (v1.0, frozen 2026-10-30)
> is kept unchanged for the record. **Anything not listed here is unchanged from v1.0.**
> Written before any L1 run of this case. Thresholds must not be changed after the first L1 run;
> a missed threshold is reported as missed.

Source: J. Zerihan, PhD thesis, *An Investigation into the Aerodynamics of Wings in Ground Effect*
(Southampton, 2001), cited below as [Z]. Page numbers are the printed ones.

**Unchanged:** title, goal, objective E, ride heights and weights, 11 design variables, L0 method,
workflow, out-of-scope list.

## Part A: values set in R0

### 1. Baseline
Tyrrell 026 single-element section, [Z] Table 2, p. 25. TE thickness 0.0073c; max t/c = 0.126
(computed from the table). The NACA 4412 fallback is withdrawn.

### 2. Conditions
- Re = 4.62e5 on chord ([Z] p. 157; the tests span 0.430–0.462e6, p. 18).
- Quoted incidence 1° = **3.45° true** ([Z] p. 18). **Table 2 is already at this attitude**: its
  chord line is inclined 3.454°. Use it as tabulated; do not add 3.45° again.
- h is measured from the ground to the lowest point of the wing. [Z] p. 18 sets this with the wing
  incidence at 0°, then rotates about quarter chord. For the baseline, resolve which attitude
  defines h before building the mesh.
- Moving ground; fully turbulent RANS.

### 3. Downforce target
−C_L ≥ the baseline's L1 −C_L, at each ride height, using the selected turbulence model.
For L0-only searches, use the baseline's L0 value.

## Part B: rule changes

### 4. L1 validation (replaces "lift within 10–15 %")
Reference: midspan sectional Cl, [Z] Table 15, p. 179.

| h/c | Experiment | S-A [Z] | k-ω [Z] |
|---|---|---|---|
| 0.671 | 0.902 | 1.052 | 1.030 |
| 0.448 | 1.009 | 1.174 | 1.136 |
| 0.313 | 1.145 | 1.320 | 1.253 |
| 0.224 | 1.286 | 1.475 | 1.352 |
| 0.179 | 1.362 | 1.565 | 1.393 |
| 0.134 | 1.385 | 1.604 | 1.386 |
| 0.090 | 1.371 | 1.539 | 1.297 |

Pass, all required, on the heights 0.448 to 0.090:
- Cl within 20 % at every height;
- rise in Cl from 0.448 to 0.134 between 32 % and 42 % (experiment: 37 %);
- peak at h/c = 0.134 among the tabulated heights.

Also report: the error at every height, whether v1's 10–15 % was met, and the Cp comparison.

Why: in [Z], k-ω passes the v1 band but rises only 22 % and peaks at 0.179. S-A matches the rise
(37 %) and the peak, yet is 12–16 % high. The v1 rule could select the model with the wrong trend.
The 20 % and 32–42 % values are project judgment, set after seeing [Z] but before any L1 run.

**Drag is unvalidated.** Balance drag includes 3D induced drag (AR 4.92); Table 15 has no
experimental sectional drag. E is kept, but C_L and C_D are always reported separately.

### 5. Turbulence model (replaces "k-ω SST")
Run S-A and SST on the baseline. Selection, **before any optimization**:
1. If only one passes item 4, use it.
2. If both pass, use the smaller RMS Cl error.
3. If neither passes, use the one nearer the 37 % rise and report validation as failed.

Why: [Z] ch. 9 and Zhang, Toet & Zerihan (2006) found SST overpredicted the ground boundary
layer. That was one ~30,000-cell study, so it is tested here rather than assumed.

### 6. Constraints
- **Separation** (replaces "L0 reports no separation"): judged by L1. Suction-side x_sep/c ≥ 0.80 at
  h/c = 0.1 and ≥ 0.95 at 0.2 and 0.4. If the baseline's L1 separates earlier at a height, its
  value becomes the limit there. L0 separation is a warning only.
- **Curvature** (replaces "no reversals"): none on the suction surface and at most one on the
  pressure surface, checked on the fitted CST curve, not the rounded coordinates.
- t/c ≥ 0.10 and minimum TE thickness stay.

Why: the baseline separates at x/c = 0.99, 0.91, 0.87 and 0.80 for h/c = 0.224, 0.134, 0.112 and
0.090 ([Z] Table 9, p. 56, free transition), and its pressure surface has one inflection near
x/c = 0.72. The v1 rules would reject the baseline.

### 7. ML claim (replaces "within 1 % of GA with ≤ 1/3 of the L1 calls")
- Measure the L0–L1 rank correlation at each ride height first.
- MF-BO vs single-fidelity BO: **30 L1 designs each** (initial designs included; 90 runs), 5 seeds,
  paired initial designs.
- Score: best feasible E found; report median and spread, relative to the best design any method found.
- MF-BO is called better only if its median is higher **and** it wins at least 4 of 5 seeds.
- Cheap baseline: GA on L0 only, with its best design checked in L1.

Why: the v1 GA needs about 1,800 L1 runs per seed (750 h for 5 seeds at 5 min). This needs about
75 h plus the cheap baseline. The 5 min is unmeasured: if a run exceeds 10 min, reduce the design
count equally for both methods before starting. arXiv 2603.17057 reports low-fidelity RMS relative
error of 0.64 for L/D vs 0.06 for CL (different operating points); Mikkola et al. (2023) show a
poor cheap source can make MFBO cost more than plain BO.

## Credibility safeguards
1. **Lock first.** Commit this file before any L1 run and keep v1 in the repo.
2. **Minimum gain.** Claim an improvement only if ΔE exceeds the root-sum-square of the GCI
   uncertainties in E for the baseline and the optimized design. Report it at each ride height.
3. **Model cross-check.** Rerun the baseline and final design with the other model. The gain in E
   must stay positive in both; otherwise it is reported as model-dependent.
4. **Report failures.** Missed targets, and MF-BO losing, are published.

Allowed wording: "improves predicted 2D L/D under two turbulence models". Not allowed: "improves
the wing's L/D by X %" without that qualifier.

## Open checks (must not move the thresholds)
- Confirm whether Table 15's experimental Cl is transition-fixed (inferred, not stated in ch. 9).
- Test whether 5+5 CST fits the baseline. If it doesn't, a change of variables needs a v3.
- Measure L1 run time.
- Resolve the h reference attitude (item 2).

## Change log, v1.0 → v2.0
| # | v1.0 | v2.0 | Type |
|---|---|---|---|
| 1 | Tyrrell 026 or NACA 4412 | Tyrrell 026 | R0 value |
| 2 | Re to be set | 4.62e5; 3.45° true | R0 value |
| 3 | Target undefined | Baseline L1 −C_L | R0 value |
| 4 | Cl within 10–15 % | 20 % + trend + peak; drag unvalidated | Rule |
| 5 | k-ω SST | S-A vs SST, chosen on the baseline | Rule |
| 6 | No separation; no curvature reversals | L1 limits; one pressure-side reversal | Rule |
| 7 | Within 1 % of GA, ≤ 1/3 calls | Equal-budget MF-BO vs BO + cheap baseline | Rule |
| – | – | Four safeguards | Added |
