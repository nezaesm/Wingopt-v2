# Does a cheap aerodynamic model rank wing designs the way RANS does? A pre-registered test

*WingOpt V1.1, roadmap R2 Step 4, run 2026-12-09. Data: [`step4_rank_results.csv`](step4_rank_results.csv).
Code: `backend/validation/rank_checks.py` (`designs`, `run`, `report`, `export`).*

## Summary

The plan was multi-fidelity Bayesian optimization (MF-BO): use a fast model (L0, about 2 s per design) to
cut down the number of RANS runs (L1, 3 to 20 min per design) needed to optimize an inverted wing in ground
effect. Before building it, I tested whether L0 even ranks designs in the same order as RANS, with a pass
mark fixed before any run.

**It does not, where it matters most.** L0 ranks downforce and drag almost perfectly on their own
(Spearman ρ 0.93 to 1.00 at every ride height), but it ranks their ratio, L/D (the quantity the objective
uses), only at the highest ride height:

| Ride height h/c | Weight in objective | ρ on L/D | Verdict (fixed in advance) |
|---|---|---|---|
| 0.1 | 0.3 | +0.38 (n 8) | below 0.5: drop MF-BO |
| 0.2 | 0.4 | −0.24 (n 12) | below 0.5: drop MF-BO |
| 0.4 | 0.3 | +0.94 (n 12) | at least 0.7: useful |

So MF-BO is dropped as the main method. The optimizer is single-fidelity Bayesian optimization on RANS
(spec v4). The measured reason is physical, not statistical, and is explained below.

![L0 vs L1 at three ride heights](step4_ranking.png)

*Top row: downforce ranks well at every height. Bottom row: L/D ranks well only at h/c 0.4. Hollow
markers: RANS runs whose forces never settled (value is the mean of the last 500 iterations).*

## Set-up

- **Case:** Tyrrell 026 single-element wing section in ground effect, Re 4.62×10⁵, moving ground
  (Zerihan 2001 thesis geometry and conditions).
- **L0:** vortex panel method with a mirror-image ground, coupled to an integral boundary layer
  (Thwaites laminar, Head turbulent) by surface transpiration. Written for this project; validated against
  XFOIL on 40 random shapes in free air.
- **L1:** 2D steady RANS, k-ω SST, OpenFOAM 14, gmsh mesh resolved to y+ < 1, coarse level of a 3-level
  mesh study (about 70,000 to 90,000 cells). SST was selected over Spalart-Allmaras on validation against
  the thesis experiment (largest error 11 % vs 22 %).
- **Designs:** the baseline, plus 8 random designs drawn within the design space (10 shape coefficients,
  incidence 1.5 to 5.5°) and kept only if L0 converged at all three heights (no selection by
  performance), plus the first 3 drawn that L0 cannot solve at h/c 0.1. 36 RANS runs, about 4.5 h.
- **Fixed before any RANS run** (the script's header holds them): Spearman ρ on L/D at each height;
  ≥ 0.7 useful, 0.5 to 0.7 weak, < 0.5 drop MF-BO at that height. L/D was chosen because the objective is
  E = Σ wᵢ (L/D)ᵢ and because it is the hardest quantity for L0.

## Why L0 fails

1. **The differences that matter are small.** At h/c 0.2 the nine low-incidence designs span only
   43.5 to 45.4 in RANS L/D, a 4 % spread. L0 overpredicts L/D by 10 to 15 %, and not by the same
   amount for each design, so its error is larger than the signal.
2. **Separation sets the drag, and L0 underestimates it.** Closer to the ground, the flow separates
   further forward on the suction side (RANS x_sep/c about 0.90 at h/c 0.2, 0.71 to 0.77 at h/c 0.1).
   That pressure drag is what orders the designs in RANS. L0's drag comes from skin friction at the
   trailing edge; it predicts separation, but does not turn it into drag. L0 overpredicts L/D by 7 % at
   h/c 0.4, 15 % at 0.2 and 45 % at 0.1, where its L/D is almost flat across designs (40.0 to 41.5) while
   RANS spans 26.2 to 30.3.
3. **The high-incidence trap.** L0 puts the three highest-incidence designs among the best on L/D at
   h/c 0.2 (about 51). RANS puts them at the bottom (38.8 to 43.3), because they separate early. An
   optimizer steered by L0 would walk towards exactly those designs. At h/c 0.1, L0 cannot solve them at
   all, and RANS confirms they are the worst there (L/D 22.3 to 25.6).
4. **Where the flow stays attached (h/c 0.4), L0 works:** ρ 0.94, and 0.76 with incidence factored out,
   so it tracks the shape changes too, not just the incidence.

## What I did with the result

- Kept the pre-registered rule: MF-BO dropped at h/c 0.1 and 0.2, not rescued by changing the threshold
  or the quantity after seeing the data.
- Changed the method openly in a new spec version (`PROBLEM_STATEMENT_v4.md`), keeping the earlier
  versions unchanged in the repository.
- Recorded one lead without claiming it: at h/c 0.1, L0's **separation point** ranks RANS L/D at
  ρ 0.84. A multi-fidelity model that takes L0's lift, drag and separation as separate inputs might work.
  This was found after seeing the data, so it is a hypothesis for later, not a result.

## Limits of this test

- n is small (8 to 12 designs per height). The h/c 0.2 failure is not a near miss (ρ −0.24), and the
  h/c 0.4 pass is far above the mark, so the verdicts do not hinge on one or two designs.
- **RANS itself is uncertain at h/c 0.1.** 9 of 12 steady runs there never settled: separated flow
  that a steady solver cannot converge, with Cd swinging about ±9 %. The values are 500-iteration means,
  not time averages. A URANS (time-accurate) check is required before any objective value at h/c 0.1 is
  trusted. It is not done yet: on the current mesh it diverged with every time-integration setting tried,
  because wall-layer slivers on the blunt trailing edge reach Courant numbers near 300. Building a mesh
  without those slivers is the next piece of work.
- One mesh level (coarse) and one turbulence model. The mesh study put coarse within 0.2 to 0.7 % of
  finer meshes on downforce for the baseline.

## Interview version (about one minute)

"My project optimizes a racing wing in ground effect. The plan was multi-fidelity Bayesian optimization:
a fast panel-plus-boundary-layer code to cut the number of RANS runs. Before building it I set a pass mark
and tested whether the cheap code ranks designs like RANS. It ranked lift and drag almost perfectly, but
not their ratio, at the two lower ride heights, which carry 70 % of the objective. The reason was physical:
near the ground, separation drag decides between designs, and the cheap code underestimates it. Worse, it
favoured exactly the high-incidence designs that RANS shows separating early. I kept the pre-set rule,
switched to single-fidelity BO, and wrote it up. The test took one afternoon of compute; building MF-BO on
that cheap model would have cost weeks and given a misleading result."
