# R3 finalist verification and model cross-check (2026-12-11)

This is the claim record (spec v4 Addendum A item 9). Rules were fixed in `backend/optimization/sfbo.py`
(verification and model cross-check sections) and spec v4 Addendum C before any verification case ran.
Data: `r3_verification_cases.csv` (all 33 cases), `r3_verification_report.json`,
`r3_verification_sa_report.json`, `r3_verification_finalists.json`.
Reproduce the tables: `python -B optimization/sfbo.py verify report` and `... verify sa_report`.

## Result in one paragraph
The seed-1 best design (s1e25) improves the predicted 2D L/D of the baseline section by **+6.2 % at h/c 0.2
and +3.0 % at h/c 0.4** (SST, finest mesh), beyond mesh uncertainty at both heights, with every downforce and
separation constraint met on the finest mesh. With Spalart-Allmaras the gains stay positive but smaller
(+4.4 % and +2.5 %). Per spec v4 §3 the claim covers h/c 0.2 and 0.4 only: the URANS check at h/c 0.1 was not
done. The h/c 0.1 gain (+9.7 % SST, +9.2 % S-A) and the weighted objective E (+5.7 % SST, +4.7 % S-A) are
reported but provisional. The seed-2 best design (s2e24) does not pass the claim test.

## Setup
- Finalists: baseline d00, s1e25 (seed 1 best, search E 44.40), s2e24 (seed 2 best, search E 44.01). Seed 3
  was not run (Addendum C).
- SST, h/c 0.1 / 0.2 / 0.4, mesh levels 1.4 (search mesh) / 1.0 / 0.714, i.e. ~70k / ~140k / ~270k cells per
  case. Iteration cap 8000 (search: 4000), same band and mean-stability stops, wall shear every 100 iterations.
- Targets and x_sep limits on each level come from the baseline on that level.
- Mesh uncertainty U: Celik et al. (2008) GCI_fine, safety factor 1.25, observed order clipped to [0.5, 2];
  spread fallback for oscillatory convergence.
- Claim rule (v2 safeguard 2): fine-mesh gain > sqrt(U_base² + U_opt²), the design feasible on the fine mesh,
  reported at each ride height.
- S-A cross-check (v2 safeguard 3): d00 and s1e25, medium mesh, same settings. Rule: gain in E stays positive.
- 33 cases, all solved, no launcher faults, 8.8 h of solver time (12:08–20:18 SST, 20:36–21:29 S-A).

## 1. Reproducibility: the coarse level repeats the search
| | search E | verification E (level 1.4, cap 8000) |
|---|---|---|
| d00 | 41.985 | 41.987 |
| s1e25 | 44.400 | 44.401 |
| s2e24 | 44.011 | 44.014 |

- Baseline h/c 0.1 repeat: downforce +0.009 %, Cd −0.002 %, x_sep identical. The stop came at 2051 instead of
  2524 iterations: `settle.py` polls on wall-clock time, and parallel runs are not bit-identical. Repeat noise
  is ~0.01 %, about 60 times smaller than the mesh effects below.
- s1e25 h/c 0.1 hit the 4000 cap in the search. Here it ran to the 8000 cap and E moved by 0.001: on the
  coarse mesh the flow keeps oscillating, and the 4000 cap (Addendum A item 2) truncated nothing that mattered.

## 2. Mesh study (SST)
| | coarse 1.4 | medium 1.0 | fine 0.714 |
|---|---|---|---|
| E d00 | 41.987 | 41.783 | 41.545 |
| E s1e25 | 44.401 | 44.188 | 43.898 |
| E s2e24 | 44.014 | 43.728 | 43.474 |
| **ΔE s1e25** | **+2.414** | **+2.405** | **+2.353** |
| ΔE s2e24 | +2.026 | +1.946 | +1.929 |

Baseline convergence by quantity:

| d00 | coarse → medium → fine | observed order | U (fine) |
|---|---|---|---|
| downforce h/c 0.1 | 1.5149 → 1.4765 → 1.4390 | ~0 (equal steps) | not converged |
| L/D h/c 0.1 | 26.73 → 26.63 → 26.47 | 1.40 | 0.34 (1.3 %) |
| L/D h/c 0.2 | 44.60 → 44.31 → 44.04 | 0.30 | 1.84 (4.2 %) |
| Cd h/c 0.2 | 0.03210 → 0.03213 → 0.03226 | diverging steps | not converged |
| L/D h/c 0.4 | 53.77 → 53.58 → 53.29 | 1.27 | 0.68 (1.3 %) |
| E | 41.99 → 41.78 → 41.55 | 0.49 | 1.66 (4.0 %) |

- **Absolute values are not mesh-converged.** Downforce at h/c 0.1 drops 2.5 % per refinement with no sign of
  levelling off. Drag at h/c 0.2 (suction-side separation, x_sep 0.902 → 0.901 on the fine mesh) changes more
  with each refinement, not less. Orders of 0.3–0.5 mean these meshes are outside the asymptotic range that
  the GCI assumes, so the GCI values are formally unreliable. They are used because the rule was fixed in
  advance, and they are large and conservative.
