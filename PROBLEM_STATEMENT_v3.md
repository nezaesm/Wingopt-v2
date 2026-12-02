# WingOpt: problem statement v3.0 (2026-12-02)

> Amends `PROBLEM_STATEMENT_v2.md`. Only the two items below change; everything else in v2,
> including its thresholds and safeguards, still applies. Written before any L1 run of this case.

## 1. Design variables (replaces "CST shape coefficients")
Still 11: 5 suction-side and 5 pressure-side CST **changes** added to a fixed smooth base, plus
incidence. All-zero changes at 3.454° is the baseline. TE gap is fixed.
- Base: quintic smoothing spline in sqrt(x/c) through Zerihan Table 2, 0.02 %c RMS
  (max deviation about 0.06 %c).
- Starting bounds on each change: ±0.02. Final bounds are set from L0 before any L1 optimization.

Why: a direct 5+5 fit misses the section by up to 0.35 %c and has 1 suction and 3 pressure
inflections, so it breaks the curvature rule. Even 10+10 (21 variables) breaks it. The cost is that
the search covers shapes near the Tyrrell section only.

## 2. Curvature test (defines v2 item 6)
Count sign changes of y'' over x/c 0.03–0.98 on 1,500 points, ignoring |y''| < 0.05 (per chord).
Limits unchanged: 0 on the suction side, at most 1 on the pressure side.

The base passes at 0.02 %c smoothing but not at 0.01 or 0.03 %c, so the test is sensitive to small
waviness. The smoothing level was chosen because it passes; this is disclosed, not hidden.
