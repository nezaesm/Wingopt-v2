# R3 seed 1: single-fidelity BO on L1 (2026-12-10)

Search-run record, not a claim. Per spec v4 Addendum A item 9, reported numbers come only from finalist
verification (8000 iterations, 3 mesh levels, URANS at h/c 0.1). Full per-design data:
`r3_seed1_history.csv` (30 rows; margins >= 0 are feasible).

## Setup
SST, coarse mesh, cap 4000, band + mean-stability stop, x_sep window mean (shear every 100 its); CST
changes ±0.02, incidence free; E = 0.3·L/D(0.1) + 0.4·L/D(0.2) + 0.3·L/D(0.4). Targets and x_sep limits
from the baseline under the same settings: downforce ≥ 1.5148 / 1.4318 / 1.1693, x_sep ≥ 0.7134 / 0.9023
/ 0.95 at h/c 0.1 / 0.2 / 0.4. Designs 0–11: the Step 4 set (9 h/c 0.1 cases re-run with these settings);
12–29: constrained-EI BO.

## Result
- 30/30 solved, 12 feasible. Only the baseline among the 12 Step 4 designs is feasible.
- Best feasible: design 25, E 44.40 vs baseline 41.98 (+5.75 %), incidence 3.37° (baseline 3.45°).

| h/c | downforce (margin) | L/D baseline → best | x_sep (limit) | run end |
|---|---|---|---|---|
| 0.1 | 1.585 (+4.6 %) | 26.7 → 29.4 (+10.1 %) | 0.745, snapshots 0.743–0.749 (0.713) | cap; Cl band 0.030 |
| 0.2 | 1.473 (+2.9 %) | 44.6 → 47.3 (+6.1 %) | 0.927 (0.902) | band, settled |
| 0.4 | 1.182 (+1.1 %) | 53.8 → 55.5 (+3.1 %) | attached | band, settled |

- Downforce rises and Cd falls at every height. The h/c 0.2 / 0.4 gains are on settled solutions; the
  h/c 0.1 gain is a window mean of an oscillating flow (largest gain, least certain: URANS needed).
- Best feasible E by design: 44.03 (12) → 44.10 (22) → 44.26 (23) → 44.40 (25). Four designs at E
  44.2–44.35 miss the h/c 0.4 downforce target by < 0.5 %: the optimum within ±0.02 lies on that constraint.
- No CST change of the best design sits at a bound; 3 of 5 pressure-side changes are within 0.003 of −0.02.
- Gate (pre-set): +5.75 % ≥ 1.5 % → seeds 2 and 3.

## Checks
- x_sep resolution: x_sep is the centre of the first reversed wall face (coarse mesh, ~0.006c spacing
  at 0.6–0.9c). Sensitivity (offline, from the saved shear snapshots; not used for any decision): with the
  zero crossing interpolated between faces, limits become 0.7111 / 0.8983 and no design's feasibility
  changes (0/30).
- Step 4 design d03 has no x_sep at h/c 0.1 (shear file not written in Step 4; treated as attached). No
  effect: it fails the downforce targets by 15–21 %.

## Incident (infrastructure, not aerodynamics)
15:16: design 20, h/c 0.4 — `wsl.exe` failed before the solver started (exit 0xFFFFFFFF, no logs) and was
recorded as a solver failure. 15:47: the run crashed when a `wsl.exe` error message (UTF-16, NUL bytes) was
used as a case path. Fix in `fidelity/rans.py` (spec v4 Addendum B): launcher failures are retried, solver
failures never. Design 20's h/c 0.4 case re-run with `sfbo.py repair 1 20`: settled, E 43.90, feasible
(first record kept). Designs 21–22 were proposed while design 20 counted as failed; they are valid samples
and were kept. Run resumed 17:00, finished 18:50 with no further launcher failures.