- **The difference from the baseline is mesh-converged.** ΔE for s1e25 changes by 2.5 % across a 4× change in
  cell count, and per-height gains move by less than 0.5 percentage points. Its own uncertainty is 0.07
  (s1e25) and 0.02 (s2e24). The mesh error is large but shared by the baseline and the optimized shapes.
  That is the main evidence for the result. The pre-registered RSS test treats the two errors as independent,
  so it is the stricter of the two.

## 3. Claim test (fine mesh, SST)
| | ΔL/D h/c 0.1 | ΔL/D h/c 0.2 | ΔL/D h/c 0.4 | ΔE |
|---|---|---|---|---|
| s1e25 gain | +2.57 (+9.7 %) | +2.74 (+6.2 %) | +1.62 (+3.0 %) | +2.353 (+5.7 %) |
| s1e25 RSS bar | 0.54 | 2.59 | 1.49 | 1.913 |
| **s1e25** | PASS (provisional) | **PASS** | **PASS** | PASS (provisional) |
| s2e24 gain | +2.07 (+7.8 %) | +2.20 (+5.0 %) | +1.43 (+2.7 %) | +1.929 (+4.6 %) |
| s2e24 RSS bar | 0.43 | 2.94 | 0.79 | 2.426 |
| **s2e24** | PASS (provisional) | **FAIL** | PASS | **NO CLAIM** |

- s1e25 on the fine mesh: downforce margins +5.7 / +2.8 / +1.4 %, x_sep margins +0.030 / +0.029 / attached.
  Feasible.
- s1e25 passes at h/c 0.2 and 0.4 by 6 % and 8 % of the bar. It passes, but not by much.
- s2e24 fails at h/c 0.2 because its own L/D converges poorly there (U 2.3, against 1.8 for the baseline), not because its gain
  moves: its ΔL/D has an uncertainty of 0.23.

## 4. Model cross-check (S-A vs SST, medium mesh)
| s1e25 vs d00 | S-A | SST |
|---|---|---|
| E d00 → s1e25 | 45.624 → 47.756 | 41.783 → 44.188 |
| **gain in E** | **+2.13 (+4.7 %)** | +2.41 (+5.8 %) |
| L/D gain h/c 0.1 | +9.2 % | +10.2 % |
| L/D gain h/c 0.2 | +4.4 % | +6.2 % |
| L/D gain h/c 0.4 | +2.5 % | +3.1 % |
| s1e25 vs that model's baseline | feasible (tightest margin: downforce h/c 0.4, +0.9 %) | feasible |

- **Safeguard 3 passes: the gain is positive with both models**, at every height.
- **The size depends on the model.** S-A gives about 20 % less gain overall and about 30 % less at h/c 0.2.
  The defensible statement is a range: +4.4 to +6.2 % at h/c 0.2 and +2.5 to +3.1 % at h/c 0.4.
- In absolute terms the models differ by more than the gain: S-A baseline downforce is +13 / +9 / +3 % above
  SST at h/c 0.1 / 0.2 / 0.4, as in the Step 3 validation, where S-A failed the pass mark near the ground.
  The claim is about differences between shapes, not about absolute values.
- One mesh level only, so there is no S-A mesh uncertainty.

## 5. h/c 0.1: the coarse-mesh oscillation goes away with refinement
In the search (coarse mesh) 9 of 12 Step 4 designs oscillated at h/c 0.1. In verification all three
finalists oscillated there on the coarse and medium meshes; on the coarse mesh s1e25 never settled, even
at 8000 iterations. **On the fine mesh all three finalists settled (band rule) at
about 1600 iterations**, and all S-A runs settled at every height. The h/c 0.1 gain is the same whether the
solution oscillated or settled (+10.1 / +10.2 / +9.7 % across levels). This points to resolution-driven
numerical unsteadiness rather than physical unsteadiness. It is not proof: a converged steady RANS solution
does not show that the real flow is steady. URANS (or LES/experiment) is still the test, and the URANS check
stays blocked on the trailing-edge mesh (spec v4 §3, `validation/urans_checks.py`). Per §3, h/c 0.1 and E
stay provisional.

## 6. Search method: what the data does and does not show
| | evaluations | feasible |
|---|---|---|
| space-filling designs (seed 2 Sobol, 9; seed 1 Step 4 set, 11; baseline excluded) | 20 | 0 |
| BO proposals (seeds 1 and 2) | 38 | 25 |

Random sampling reaches high E (best Sobol design 43.82) but almost never meets the constraints: the
feasible region is a thin band along the downforce targets. This shows that the constrained search was
needed here. It is not a controlled benchmark of BO against random search at equal budget, and none was run.

## Limits (in the README's "What this can and can't predict")
2D single-element section; fully turbulent; one experimental validation (baseline downforce, SST +4 to +11 %);
absolute drag at h/c 0.2 and downforce at h/c 0.1 not mesh-converged; h/c 0.1 not URANS-checked; model
spread in the gain ~20–30 %; 2 seeds; no equal-budget random-search comparison; s2e24 failed the claim test.
