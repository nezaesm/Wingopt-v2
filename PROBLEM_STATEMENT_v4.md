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

## Addendum A (2026-12-09, before any L1 optimization run): campaign settings and decision rules
Implemented in `backend/optimization/sfbo.py` (header) and `backend/fidelity/rans.py`. Each item states its
evidence; none was chosen from optimization results.

1. **Targets and limits from the baseline, same pipeline.** Downforce targets and x_sep limits (section 1)
   are computed from the baseline evaluated with exactly the optimization settings below, not typed in.
   The rounded values in section 1 made the baseline itself infeasible (h/c 0.1: 1.515 vs 1.5148).
   x_sep limit_i = min(v2 s6 value, baseline x_sep_i).
2. **Iteration cap 4000** (was 8000). On all 9 Step 4 runs that hit the cap at h/c 0.1, the 500-iteration
   mean at 4000 matches 8000 within 0.06 % on L/D; design ranking identical (Spearman 1.000).
3. **Mean-stability stop** (in addition to the band rule): stop once three consecutive 500-iteration means
   agree within 0.02 % (Cl and Cd), from iteration 2000. On every Step 3/4 run past 2000 iterations: worst
   L/D change vs the full run 0.034 %; on 3 of 9 oscillating runs it never triggers (runs to the cap).
   Off by default, so Step 3/4 settings are unchanged.
4. **x_sep as a window mean.** Wall shear is sampled every 100 iterations; x_sep is the mean over the last
   500 iterations (with min/max recorded), like the forces. Before, it came from the last iteration only,
   i.e. one phase of an oscillating flow. Step 4 cases that oscillated (9, all at h/c 0.1, incl. the
   baseline) are re-run with these settings so targets, limits and initial data are consistent.
5. **Bounds kept at ±0.02** (v3 "final bounds set from L0"): in the L0 dry run (5 seeds), at most 20 % of
   the top designs touch any bound, so the bounds are not binding in L0. They stay fixed for the whole
   campaign; how often L1 designs sit at a bound is reported.
6. **Seeds and initial designs.** 30 designs per seed. Seed 1 starts from the 12 Step 4 designs (already L1);
   seeds >= 2 from the baseline + 9 scrambled-Sobol designs. A stop-when-stalled rule was rejected: on the L0
   dry run it lost up to 1.1 % of final E, as large as the effect being measured.
7. **Gate after seed 1:** best feasible E gain >= 1.5 % over the baseline -> seeds 2 and 3; otherwise stop
   and report no significant gain within the ±0.02 space, with the binding constraints. (Evidence: Step 4
   L1 designs span -8.6 % to +1.9 % in E, none feasible; the mesh-uncertainty bar for a claim is ~1-2 %.)
8. **More seeds:** after 3 seeds, seeds 4-5 only if the best feasible E differs by more than 1 %.
9. **Claims come only from finalist verification:** each seed's best design and the baseline at 8000
   iterations on all 3 mesh levels (GCI, v2 safeguard 2) and URANS at h/c 0.1 (section 3). Values from the
   search runs steer the search and are not reported as the result.

## Addendum B (2026-12-10, during seed 1): launcher-failure handling
No setting in Addendum A changed. A transient `wsl.exe` failure (not the solver) was recorded as a design
failure (seed 1, design 20, h/c 0.4) and then crashed the run (details: `docs/findings/r3_seed1_L1_BO.md`).
Rule from here on, in `fidelity/rans.py`: a `wsl.exe` failure (exit code outside bash's 0–255, solver not
started) is retried up to 3 times, 60 s apart, and recorded in `result.json`; a solver that ran and failed
is a result and is never retried. A design already recorded as failed only through a launcher failure is
re-run at the failed heights only (`sfbo.py repair <seed> <k>`), keeping the first record. Designs proposed
while the false failure was in the data are kept.

## Addendum C (2026-12-11, after seed 2, before any verification case): seed 3 not run; verification rules
1. **Seed 3 is not run** (deviation from Addendum A items 6-8, which planned 3 seeds). Seeds 1 and 2: best
   feasible E 44.40 and 44.01, spread 0.89 % (< the 1 % rule of item 8); both end on the same active
   constraint (h/c 0.4 downforce) at E ~44.3-44.4, best shapes within 0.012 per CST change. The seed spread
   is below the measured mesh spread (~0.6 % downforce on the baseline) and the h/c 0.1 oscillation, so a
   third seed would not change the conclusion; the ~7.5 h go to finalist verification instead. Consequence:
   seed-to-seed variation rests on 2 seeds. Records: `docs/findings/r3_seed1_L1_BO.md`, `r3_seed2_L1_BO.md`.
2. **Finalist verification rules** are fixed in `backend/optimization/sfbo.py` (verification section) before
   any verification case: finalists = baseline + s1e25 + s2e24; 3 heights x mesh levels 1.4 / 1.0 / 0.714;
   cap 8000 with the search's stop rules; targets per level from the baseline on that level; mesh uncertainty
   per Celik et al. (2008), order clipped to [0.5, 2], spread fallback for oscillatory convergence; claim if the
   fine-mesh gain exceeds the root-sum-square of the two designs' E uncertainties (v2 safeguard 2) and the
   design is feasible on the fine mesh. URANS at h/c 0.1 and the S-A cross-check (v2 safeguard 3) remain open;
   any claim states that.

## Addendum D (2026-12-11, after verification): outcome, scope of the claim, URANS parked
Record: `docs/findings/r3_verification.md`. No rule in Addenda A–C was changed after its data were seen.
1. **Claim (v2 safeguard 2, applied per ride height):** s1e25 passes at h/c 0.2 (+6.2 % L/D, fine mesh, SST)
   and h/c 0.4 (+3.0 %) and is feasible on the fine mesh. s2e24 fails at h/c 0.2 and makes no claim.
2. **Model cross-check (v2 safeguard 3) passes:** with S-A the gain stays positive at every height
   (+4.4 % / +2.5 % at h/c 0.2 / 0.4; E +4.7 % vs SST +5.8 %, medium mesh). The size of the gain is reported
   as a range across the two models.
3. **Scope, per §3 of this spec:** the URANS check did not run, so h/c 0.1 (+9.7 %) and the weighted E (+5.7 %)
   are reported as provisional, not claimed. New evidence, reported but not used to change §3: all three
   finalists settled at h/c 0.1 on the fine mesh, while they oscillated on the coarse and medium meshes.
4. **URANS work is parked** (not part of R3): the claim does not need it, and the trailing-edge mesh fix is
   open-ended. If it is resumed, first test whether the h/c 0.1 unsteadiness is resolution-driven, using the
   fine-mesh steady solutions as references.
5. **Mesh-convergence caveat:** baseline observed orders of 0.3–0.5 (E, h/c 0.2 drag) put the meshes outside
   the GCI's asymptotic range. The GCI test is kept as pre-registered and reported with this caveat. The
   main evidence is that the gain itself is stable across the three meshes (its own uncertainty 0.07 in E).
