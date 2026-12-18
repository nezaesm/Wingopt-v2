# R3 seed 2: single-fidelity BO on L1 (2026-12-10/11)

Search-run record, not a claim. Per spec v4 Addendum A item 9, reported numbers come only from finalist
verification (8000 iterations, 3 mesh levels, URANS at h/c 0.1). Full per-design data:
`r3_seed2_history.csv` (30 rows; margins >= 0 are feasible).

## Setup
Identical to seed 1 (`r3_seed1_L1_BO.md`): SST, coarse mesh, cap 4000, band + mean-stability stop, x_sep
window mean; CST changes ±0.02, incidence free; same E weights. Same targets and x_sep limits (from the same
baseline evaluation; `limits.json` identical to seed 1). Designs 0–9: baseline + 9 scrambled-Sobol designs
(Addendum A item 6); 10–29: constrained-EI BO. Run 2026-12-10 18:59 → 2026-12-11 02:16 (7.3 h), exit 0.

## Result
- 30/30 solved, 15 feasible. Of the 10 initial designs only the baseline is feasible.
- Best feasible: design 24, E 44.01 vs baseline 41.98 (+4.83 %), incidence 3.60° (baseline 3.45°).
  Design 18 is within 0.001 (E 44.010).

| h/c | downforce (margin) | L/D baseline → best | x_sep (limit) | run end |
|---|---|---|---|---|
| 0.1 | 1.594 (+5.2 %) | 26.7 → 28.8 (+7.9 %) | 0.738 (0.713) | mean stop, 2102 its |
| 0.2 | 1.491 (+4.1 %) | 44.6 → 47.0 (+5.3 %) | 0.923 (0.902) | band, settled |
| 0.4 | 1.197 (+2.4 %) | 53.8 → 55.3 (+2.8 %) | attached | band, settled |

- Best feasible E by design: 43.25 (11) → 43.39 (12) → 43.75 (13) → 43.82 (17) → 44.01 (18, 24); no
  improvement over the last 11 designs.
- Two designs beat it but miss only the h/c 0.4 downforce target: design 25 (E 44.32, −0.13 %) and design 22
  (E 44.24, −0.81 %). As in seed 1, the optimum within ±0.02 lies on that constraint.
- CST changes at a bound (report rule, u < 0.02 or > 0.98): 1/10, pressure-side dp4 at −0.0200. Seed 1's best
  had 3 of 5 pressure-side changes within 0.003 of −0.02. The ±0.02 bound on the aft pressure side is close
  to active in both seeds (Addendum A item 5 asked for this to be reported).

## Seed 1 vs seed 2

| | seed 1 best (s1e25) | seed 2 best (s2e24) |
|---|---|---|
| E (gain vs baseline) | 44.40 (+5.75 %) | 44.01 (+4.83 %) |
| incidence | 3.37° | 3.60° |
| downforce h/c 0.1 / 0.2 / 0.4 | 1.585 / 1.473 / 1.182 | 1.594 / 1.491 / 1.197 |
| Cd h/c 0.1 / 0.2 / 0.4 | 0.0538 / 0.0311 / 0.0213 | 0.0553 / 0.0318 / 0.0217 |
| L/D gain h/c 0.1 / 0.2 / 0.4 | +10.1 / +6.1 / +3.1 % | +7.9 / +5.3 / +2.8 % |
| feasible designs | 12/30 | 15/30 |

- Best-E spread across seeds 0.89 %, under the 1 % rule for more seeds (Addendum A item 8).
- Both searches end on the same active constraint (h/c 0.4 downforce) at E ≈ 44.3–44.4 (seed 1 best 44.40;
  seed 2 infeasible-by-0.13 % design 44.32). The two best shapes differ by at most 0.012 in any CST change:
  the region near the optimum is flat, and several shapes give nearly the same E.
- Seed 2's best carries 0.23° more incidence: more downforce at every height (larger margins) and more drag,
  so lower L/D. Seed 1's best sits closer to the downforce targets with less drag.
- Most of the gap is at h/c 0.1 (L/D +10.1 vs +7.9 %), the height where the flow oscillates and values are
  window means (seed 1's case ran to the cap with Cl band 0.030). The gap is largest where L1 is least
  certain.

## Checks
- x_sep resolution (offline, from saved shear snapshots; not used for any decision;
  `results/sfbo/analysis/xsep_interp_s2.py`): with the zero crossing interpolated between faces, limits become
  0.7111 / 0.8983 and 1/30 designs changes feasibility: design 11 (E 43.25, x_sep margin at h/c 0.1 +0.0026 →
  −0.0006), feasible → infeasible. It is not the best design; the incumbent history from design 12 on is
  unchanged. Seed 1: 0/30.

## Incident (infrastructure, not aerodynamics)
Design 19, h/c 0.2: one `wsl.exe` launcher failure (exit 0xFFFFFFFF, `Wsl/Service/WSAETIMEDOUT`) before the
solver started. Retried automatically per Addendum B; the second attempt ran and settled (band). The error
is recorded in that case's `result.json` (`launch_errors`). No repair needed; no other failures.

## Next
Seed 3 not run; see spec v4 Addendum C. Finalist verification of the baseline, s1e25 and s2e24:
`sfbo.py verify run` (rules in the `sfbo.py` verification section, fixed before any verification case).
